"""Optional columns of the player, mission and aircraft lists (`?cols=`): whitelist, sorting incl. zero denominators,
URL round trip, no-JS form, hiding, query budgets (maintainer request 2026-10-04, TD-22). Synthetic data only."""

import re
from datetime import UTC, datetime, timedelta

import pytest
from django.http import QueryDict
from django.test import Client
from django.urls import reverse

from il2ks.db.models import AircraftStats, Mission, Player, PlayerName, Tour
from il2ks.queries import aircraft as aircraft_reads
from il2ks.queries import missions as mission_reads
from il2ks.queries import players as player_reads
from il2ks.queries import sorties as sortie_reads
from il2ks.web import columns
from tests.factories import SERVER_UID, mission, save, sortie
from tests.simple_reads import assert_simple_reads

pytestmark = pytest.mark.django_db

NOW = datetime(2026, 9, 30, 12, 0, tzinfo=UTC)
CONTEXT_READS = 2  # the site context processor
ALL_PLAYER_COLS = ",".join(c.key for c in columns.PLAYER_COLUMNS)
ALL_MISSION_COLS = ",".join(c.key for c in columns.MISSION_COLUMNS)
ALL_AIRCRAFT_COLS = ",".join(c.key for c in columns.AIRCRAFT_COLUMNS)


# --- the whitelist ------------------------------------------------------------------------------------------------
def test_chosen_keeps_registry_order_and_ignores_unknown_keys() -> None:
    params = QueryDict("cols=survival,bogus,,kd&cols=elo_jet&cols=" + "x" * 500)

    assert [c.key for c in columns.chosen(params, columns.PLAYER_COLUMNS)] == ["elo_jet", "kd", "survival"]
    assert columns.chosen(QueryDict(""), columns.PLAYER_COLUMNS) == []
    assert columns.chosen(QueryDict("cols=elo_jet"), columns.MISSION_COLUMNS) == []  # another page's key


def test_every_optional_column_is_sortable() -> None:
    assert {c.key for c in columns.PLAYER_COLUMNS} <= set(player_reads.PLAYER_SORTS)
    assert {c.key for c in columns.MISSION_COLUMNS} <= set(mission_reads.SORT_FIELDS)
    assert {c.key for c in columns.AIRCRAFT_COLUMNS if c.sortable} <= set(aircraft_reads.AIRCRAFT_SORTS)
    assert {c.key for c in columns.AIRCRAFT_COLUMNS if not c.sortable} == {"hits"}  # not stored with the row
    for registry in (columns.PLAYER_COLUMNS, columns.MISSION_COLUMNS, columns.AIRCRAFT_COLUMNS):
        assert len({c.key for c in registry}) == len(registry)


# --- players ------------------------------------------------------------------------------------------------------
def make_player(n: int, **fields: object) -> Player:
    values: dict[str, object] = {
        "account_uuid": f"00000000-0000-4000-8000-{n:012d}",
        "current_name": f"Pilot{n}",
        "name_lower": f"pilot{n}",
        "first_seen": NOW - timedelta(days=50 - n),
        "last_seen": NOW - timedelta(days=10 - n),
        "sorties": 10,
        **fields,
    }
    player = Player.objects.create(**values)
    PlayerName.objects.create(
        player=player, name=player.current_name, name_lower=player.name_lower, first_seen=NOW, last_seen=NOW
    )
    return player


def seed_players() -> dict[str, Player]:
    """a: K/D 4, b: K/D 1, c: no deaths (K/D undefined), d: nothing flown yet (every denominator 0)."""
    return {
        "a": make_player(
            1,
            kills_air=8,
            kills_air_pvp=8,
            deaths=2,
            planes_lost=4,
            elo_jet=1700.0,
            elo_jet_games=5,
            time_on_target_s=3600.0,
            score_ground_attack=900.0,
            score_ground=900.0,
        ),
        "b": make_player(
            2,
            kills_air=3,
            kills_air_pvp=3,
            deaths=3,
            planes_lost=3,
            elo_jet=1450.0,
            elo_jet_games=2,
            time_on_target_s=7200.0,
            score_ground_attack=3600.0,
            score_ground=4000.0,
        ),
        "c": make_player(3, kills_air=5, kills_air_pvp=5, deaths=0, planes_lost=0, elo_jet=1500.0, elo_jet_games=0),
        "d": make_player(4, sorties=0),
    }


