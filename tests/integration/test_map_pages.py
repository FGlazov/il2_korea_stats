"""The map pages and their overlay GeoJSON (doc 18, FR-WEB-30..34): placeholders only with an installed pack, the
overlay contract, hidden missions, the hot spot ranges and their cap. The pack is a tiny synthetic one (never real map
data); `active_pack` is patched because the install is another module's job."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

import pytest
from django.http import HttpRequest
from django.test import Client

from il2ks.core.mapgeo import Calibration
from il2ks.db.models import Mission, MissionMapEvent, PlayerSortie, SiteSettings, Tour
from il2ks.web import mappack
from il2ks.web.views import maps
from tests.factories import STARTED_AT, meta, mission, save, sortie
from tests.simple_reads import assert_simple_reads

pytestmark = pytest.mark.django_db

CONTEXT_READS = 2  # the site context processor (SiteSettings and DataVersion)
MIDDLEWARE_READS = 1  # a JSON response skips the context processor but the caching middleware reads the data version
PLACEHOLDER = 'data-map-mode="'
AREAS = [
    {"coalition": 1, "points": [[0.0, 0.0], [1000.0, 0.0], [1000.0, 1000.0]]},
    {"coalition": 2, "points": [[0.0, 500.0], [500.0, 500.0], [500.0, 900.0], [0.0, 900.0]]},
    {"coalition": None, "points": [[1.0, 1.0], [2.0, 2.0]]},  # under 3 points: dropped
]
AIRFIELDS = [{"coalition": 1, "x": 100.0, "z": 200.0}, {"coalition": None, "x": 300.0, "z": 400.0}]


def tiny_calibration() -> Calibration:
    """x 1000 -> lat 37.01, x 0 -> 37.0; z 0 -> lon 124.0, z 1000 -> 124.01 (a 2 x 2 grid, no rotation)."""
    nodes = tuple(tuple((124.0 + c * 0.01, 37.0 + (1 - r) * 0.01) for r in range(2)) for c in range(2))
    return Calibration(0, 0, 0, 0, 1.0, 0.0, 1000.0, 1000.0, 1000.0, nodes)


def tiny_pack() -> mappack.MapPack:
    return mappack.MapPack("korea", "test", Path("."), {}, tiny_calibration(), mappack.CREDIT_COMBATBOX)


@pytest.fixture
def pack(monkeypatch: pytest.MonkeyPatch) -> mappack.MapPack:
    installed = tiny_pack()
    monkeypatch.setattr(mappack, "active_pack", lambda: installed)
    return installed


def entry(tick: int, kind: str, seconds: int, pos: list[float] | None, detail: str = "") -> dict[str, object]:
    at = (STARTED_AT + timedelta(seconds=seconds)).isoformat()
    return {"tick": tick, "at": at, "kind": kind, "detail": detail, "pos": pos, "counterpart": None}


def timeline() -> list[dict[str, object]]:
    return [
        entry(0, "spawn", 0, [100.0, 5.0, 100.0], "runway"),
        entry(10, "takeoff", 30, [200.0, 5.0, 150.0]),
        entry(20, "hit_taken", 65, None),  # no position: not drawn
        entry(30, "kill", 125, [500.0, 3000.0, 500.0], "MiG-15bis"),  # an AI aircraft in the catalogue
        entry(35, "kill", 140, [520.0, 3.0, 520.0], "T-34-85"),
        entry(40, "damaged", 200, [0.0, 0.0, 0.0]),  # the origin means unknown: not drawn
        entry(50, "bailout", 3725, [800.0, 900.0, 900.0]),
        entry(60, "sortie_end", 3800, [800.0, 0.0, 900.0], "landed"),
    ]


def seeded(*, areas: bool = True, positions: bool = True) -> Mission:
    saved = save(mission((sortie(0, 1, name="Maverick"), sortie(1, 2, name="Goose", coalition=2))))
    if areas:
        Mission.objects.filter(pk=saved.pk).update(map_areas=AREAS, map_airfields=AIRFIELDS)
    if positions:
        PlayerSortie.objects.filter(mission=saved, name_at_time="Maverick").update(
            timeline=timeline(), spawned_at=STARTED_AT
        )
    saved.refresh_from_db()
    return saved


def sortie_pk(name: str = "Maverick") -> int:
    return PlayerSortie.objects.get(name_at_time=name).pk


def geojson(client: Client, url: str) -> dict[str, object]:
    response = client.get(url)
    assert response.status_code == 200, url
    assert response["Content-Type"] == "application/geo+json"
    assert response["ETag"]  # the page caching of TD-28
    data: dict[str, object] = json.loads(response.content)
    assert data["type"] == "FeatureCollection"
    return data


def features(data: dict[str, object], layer: str) -> list[dict[str, object]]:
    items: list[dict[str, object]] = data["features"]  # pyright: ignore[reportAssignmentType]
    return [f for f in items if f["properties"]["layer"] == layer]  # pyright: ignore[reportIndexIssue]


def props(feature: dict[str, object]) -> dict[str, object]:
    return feature["properties"]  # pyright: ignore[reportReturnType]


def coordinates(feature: dict[str, object]) -> object:
    return cast("dict[str, object]", feature["geometry"])["coordinates"]


def point_of(feature: dict[str, object]) -> list[float]:
    return cast("list[float]", coordinates(feature))


def ring_of(feature: dict[str, object]) -> list[list[float]]:
    return cast("list[list[list[float]]]", coordinates(feature))[0]


def meta_of(data: dict[str, object]) -> dict[str, object]:
    return cast("dict[str, object]", data["il2ks"])


def fit_of(data: dict[str, object]) -> list[float]:
    return cast("list[float]", meta_of(data)["fit"])


def title_of(feature: dict[str, object]) -> str:
    return str(props(feature)["title"])


def spot(saved: Mission, when: datetime, *, kind: str = "air_kill", coalition: int | None = 1) -> MissionMapEvent:
    return MissionMapEvent.objects.create(
        mission=saved, time=when, tick=1, kind=kind, x=500.0, z=500.0, killer_coalition=coalition
    )


# --- without a pack: nothing changes ------------------------------------------------------------------------------
def test_without_a_pack_no_page_shows_a_map_and_every_endpoint_is_404(client: Client) -> None:
    saved = seeded()
    spot(saved, STARTED_AT)
    sid = sortie_pk()

    for url in ("/", f"/missions/{saved.pk}/", f"/sorties/{sid}/"):
        html = client.get(url).content.decode()
        assert PLACEHOLDER not in html, url
        assert "il2ks/map.js" not in html, url
        assert "il2ks/map.css" not in html, url
        assert "/hotspots/" not in html, url  # no navigation entry
    for url in (
        "/hotspots/",
        "/hotspots/map.geojson",
        f"/missions/{saved.pk}/map.geojson",
        f"/sorties/{sid}/map.geojson",
    ):
        assert client.get(url).status_code == 404, url


# --- the pages with a pack ----------------------------------------------------------------------------------------
def test_home_shows_the_front_of_the_last_mission_under_the_hero(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded()

    html = client.get("/").content.decode()

    assert html.count(PLACEHOLDER) == 1
    assert 'data-map-mode="front"' in html
    assert f'data-map-overlay="/missions/{saved.pk}/map.geojson"' in html
    assert f'data-map-pack="{pack.base_url}"' in html
    assert "map--big" in html
    assert "il2ks/map.js" in html
    assert "il2ks/map.css" in html
    assert html.index("</section>") < html.index(PLACEHOLDER) < html.index('id="last-heading"')  # right under the hero
    assert f'/missions/{saved.pk}/">' in html[html.index(PLACEHOLDER) :]  # the caption links to the mission


def test_home_has_no_map_when_the_last_mission_has_no_areas(client: Client, pack: mappack.MapPack) -> None:
    seeded(areas=False)

    html = client.get("/").content.decode()

    assert PLACEHOLDER not in html
    assert "il2ks/map.js" not in html


def test_home_with_a_pack_costs_no_extra_query(client: Client, pack: mappack.MapPack) -> None:
    from tests.simple_reads import HOME_READS

    seeded()

    assert_simple_reads(client, "/", max_queries=HOME_READS)


def test_sortie_page_shows_the_sortie_map_under_the_quip_and_before_the_summary(
    client: Client, pack: mappack.MapPack
) -> None:
    """Maintainer 2026-12-20: the map sits over "Summary", below the (optional) quip."""
    sid = sortie_pk_of(seeded())

    html = client.get(f"/sorties/{sid}/").content.decode()

    assert 'data-map-mode="sortie"' in html
    assert f'data-map-overlay="/sorties/{sid}/map.geojson"' in html
    assert "il2ks/map.js" in html
    assert html.index(PLACEHOLDER) < html.index(">Summary</h2>") < html.index('id="timeline"')
    if 'class="flavor flavor--sortie"' in html:
        assert html.index('class="flavor flavor--sortie"') < html.index(PLACEHOLDER)


def test_sortie_page_has_the_replay_controls_and_other_maps_do_not(client: Client, pack: mappack.MapPack) -> None:
    """FR-WEB-35: play/pause, slider, clock, speeds and the straight-line note follow the sortie map, hidden until
    map.js has the events; the front and hot spot maps have none."""
    saved = seeded()

    html = client.get(f"/sorties/{sortie_pk_of(saved)}/").content.decode()

    assert html.count('class="map-replay"') == 1
    block = html[html.index('class="map-replay"') :]
    assert block.index("hidden") < block.index("map-replay__play")
    for speed in ("30", "100", "500"):
        assert f'data-speed="{speed}"' in block
    assert 'max="2000"' in block
    assert 'aria-live="polite"' in block
    assert "The plane moves in a straight line between events." in block
    assert html.index(PLACEHOLDER) < html.index('class="map-replay"') < html.index(">Summary</h2>")
    assert "map-replay" not in client.get("/").content.decode()
    assert "map-replay" not in client.get("/hotspots/").content.decode()


def sortie_pk_of(saved: Mission) -> int:
    return PlayerSortie.objects.get(mission=saved, name_at_time="Maverick").pk


def test_sortie_page_without_any_position_has_no_map(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded(positions=False)
    PlayerSortie.objects.filter(mission=saved).update(
        timeline=[entry(0, "spawn", 0, None), entry(1, "landing", 9, [0, 0, 0])]
    )

    html = client.get(f"/sorties/{sortie_pk_of(saved)}/").content.decode()

    assert PLACEHOLDER not in html
    assert "il2ks/map.js" not in html


def test_mission_page_shows_hot_spots_after_the_tiles(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded()

    html = client.get(f"/missions/{saved.pk}/").content.decode()

    assert 'data-map-mode="hotspots"' in html
    assert f'data-map-overlay="/missions/{saved.pk}/map.geojson"' in html
    assert html.index('class="stat-tiles"') < html.index(PLACEHOLDER)
    assert "il2ks/map.js" in html


def test_mission_page_shows_the_map_for_kill_spots_alone_but_not_for_nothing(
    client: Client, pack: mappack.MapPack
) -> None:
    saved = seeded(areas=False)
    assert PLACEHOLDER not in client.get(f"/missions/{saved.pk}/").content.decode()

    spot(saved, STARTED_AT)

    assert PLACEHOLDER in client.get(f"/missions/{saved.pk}/").content.decode()


def test_mission_page_with_a_pack_adds_no_query_when_areas_are_known(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded()

    assert_simple_reads(client, f"/missions/{saved.pk}/", max_queries=CONTEXT_READS + 3)  # as without a pack


def test_the_navigation_lists_hot_spots_only_with_a_pack(client: Client, pack: mappack.MapPack) -> None:
    html = client.get("/").content.decode()
    nav = html[html.index('class="site-nav"') : html.index("</nav>")]

    history = nav[nav.index('class="dropdown nav-history"') : nav.index("</details>")]
    assert '<a href="/hotspots/">Hot spots</a>' in history  # under History (maintainer 2026-12-20)
    assert history.index(">Leaderboards<") < history.index(">Hot spots<")
    assert nav.count(">Hot spots<") == 1


def test_the_history_menu_is_current_on_the_hot_spots_page(client: Client, pack: mappack.MapPack) -> None:
    html = client.get("/hotspots/").content.decode()

    assert '<summary aria-current="page">History</summary>' in html
    assert '<a href="/hotspots/" aria-current="page">Hot spots</a>' in html


# --- the overlays -------------------------------------------------------------------------------------------------
def test_mission_overlay_has_areas_airfields_and_kills(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded()
    spot(saved, STARTED_AT, kind="air_kill", coalition=1)
    spot(saved, STARTED_AT, kind="ground_kill", coalition=2)

    data = geojson(client, f"/missions/{saved.pk}/map.geojson")

    areas = features(data, "area")
    assert [props(a)["side"] for a in areas] == ["redfor", "blufor"]  # the 2-point area is dropped
    ring = ring_of(areas[0])
    assert ring[0] == ring[-1]  # closed
    assert len(ring) == 4
    assert ring_of(areas[1])[0] == ring_of(areas[1])[-1]
    assert ring[:3] == [[124.0, 37.0], [124.0, 37.01], [124.01, 37.01]]  # (x, z) = (0, 0), (1000, 0), (1000, 1000)
    airfields = features(data, "airfield")
    assert [props(a)["side"] for a in airfields] == ["redfor", "none"]
    assert coordinates(airfields[0]) == [124.002, 37.001]
    kills = features(data, "kill")
    assert [(props(k)["kind"], props(k)["side"]) for k in kills] == [("air", "redfor"), ("ground", "blufor")]
    assert props(kills[0])["title"] == "Air kill"
    assert props(kills[1])["title"] == "Ground kill"
    fit = fit_of(data)
    assert fit[0] < 124.0
    assert fit[1] < 37.0
    assert fit[2] > 124.01
    assert fit[3] > 37.01
    assert meta_of(data)["note"] is None


def test_mission_overlay_of_an_old_mission_is_empty(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded(areas=False)

    data = geojson(client, f"/missions/{saved.pk}/map.geojson")

    assert data["features"] == []
    assert data["il2ks"] == {"fit": None, "note": None}


def test_sortie_overlay_has_events_with_groups_times_track_and_fit(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded()

    data = geojson(client, f"/sorties/{sortie_pk_of(saved)}/map.geojson")

    events = features(data, "event")
    assert [props(e)["kind"] for e in events] == ["spawn", "takeoff", "kill", "kill", "bailout", "sortie_end"]
    assert [props(e)["group"] for e in events] == ["start", "start", "air_kill", "ground_kill", "bailout", "end"]
    assert [props(e)["t"] for e in events] == ["0:00", "0:30", "2:05", "2:20", "1:02:05", "1:03:20"]
    assert [props(e)["s"] for e in events] == [0, 30, 125, 140, 3725, 3800]  # FR-WEB-35: the replay's clock
    assert all(props(e)["side"] == "redfor" for e in events)
    assert title_of(events[0]).startswith("Spawned")  # the timeline's own wording
    assert "Kill" in title_of(events[2])
    (track,) = features(data, "track")
    assert props(track)["side"] == "redfor"
    assert coordinates(track) == [coordinates(e) for e in events]  # tick order, only the drawn events
    assert len(features(data, "area")) == 2  # the mission's areas, faintly behind
    west, south, east, north = fit_of(data)
    for lon, lat in (point_of(e) for e in events):
        assert west < lon < east
        assert south < lat < north


def test_sortie_overlay_of_a_blufor_sortie_is_blufor(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded()
    PlayerSortie.objects.filter(mission=saved, name_at_time="Goose").update(
        timeline=[entry(0, "spawn", 0, [1.0, 1.0, 1.0])]
    )

    data = geojson(client, f"/sorties/{sortie_pk('Goose')}/map.geojson")

    assert [props(e)["side"] for e in features(data, "event")] == ["blufor"]
    assert features(data, "track") == []  # one event is no line


def test_hidden_mission_and_hidden_pilot_overlays_are_404(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded()
    sid = sortie_pk_of(saved)
    assert client.get(f"/missions/{saved.pk}/map.geojson").status_code == 200

    Mission.objects.filter(pk=saved.pk).update(is_hidden=True)

    assert client.get(f"/missions/{saved.pk}/map.geojson").status_code == 404
    assert client.get(f"/sorties/{sid}/map.geojson").status_code == 404
    assert client.get("/missions/999999/map.geojson").status_code == 404


def test_overlay_budgets(client: Client, pack: mappack.MapPack) -> None:
    saved = seeded()
    spot(saved, STARTED_AT)

    assert_simple_reads(client, f"/missions/{saved.pk}/map.geojson", max_queries=MIDDLEWARE_READS + 2)  # mission, spots
    # the sortie with its mission, then the game objects its kills name (no counterpart sorties here)
    assert_simple_reads(client, f"/sorties/{sortie_pk_of(saved)}/map.geojson", max_queries=MIDDLEWARE_READS + 2)
    # site row (time zone), spots, latest mission
    assert_simple_reads(client, "/hotspots/map.geojson", max_queries=MIDDLEWARE_READS + 3)


# --- hot spots ----------------------------------------------------------------------------------------------------
def test_hotspots_page_has_the_picker_and_the_map(client: Client, pack: mappack.MapPack) -> None:
    html = client.get("/hotspots/").content.decode()

    assert 'data-map-mode="hotspots"' in html
    assert 'data-map-overlay="/hotspots/map.geojson?range=7d"' in html
    assert "map--big" in html
    assert "il2ks/map.js" in html
    for label in ("Yesterday", "Last 7 days", "Last 30 days", "This tour"):
        assert label in html
    assert 'aria-current="page">Hot spots' in html
    assert (
        'data-map-overlay="/hotspots/map.geojson?range=yesterday"'
        in client.get("/hotspots/?range=yesterday").content.decode()
    )
    assert "range=7d" in client.get("/hotspots/?range=nonsense").content.decode()  # unknown: the default


def test_hotspots_page_costs_only_the_site_context(client: Client, pack: mappack.MapPack) -> None:
    assert_simple_reads(client, "/hotspots/", max_queries=CONTEXT_READS)


def fixed_zone(name: str) -> Callable[[HttpRequest], ZoneInfo]:
    return lambda _request: ZoneInfo(name)


def at_local(zone: str, y: int, m: int, d: int, hh: int, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=ZoneInfo(zone))


def kill_count(client: Client, rng: str) -> int:
    return len(features(geojson(client, f"/hotspots/map.geojson?range={rng}"), "kill"))


def test_ranges_are_calendar_days_in_the_site_time_zone(
    client: Client, pack: mappack.MapPack, monkeypatch: pytest.MonkeyPatch
) -> None:
    zone = "Asia/Seoul"
    monkeypatch.setattr(maps, "site_timezone", fixed_zone(zone))
    monkeypatch.setattr(maps.timezone, "now", lambda: at_local(zone, 2026, 12, 20, 1, 30).astimezone(UTC))
    saved = seeded()
    moments = {
        "before_yesterday": at_local(zone, 2026, 12, 18, 23, 59),
        "yesterday_start": at_local(zone, 2026, 12, 19, 0, 0),  # 2026-12-18 15:00 UTC: UTC's date is still the 18th
        "yesterday_end": at_local(zone, 2026, 12, 19, 23, 59),
        "today": at_local(zone, 2026, 12, 20, 0, 5),
        "day_minus_6": at_local(zone, 2026, 12, 14, 0, 0),
        "day_minus_7": at_local(zone, 2026, 12, 13, 23, 59),
        "day_minus_29": at_local(zone, 2026, 11, 21, 0, 0),
        "day_minus_30": at_local(zone, 2026, 11, 20, 23, 59),
    }
    for when in moments.values():
        spot(saved, when)

    assert kill_count(client, "yesterday") == 2  # yesterday's first and last minute, not today's
    assert kill_count(client, "7d") == 2 + 1 + 1 + 1  # day-6 .. today: before_yesterday and the older ones are out
    assert kill_count(client, "30d") == 7  # all but day_minus_30
    assert kill_count(client, "") == kill_count(client, "7d")  # the default


def test_tour_range_is_the_current_tour_and_hidden_missions_are_left_out(client: Client, pack: mappack.MapPack) -> None:
    old = save(mission((sortie(0, 1),)), meta("2026-10-02_10-00-00", STARTED_AT - timedelta(days=60)))
    current = seeded()
    hidden = save(mission((sortie(0, 1, name="Ghost"),)), meta("2026-10-03_10-00-00", STARTED_AT + timedelta(days=1)))
    assert old.tour_id != current.tour_id
    assert Tour.objects.count() >= 2
    Mission.objects.filter(pk=hidden.pk).update(tour=current.tour, is_hidden=True)
    spot(old, STARTED_AT - timedelta(days=60))
    spot(current, STARTED_AT)
    spot(current, STARTED_AT + timedelta(hours=1))
    spot(hidden, STARTED_AT + timedelta(hours=2))

    assert kill_count(client, "tour") == 2  # not the older tour's, not the hidden mission's
    data = geojson(client, "/hotspots/map.geojson?range=tour")
    assert len(features(data, "area")) == 2  # the latest visible mission's front


def test_hotspots_are_newest_first_and_cut_at_the_cap_with_a_note(
    client: Client, pack: mappack.MapPack, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(maps, "HOTSPOT_CAP", 3)
    saved = seeded()
    for index in range(5):
        spot(saved, STARTED_AT + timedelta(minutes=index), coalition=1 if index == 4 else 2)

    data = geojson(client, "/hotspots/map.geojson?range=tour")

    kills = features(data, "kill")
    assert len(kills) == 3
    assert props(kills[0])["side"] == "redfor"  # the newest first
    assert "3" in str(meta_of(data)["note"])
    assert "newest" in str(meta_of(data)["note"])

    monkeypatch.setattr(maps, "HOTSPOT_CAP", 5)

    assert meta_of(geojson(client, "/hotspots/map.geojson?range=tour"))["note"] is None


def test_the_site_time_zone_comes_from_the_rules(client: Client) -> None:
    SiteSettings.objects.create(pk=1, rule_settings_applied={"tours.timezone": "Asia/Seoul"})
    request = client.get("/").wsgi_request

    assert maps.site_timezone(request) == ZoneInfo("Asia/Seoul")
