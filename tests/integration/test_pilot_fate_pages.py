"""The pilot fate on the pages (maintainer request 2026-10-04): Dead / Captured / Survived instead of the stored fate,
next to the outcome in the sortie lists, and no default Mission column there. Synthetic data only."""

import re

import pytest
from django.test import Client
from django.urls import reverse

from il2ks.db.models import Mission, Player, PlayerSortie
from tests.factories import mission, save, sortie
from tests.simple_reads import assert_simple_reads

pytestmark = pytest.mark.django_db


def seed() -> None:
    """Player 1: dead after a bailout, captured, a survivor who bailed out, and one with an unknown fate."""
    save(
        mission(
            (
                sortie(0, 1, outcome="shot_down", pilot_fate="bailed_out", is_death=True, is_plane_lost=True),
                sortie(1, 1, outcome="crashed", pilot_fate="bailed_out", is_plane_lost=True),
                sortie(2, 1, outcome="landed", pilot_fate="bailed_out"),
                sortie(3, 1, outcome="landed", pilot_fate="unknown"),
            )
        )
    )
    PlayerSortie.objects.filter(spawn_tick=2000).update(is_captured=True, pilot_status="captured")


def badge_texts(html: str) -> list[str]:
    return re.findall(
        r'<span class="badge badge--(?:red|orange|green)[^"]*"[^>]*>(?:<svg.*?</svg>)?([^<]+)</span>', html, re.S
    )


def headers(html: str) -> list[str]:
    head = html.split("<thead>", 1)[1].split("</thead>", 1)[0]
    cells = [
        re.sub(r'<span id="[^"]+" class="col-tip".*?</span>', "", h, flags=re.S)
        for h in re.findall(r"<th\b.*?</th>", head, re.S)
    ]
    return [re.sub(r"<[^>]+>", "", h).strip() for h in cells]


def test_sortie_list_shows_the_fate_right_after_the_outcome_and_no_default_mission_column(client: Client) -> None:
    seed()
    url = reverse("web:player-sorties", args=[Player.objects.get().pk]) + "?tour=all"
    html = client.get(url).content.decode()

    cols = headers(html)
    assert cols[cols.index("Outcome") + 1] == "Pilot fate"
    assert "Mission" not in cols
    assert badge_texts(html).count("Dead") == 1
    assert badge_texts(html).count("Captured") == 1
    assert badge_texts(html).count("Survived") == 2  # the bailout survivor and the unknown fate
    assert 'title="Bailed out"' in html  # the detailed fate stays as a tooltip


def test_mission_is_an_optional_column_of_the_sortie_list(client: Client) -> None:
    seed()
    url = reverse("web:player-sorties", args=[Player.objects.get().pk]) + "?tour=all"
    chosen = client.get(url + "&cols=mission").content.decode()

    assert "Mission" in headers(chosen)
    assert re.search(r'<a href="/missions/\d+/">', chosen)
    assert re.search(r"sort=-?mission", chosen)
    assert 'value="mission"' in chosen  # offered in the columns picker


def test_sortie_list_budget_is_unchanged(client: Client) -> None:
    seed()
    base = reverse("web:player-sorties", args=[Player.objects.get().pk]) + "?tour=all"
    assert_simple_reads(client, base, max_queries=8)
    assert_simple_reads(client, base + "&cols=mission", max_queries=8)


def test_profile_recent_block_has_the_fate_and_no_mission_column(client: Client) -> None:
    seed()
    player = Player.objects.get()
    response = client.get(reverse("web:player-detail", args=[player.pk]) + "?tour=all")
    html = response.content.decode()
    block = html.split('id="recent"', 1)[1].split("</section>", 1)[0]

    cols = headers(block)
    assert cols[cols.index("Outcome") + 1] == "Pilot fate"
    assert "Mission" not in cols
    assert badge_texts(block).count("Dead") == 1
    assert badge_texts(block).count("Captured") == 1
    assert badge_texts(block).count("Survived") == 2
    assert f"/missions/{Mission.objects.get().pk}/" not in block  # whole-row links go to the sortie only


def test_mission_page_shows_the_displayed_fate(client: Client) -> None:
    seed()
    html = client.get(reverse("web:mission-detail", args=[Mission.objects.get().pk])).content.decode()
    texts = badge_texts(html)
    assert [texts.count("Dead"), texts.count("Captured"), texts.count("Survived")] == [1, 1, 2]


def test_sortie_page_shows_the_fate_with_its_detail_and_the_timeline_end(client: Client) -> None:
    seed()

    def page(tick: int) -> str:
        pk = PlayerSortie.objects.get(spawn_tick=tick).pk
        return client.get(f"/sorties/{pk}/").content.decode()

    dead = page(1000)
    assert '>Dead</span> <small class="muted">(bailed out)</small>' in dead
    assert "Pilot status" not in dead  # the status adds nothing once the pilot is dead

    captured = page(2000)
    assert '>Captured</span> <small class="muted">(bailed out)</small>' in captured
    assert "Pilot status" not in captured
    assert "inside enemy territory" not in captured  # sorties ingested before the depth was measured

    survivor = page(3000)
    assert '>Survived</span> <small class="muted">(bailed out)</small>' in survivor
    assert "Pilot status" in survivor

    unknown = page(4000)
    assert ">Survived</span>" in unknown
    assert "(bailed out)" not in unknown


@pytest.mark.parametrize(("country", "shown"), [(501, "7.2\N{NO-BREAK SPACE}km"), (601, "4.5\N{NO-BREAK SPACE}mi")])
def test_sortie_page_says_how_far_inside_enemy_territory_the_pilot_was_captured(
    client: Client, country: int, shown: str
) -> None:
    """Maintainer 2026-12-05: kilometres for REDFOR, miles for BLUFOR (the sides' units, OQ-135)."""
    seed()
    captured = PlayerSortie.objects.get(spawn_tick=2000)
    PlayerSortie.objects.filter(pk=captured.pk).update(enemy_depth_m=7_234.0, country=country)
    html = client.get(f"/sorties/{captured.pk}/").content.decode()
    assert f"{shown} inside enemy territory" in html


@pytest.mark.parametrize(("country", "shown"), [(501, "90\N{NO-BREAK SPACE}m"), (601, "98\N{NO-BREAK SPACE}yd")])
def test_sortie_page_says_how_far_inside_enemy_territory_a_pilot_escaped_capture(
    client: Client, country: int, shown: str
) -> None:
    """Maintainer 2026-12-09 (Yalu sortie 2184: down 90 m inside BLUE, not captured): the page shows the depth when the
    capture roll let the pilot get away as well; under 1 km in metres, under 1 mile in yards."""
    seed()
    escaped = PlayerSortie.objects.get(spawn_tick=3000)  # bailed out, survived
    assert not escaped.is_captured
    PlayerSortie.objects.filter(pk=escaped.pk).update(enemy_depth_m=90.0, country=country)
    html = client.get(f"/sorties/{escaped.pk}/").content.decode()
    assert "Escaped capture" in html
    assert f"{shown} inside enemy territory" in html


def test_sortie_page_has_no_enemy_territory_line_on_own_ground(client: Client) -> None:
    seed()
    home = PlayerSortie.objects.get(spawn_tick=3000)  # bailed out, survived, no depth stored
    html = client.get(f"/sorties/{home.pk}/").content.decode()
    assert "inside enemy territory" not in html
    assert "Escaped capture" not in html