def player_order(client: Client, sort: str, cols: str = "") -> list[str]:
    response = client.get("/players/", {"sort": sort, "cols": cols})
    assert response.status_code == 200
    return [hit.player.current_name for hit in response.context["page_obj"].object_list]


def test_default_player_table_has_no_optional_columns(client: Client) -> None:
    seed_players()

    html = client.get("/players/").content.decode()

    assert 'name="cols"' in html  # the picker is there, nothing is checked
    assert "checked" not in html
    for column in columns.PLAYER_COLUMNS:
        assert f"sort={column.key}" not in html


def test_chosen_player_columns_show_up_with_sortable_headers(client: Client) -> None:
    seed_players()

    html = client.get("/players/?cols=kd,elo_jet,bogus").content.decode()

    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?kd[^"]*"', html)
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?elo_jet[^"]*"', html)
    assert "sort=elo_prop" not in html
    assert "sort=bogus" not in html
    assert re.search(r'value="kd" checked', html)  # the control and the table agree
    assert 'value="planes_lost" checked' not in html
    assert ">4.00<" in html  # Pilot1: 8 kills / 2 deaths
    assert ">1,700<" in html


def test_player_ratio_sort_puts_undefined_values_last_in_both_directions(client: Client) -> None:
    seed_players()

    descending = player_order(client, "-kd", "kd")
    ascending = player_order(client, "kd", "kd")

    assert descending[:2] == ["Pilot1", "Pilot2"]
    assert ascending[:2] == ["Pilot2", "Pilot1"]
    assert descending[2:] == ascending[2:] == ["Pilot3", "Pilot4"]  # no deaths / nothing flown: last, tiebreak on pk


def test_player_elo_sort_ignores_unrated_defaults(client: Client) -> None:
    seed_players()

    assert player_order(client, "-elo_jet", "elo_jet")[:2] == ["Pilot1", "Pilot2"]
    assert player_order(client, "elo_jet", "elo_jet")[:2] == ["Pilot2", "Pilot1"]  # 1500 with no games is last, not 1st
    html = client.get("/players/?cols=elo_jet").content.decode()
    assert "1,500" not in html  # shown as a dash


def test_player_ground_per_hour_and_survival_sorts(client: Client) -> None:
    seed_players()
    Player.objects.filter(current_name="Pilot3").update(deaths=0, sorties=10)

    assert player_order(client, "-ground_hour", "ground_hour")[:2] == ["Pilot2", "Pilot1"]  # 1800/h before 900/h
    assert player_order(client, "ground_hour", "ground_hour")[:2] == ["Pilot1", "Pilot2"]
    # survival: (sorties - deaths) / sorties; Pilot3 has no deaths -> 100%, Pilot4 no sorties -> undefined
    assert player_order(client, "-survival", "survival")[0] == "Pilot3"
    assert player_order(client, "survival", "survival")[-1] == "Pilot4"
    assert player_order(client, "-survival", "survival")[-1] == "Pilot4"


@pytest.mark.parametrize("column", [c.key for c in columns.PLAYER_COLUMNS])
def test_every_player_column_sorts_both_ways(client: Client, column: str) -> None:
    seed_players()

    ascending = player_order(client, column, column)
    descending = player_order(client, f"-{column}", column)

    assert sorted(ascending) == sorted(descending) == ["Pilot1", "Pilot2", "Pilot3", "Pilot4"]


def test_hidden_players_stay_hidden_with_columns(client: Client) -> None:
    seed_players()
    Player.objects.filter(current_name="Pilot1").update(is_hidden=True)

    html = client.get("/players/", {"cols": ALL_PLAYER_COLS, "q": "pilot"}).content.decode()
    assert "Pilot1" not in html
    assert "Pilot2" in html
    assert "Pilot1" not in client.get("/players/", {"cols": ALL_PLAYER_COLS}).content.decode()


def test_player_links_and_form_keep_the_column_choice(client: Client) -> None:
    seed_players()

    html = client.get("/players/?cols=kd,planes_lost&sort=-kd&page=1").content.decode()

    assert re.search(r'<th[^>]*><a href="\?[^"]*cols=kd%2Cplanes_lost[^"]*sort=', html) or re.search(
        r'<th[^>]*><a href="\?[^"]*sort=[^"]*cols=kd%2Cplanes_lost', html
    )  # sort links keep the choice (and drop page)
    form = re.search(r"<form class=\"filter-bar\".*?</form>", html, re.S)
    assert form is not None
    assert 'method="get"' in form[0]  # no-JS: a plain GET form with the checkboxes inside it
    assert form[0].count('name="cols"') == len(columns.PLAYER_COLUMNS)
    assert 'name="sort" value="-kd"' in form[0]
    assert "Clear filters" not in html  # a column choice is not a filter
    repeated = client.get("/players/?cols=kd&cols=planes_lost").content.decode()  # what the form submits without JS
    assert 'value="kd" checked' in repeated
    assert 'value="planes_lost" checked' in repeated


# --- several columns at once (maintainer bug 2026-10-04: only the first ticked column worked in the browser) ----------
@pytest.mark.parametrize(
    "query",
    ["cols=kd,planes_lost,survival", "cols=kd&cols=planes_lost&cols=survival", "cols=kd,planes_lost&cols=survival"],
)
def test_every_ticked_column_is_shown_in_both_url_forms(client: Client, query: str) -> None:
    seed_players()

    html = client.get(f"/players/?{query}").content.decode()

    heads = re.findall(r"<th[^>]*>.*?</th>", html, re.S)
    for label in ("K/D", "Aircraft lost", "Survival"):
        assert any(label in head for head in heads), label
    for key in ("kd", "planes_lost", "survival"):
        assert f'value="{key}" checked' in html


def test_sort_links_keep_every_chosen_column(client: Client) -> None:
    seed_players()

    html = client.get("/players/?cols=kd&cols=planes_lost&cols=survival&sort=-kd").content.decode()

    sort_links = re.findall(r'<th[^>]*><a href="(\?[^"]*)"', html)
    assert sort_links
    for href in sort_links:
        assert QueryDict(href.removeprefix("?").replace("&amp;", "&")).getlist("cols") == [
            "kd",
            "planes_lost",
            "survival",
        ]


def test_replace_query_keeps_repeated_keys() -> None:
    from il2ks.web.templatetags.il2ks import replace_query

    params = QueryDict("cols=a&cols=b&page=3&cols=c")

    for changes in ({"page": None}, {"page": 2}, {"sort": "-kd", "page": None}):
        assert QueryDict(replace_query(params, changes).removeprefix("?")).getlist("cols") == ["a", "b", "c"]


def test_the_form_reacts_to_any_column_checkbox_even_after_a_swap(client: Client) -> None:
    """Regression: `change from:find input[name=cols]` bound to the checkboxes present at load time; `hx-preserve` moves
    the old dropdown (with its old checkboxes) into the swapped form, so only the first tick ever submitted."""
    seed_players()

    html = client.get("/players/").content.decode()

    assert "from:find input[name=cols]" not in html
    assert "change[target.name=='cols']" in html


def test_extra_columns_is_a_collapsible_that_starts_open_only_with_a_ticked_column(client: Client) -> None:
    """Maintainer 2026-10-05: "Extra columns", the choices on the page (a checkbox grid, not a dropdown); closed on a
    plain list, open once a column is ticked (so a no-JS submit and a reload stay open)."""
    seed_players()

    plain = client.get("/players/").content.decode()
    ticked = client.get("/players/?cols=kd").content.decode()

    assert "<summary><span>Extra columns</span><span" in plain
    assert "dropdown columns-picker" not in plain
    assert 'id="columns-picker" hx-preserve>' in plain
    assert 'id="columns-picker" hx-preserve open>' in ticked
    assert 'id="col-kd" name="cols" value="kd" checked' in ticked
    assert 'id="col-kd" name="cols" value="kd">' in plain


def test_extra_columns_count_is_chosen_of_available_from_the_url(client: Client) -> None:
    """Maintainer 2026-10-05: the badge reads 0/N with nothing ticked and k/N with k ticked (server-rendered: works
    without JS); the visible text is aria-hidden and a translated sentence says the same to screen readers."""
    seed_players()
    total = len(columns.PLAYER_COLUMNS)

    plain = client.get("/players/").content.decode()
    five = client.get("/players/?cols=kd,survival&cols=assists&cols=elo_jet&cols=elo_prop&cols=bogus").content.decode()

    assert f'aria-hidden="true" data-total="{total}">0/{total}</span>' in plain
    assert f'aria-hidden="true" data-total="{total}">5/{total}</span>' in five
    assert f"0 of {total} extra columns shown" in plain
    assert f"5 of {total} extra columns shown" in five


def test_extra_columns_summary_sits_inline_in_the_filter_bar_before_the_actions(client: Client) -> None:
    """The picker is a direct child of the filter bar's form, after the filters and before the Apply/Clear block, so it
    flows in the same row (site.css dissolves the details box); the grid is its own list for the full-width panel."""
    seed_players()

    html = client.get("/players/?q=a").content.decode()

    start = html.index('<form class="filter-bar"')
    form = html[start : html.index("</form>", start)]
    assert (
        form.index('<label class="filter"')
        < form.index('<details class="columns-picker"')
        < form.index("filter-bar__actions")
    )
    assert '</summary>\n  <ul class="columns-picker__grid">' in form


def test_htmx_column_change_returns_the_results_region(client: Client) -> None:
    seed_players()

    response = client.get("/players/?cols=kd", headers={"HX-Request": "true"})

    html = response.content.decode()
    assert 'id="results"' in html
    assert 'id="columns-picker"' in html
    assert "change[target.name=='cols']" in html


def test_player_list_budget_is_unchanged_with_every_column(client: Client) -> None:
    seed_players()

    assert_simple_reads(client, f"/players/?cols={ALL_PLAYER_COLS}", max_queries=4)
    assert_simple_reads(client, f"/players/?cols={ALL_PLAYER_COLS}&sort=-ground_hour&q=pilot", max_queries=4)


# --- missions -----------------------------------------------------------------------------------------------------
def make_mission(index: int, **fields: object) -> Mission:
    started = NOW - timedelta(days=100 - index)
    values: dict[str, object] = {
        "server_uid": SERVER_UID,
        "mission_uid": f"2026-01-{index:02d}_00-00-00",
        "mission_file": "Multiplayer/Dogfight\\Author\\The_Sinuiju_Bridges_1951\\The_Sinuiju_Bridges_1951.msnbin",
        "started_at": started,
        "ended_at": started + timedelta(hours=3),
        "duration_s": 10_800.0,
        "game_date": "1951.9.15",
        "game_time": "13:0:0",
        "game_type": 2,
        "completed_cleanly": True,
        "players_total": 3,
        "sorties_total": 6,
        "redfor_sorties": 3,
        "blufor_sorties": 3,
        **fields,
    }
    return Mission.objects.create(**values)


def mission_order(client: Client, sort: str, cols: str) -> list[int]:
    response = client.get("/missions/", {"sort": sort, "cols": cols, "empty": "1"})
    assert response.status_code == 200
    return [m.pk for m in response.context["missions"]]


def test_mission_columns_sort_including_zero_players(client: Client) -> None:
    lively = make_mission(
        1, sorties_total=12, players_total=3, friendly_kills_air=1, friendly_kills_ground=5
    )  # 4 sorties per player
    quiet = make_mission(
        2, sorties_total=3, players_total=3, friendly_kills_air=5, friendly_kills_ground=1
    )  # 1 per player
    empty = make_mission(3, sorties_total=0, players_total=0)  # undefined, last both ways

    assert mission_order(client, "-sorties_per_player", "sorties_per_player") == [lively.pk, quiet.pk, empty.pk]
    assert mission_order(client, "sorties_per_player", "sorties_per_player") == [quiet.pk, lively.pk, empty.pk]
    assert mission_order(client, "-friendly_kills_air", "friendly_kills_air")[0] == quiet.pk
    assert mission_order(client, "friendly_kills_air", "friendly_kills_air")[0] == empty.pk
    assert mission_order(client, "-friendly_kills_ground", "friendly_kills_ground")[0] == lively.pk
    assert mission_order(client, "friendly_kills_ground", "friendly_kills_ground")[0] == empty.pk


@pytest.mark.parametrize("column", [c.key for c in columns.MISSION_COLUMNS])
def test_every_mission_column_sorts_both_ways(client: Client, column: str) -> None:
    pks = {make_mission(1).pk, make_mission(2, redfor_sorties=5).pk}

    assert set(mission_order(client, column, column)) == set(mission_order(client, f"-{column}", column)) == pks


def test_mission_tour_column_costs_no_extra_query_and_hidden_stay_hidden(client: Client) -> None:
    tour = Tour.objects.create(
        title="September 2026", started_at=NOW - timedelta(days=60), ended_at=NOW + timedelta(days=30), mode="monthly"
    )
    shown = make_mission(1, tour=tour)
    hidden = make_mission(2, tour=tour, is_hidden=True)

    html = client.get("/missions/", {"cols": ALL_MISSION_COLS}).content.decode()

    assert f"/missions/{shown.pk}/" in html
    assert f"/missions/{hidden.pk}/" not in html
    assert "September 2026" in html
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?tour', html)
    plain = f"/missions/?cols={ALL_MISSION_COLS}"
    assert_simple_reads(client, plain, max_queries=CONTEXT_READS + 3)  # same as the default list
    assert_simple_reads(client, plain + "&sort=-tour&tour=all", max_queries=CONTEXT_READS + 3)


def test_mission_default_columns_unchanged(client: Client) -> None:
    make_mission(1)

    html = client.get("/missions/").content.decode()

    for column in columns.MISSION_COLUMNS:
        assert f"sort={column.key}" not in html


# --- aircraft -----------------------------------------------------------------------------------------------------
def seed_aircraft() -> None:
    save(
        mission(
            (
                sortie(0, 1, kills_air=2, kills_air_pvp=2),
                sortie(1, 2, aircraft_type="F-86A-5", coalition=2, is_death=True, is_plane_lost=True),
                sortie(2, 3, aircraft_type="IL-10", kills_ground=2, combat_role="attack"),
            )
        ),
    )


def aircraft_order(client: Client, sort: str, cols: str) -> list[str]:
    response = client.get(
        reverse("web:aircraft-list"), {"sort": sort, "cols": cols, "tour": "all"}
    )  # AircraftStats rows
    assert response.status_code == 200
    return [row.stats.aircraft.log_name for row in response.context["rows"]]


def test_aircraft_columns_sort_with_undefined_ratios_last(client: Client) -> None:
    seed_aircraft()
    AircraftStats.objects.filter(aircraft__log_name="IL-10").update(
        time_on_target_s=3600.0, score_ground_attack=500.0, flight_time_s=0.0
    )
    AircraftStats.objects.filter(aircraft__log_name="MiG-15bis").update(
        flight_time_s=7200.0, kills_air=4, kills_air_pvp=4
    )

    # air kills per flight hour: MiG 2/h; the Sabre has kills_air 0 -> 0/h; the Il-10 has no flight time -> undefined
    assert aircraft_order(client, "-kills_per_hour", "kills_per_hour")[0] == "MiG-15bis"
    assert aircraft_order(client, "-kills_per_hour", "kills_per_hour")[-1] == "IL-10"
    assert aircraft_order(client, "kills_per_hour", "kills_per_hour")[-1] == "IL-10"
    assert aircraft_order(client, "-ground_hour", "ground_hour")[0] == "IL-10"
    assert aircraft_order(client, "ground_hour", "ground_hour")[-1] != "IL-10"  # the only defined value is the first


def test_aircraft_ratio_columns_sort_from_the_counters(client: Client) -> None:
    """OQ-98: `AircraftStats` stores no ratio; K/D, K/L, survival and attack share are divided at read time, a zero
    denominator is undefined and sorts last in both directions."""
    seed_aircraft()
    AircraftStats.objects.filter(aircraft__log_name="MiG-15bis").update(
        kills_air=4, kills_air_pvp=4, deaths=3, planes_lost=1, sorties=4, attack_sorties=0
    )
    AircraftStats.objects.filter(aircraft__log_name="F-86A-5").update(
        kills_air=3, kills_air_pvp=3, deaths=1, planes_lost=0, sorties=2, attack_sorties=1
    )
    # Il-10: deaths 0 and planes_lost 0 -> K/D and K/L undefined
    assert aircraft_order(client, "-kd", "") == ["F-86A-5", "MiG-15bis", "IL-10"]  # 3.0, 2.0, undefined
    assert aircraft_order(client, "kd", "") == ["MiG-15bis", "F-86A-5", "IL-10"]
    assert aircraft_order(client, "-kl", "") == ["MiG-15bis", "F-86A-5", "IL-10"]  # 4.0, undefined, undefined (by name)
    assert aircraft_order(client, "-survival", "")[0] == "IL-10"  # no death: 100%
    assert aircraft_order(client, "survival", "")[0] == "MiG-15bis"  # (4 - 3) / 4
    assert aircraft_order(client, "-attack_share", "") == ["IL-10", "F-86A-5", "MiG-15bis"]  # 100%, 50%, 0%
    assert aircraft_order(client, "attack_share", "")[0] == "MiG-15bis"  # 0%


@pytest.mark.parametrize("column", [c.key for c in columns.AIRCRAFT_COLUMNS if c.sortable])
def test_every_aircraft_column_sorts_both_ways(client: Client, column: str) -> None:
    seed_aircraft()

    ascending = aircraft_order(client, column, column)
    descending = aircraft_order(client, f"-{column}", column)

    assert sorted(ascending) == sorted(descending) == ["F-86A-5", "IL-10", "MiG-15bis"]


def test_aircraft_page_columns_form_and_budget(client: Client) -> None:
    seed_aircraft()
    url = reverse("web:aircraft-list")

    html = client.get(url).content.decode()
    assert 'name="cols"' in html
    assert "sort=sortie_length" not in html  # not shown by default
    chosen = client.get(url + "?cols=sortie_length,assists").content.decode()
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?sortie_length', chosen)
    assert 'value="assists" checked' in chosen
    assert_simple_reads(
        client, f"{url}?cols={ALL_AIRCRAFT_COLS}&sort=-score_air", max_queries=5
    )  # 4 + the tours of the selector


# --- a player's sortie list (optional columns, sortable like the others) -----------------------------------
ALL_SORTIE_COLS = ",".join(c.key for c in columns.SORTIE_COLUMNS)


def test_sortie_list_shows_damage_taken_by_default_and_optional_columns_on_request(client: Client) -> None:
    save(mission((sortie(0, 1, kills_air=1, kills_air_pvp=1, damage_taken=0.42),)))
    player = Player.objects.get()
    url = reverse("web:player-sorties", args=[player.pk]) + "?tour=all"

    default = client.get(url).content.decode()
    assert "Damage taken" in default
    assert "42%" in default
    assert not re.search(r"sort=-?payload", default)
    assert 'name="cols"' in default

    chosen = client.get(f"{url}&cols=payload,air_points,bogus").content.decode()
    assert re.search(r"sort=-?payload", chosen)
    assert 'value="payload" checked' in chosen
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?air_points', chosen)
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?damage_taken', default)


def test_sortie_list_budget_is_unchanged_with_every_column(client: Client) -> None:
    save(mission((sortie(0, 1),)))
    player = Player.objects.get()

    base = reverse("web:player-sorties", args=[player.pk]) + "?tour=all"
    assert_simple_reads(client, base, max_queries=8)
    assert_simple_reads(client, f"{base}&cols={ALL_SORTIE_COLS}", max_queries=8)


def test_every_sortie_column_is_sortable_and_sorts_both_ways(client: Client) -> None:
    assert {c.key for c in columns.SORTIE_COLUMNS} <= set(sortie_reads.SORT_FIELDS)
    save(mission((sortie(0, 1, damage_taken=0.2), sortie(1, 1, damage_taken=0.9, time_on_target_s=60.0))))
    url = reverse("web:player-sorties", args=[Player.objects.get().pk])
    for key in ("damage_taken", *(c.key for c in columns.SORTIE_COLUMNS)):
        for sort in (key, f"-{key}"):
            response = client.get(url, {"tour": "all", "sort": sort, "cols": key})
            assert response.status_code == 200, sort
            assert response.context["sort"] == sort
    rows = client.get(url, {"tour": "all", "sort": "-damage_taken"}).context["page_obj"].object_list
    assert [r.damage_taken for r in rows] == [0.9, 0.2]
    for sort in ("time_on_target", "-time_on_target"):  # a sortie without time on target is last either way
        page = client.get(url, {"tour": "all", "sort": sort, "cols": "time_on_target"}).context["page_obj"]
        assert next(r.time_on_target_s for r in page.object_list) == 60.0, sort


def test_player_kd_counts_captures_as_lost_lives(client: Client) -> None:
    """Maintainer 2026-12-06: K/D = air kills / (deaths + captures), as in il2_stats. Pilot1: 6 / (1 + 2) = 2.00 (6.00
    without the captures), Pilot2: 5 / 2 = 2.50; Pilot3 was only captured, so its K/D is defined."""
    make_player(1, kills_air=6, kills_air_pvp=6, deaths=1, captures=2)
    make_player(2, kills_air=5, kills_air_pvp=5, deaths=2)
    make_player(3, kills_air=1, kills_air_pvp=1, deaths=0, captures=1)

    html = client.get("/players/?cols=kd").content.decode()

    assert ">2.00<" in html
    assert ">6.00<" not in html
    assert player_order(client, "-kd", "kd") == ["Pilot2", "Pilot1", "Pilot3"]


def test_aircraft_kd_counts_captures_as_lost_lives(client: Client) -> None:
    """Maintainer 2026-12-06: the aircraft list's K/D also divides by deaths plus captures."""
    seed_aircraft()
    AircraftStats.objects.filter(aircraft__log_name="MiG-15bis").update(
        kills_air=6, kills_air_pvp=6, deaths=1, captures=2, sorties=4
    )
    AircraftStats.objects.filter(aircraft__log_name="F-86A-5").update(
        kills_air=5, kills_air_pvp=5, deaths=2, captures=0, sorties=4
    )
    AircraftStats.objects.filter(aircraft__log_name="IL-10").update(kills_air=0, kills_air_pvp=0, deaths=0, captures=0)

    html = client.get(reverse("web:aircraft-list"), {"cols": "kd", "tour": "all"}).content.decode()

    assert ">2.00<" in html
    assert ">6.00<" not in html
    assert aircraft_order(client, "-kd", "kd") == ["F-86A-5", "MiG-15bis", "IL-10"]


def test_player_survival_counts_captures_and_captures_is_a_column(client: Client) -> None:
    """Maintainer 2026-12-07: survival = sorties without a death or capture; "Captures" is an optional, sortable
    column next to "Deaths", so K/D and survival can be followed from the table. Pilot1: 10 sorties, 1 death, 3
    captures -> 60% (90% without the captures); Pilot2: 10 sorties, 2 deaths -> 80%."""
    make_player(1, deaths=1, captures=3)
    make_player(2, deaths=2, captures=0)

    html = client.get("/players/?cols=survival,captures").content.decode()

    assert ">60%<" in html
    assert ">90%<" not in html
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?captures[^"]*"', html)
    assert player_order(client, "-survival", "survival") == ["Pilot2", "Pilot1"]
    assert player_order(client, "-captures", "captures") == ["Pilot1", "Pilot2"]


def test_aircraft_survival_counts_captures_and_captures_is_a_column(client: Client) -> None:
    """Maintainer 2026-12-07: the aircraft list's survival (a default column) counts captures as well, and "Captures"
    is an optional, sortable column."""
    seed_aircraft()
    AircraftStats.objects.filter(aircraft__log_name="MiG-15bis").update(sorties=10, deaths=1, captures=3)
    AircraftStats.objects.filter(aircraft__log_name="F-86A-5").update(sorties=10, deaths=2, captures=0)
    AircraftStats.objects.filter(aircraft__log_name="IL-10").update(sorties=10, deaths=0, captures=0)

    html = client.get(reverse("web:aircraft-list"), {"cols": "captures", "tour": "all"}).content.decode()

    assert ">60%<" in html
    assert ">90%<" not in html
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?captures[^"]*"', html)
    assert aircraft_order(client, "-survival", "") == ["IL-10", "F-86A-5", "MiG-15bis"]
    assert aircraft_order(client, "-captures", "captures")[0] == "MiG-15bis"


def test_player_kill_ratios_count_pvp_kills_with_ai_twins(client: Client) -> None:
    """OQ-38 (applied 2026-12-07): the player list's K/D and K/L count PvP air kills only; "K/D incl. AI" and "K/L incl.
    AI" are optional, sortable twins with every air kill. Both divide by every death, capture and loss.
    Pilot1: 2 PvP of 10 kills, 2 deaths, 4 lost -> K/D 1.00, incl. AI 5.00; K/L 0.50, incl. AI 2.50.
    Pilot2: 6 PvP of 6 kills, 3 deaths, 3 lost -> K/D 2.00 both ways; K/L 2.00 both ways."""
    make_player(1, kills_air=10, kills_air_pvp=2, kills_air_ai=8, deaths=2, planes_lost=4)
    make_player(2, kills_air=6, kills_air_pvp=6, deaths=3, planes_lost=3)

    html = client.get("/players/?cols=kd,kd_all,kl_all").content.decode()

    assert ">1.00<" in html
    assert ">5.00<" in html
    assert ">0.50<" in html
    assert ">2.50<" in html
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?kd_all[^"]*"', html)
    assert re.search(r'<th[^>]*><a href="[^"]*sort=-?kl_all[^"]*"', html)
    assert player_order(client, "-kd", "kd") == ["Pilot2", "Pilot1"]
    assert player_order(client, "-kd_all", "kd_all") == ["Pilot1", "Pilot2"]
    assert player_order(client, "-kl", "") == ["Pilot2", "Pilot1"]  # K/L is a default column
    assert player_order(client, "-kl_all", "kl_all") == ["Pilot1", "Pilot2"]


def test_aircraft_kill_ratios_count_pvp_kills_with_ai_twins(client: Client) -> None:
    """OQ-38 (applied 2026-12-07): the aircraft list's K/D, K/L and air kills per hour count PvP air kills only, with
    sortable "incl. AI" twins. MiG: 1 PvP of 9 kills; Sabre: 4 PvP of 4 kills; same deaths, losses and hours."""
    seed_aircraft()
    shared = {"deaths": 2, "captures": 0, "planes_lost": 2, "sorties": 4, "flight_time_s": 7200.0}
    AircraftStats.objects.filter(aircraft__log_name="MiG-15bis").update(kills_air=9, kills_air_pvp=1, **shared)
    AircraftStats.objects.filter(aircraft__log_name="F-86A-5").update(kills_air=4, kills_air_pvp=4, **shared)

    html = client.get(
        reverse("web:aircraft-list"), {"cols": "kd,kd_all,kl_all,kills_per_hour,kills_per_hour_all", "tour": "all"}
    ).content.decode()

    assert ">0.50<" in html  # MiG K/D
    assert ">4.50<" in html  # MiG K/D incl. AI
    for key in ("kd_all", "kl_all", "kills_per_hour_all"):
        assert re.search(rf'<th[^>]*><a href="[^"]*sort=-?{key}[^"]*"', html), key
    assert aircraft_order(client, "-kd", "kd")[:2] == ["F-86A-5", "MiG-15bis"]
    assert aircraft_order(client, "-kd_all", "kd_all")[:2] == ["MiG-15bis", "F-86A-5"]
    assert aircraft_order(client, "-kl", "")[:2] == ["F-86A-5", "MiG-15bis"]  # K/L is a default column
    assert aircraft_order(client, "-kl_all", "kl_all")[:2] == ["MiG-15bis", "F-86A-5"]
    assert aircraft_order(client, "-kills_per_hour", "kills_per_hour")[:2] == ["F-86A-5", "MiG-15bis"]
    assert aircraft_order(client, "-kills_per_hour_all", "kills_per_hour_all")[:2] == ["MiG-15bis", "F-86A-5"]
