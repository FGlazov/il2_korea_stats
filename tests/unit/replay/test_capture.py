"""Replay scenario tests: capture on enemy territory and landing at friendly airfields (TD-21, il2_stats rules), and
the capture chance by depth (maintainer 2026-12-07)."""

from dataclasses import replace

import pytest

from il2ks.core.logparse.events import MissionStartEvent, Pos
from il2ks.core.replay.areas import Area, depth_in_enemy_territory, point_in_polygon
from il2ks.core.replay.capture import capture_chance, capture_roll
from il2ks.core.replay.config import ReplayRules
from tests.unit.replay.builder import FAR, GROUND, Scenario, by_acct

SQUARE = ((9_000.0, 9_000.0), (12_000.0, 9_000.0), (12_000.0, 11_000.0), (9_000.0, 11_000.0))
CHUTE = Pos(FAR.x + 500, FAR.y - 1500, FAR.z)  # inside SQUARE: x 10 500, z 10 000, 1 km from its nearest edge
ALWAYS = ReplayRules(capture_chance_per_km=0.0)  # the chance switched off: enemy ground is always a capture
ENEMY_EAST = ((8_000.0, 0.0), (40_000.0, 0.0), (40_000.0, 20_000.0), (8_000.0, 20_000.0))  # CHUTE is 2.5 km inside
OWN_WEST = ((0.0, 0.0), (8_000.0, 0.0), (8_000.0, 20_000.0), (0.0, 20_000.0))  # shares the edge x 8 000


def _bailout_scenario(
    area_country: int, at: Pos = CHUTE, polygon: tuple[tuple[float, float], ...] = SQUARE
) -> Scenario:
    sc = Scenario()
    sc.area(1, area_country, polygon)
    sc.fly_a()  # coalition 2
    sc.end(110, 0, 101)
    sc.remove_bot(110, 101, at)
    sc.kill(110.5, -1, 100)
    return sc


def test_bailout_over_enemy_territory_is_captured() -> None:
    a = by_acct(_bailout_scenario(area_country=501).result(ALWAYS), 1)  # 501 = coalition 1 = enemy
    assert a.pilot_fate == "bailed_out"
    assert (a.is_captured, a.pilot_status) == (True, "captured")


def test_a_capture_records_how_far_inside_enemy_territory_it_was() -> None:
    """Maintainer 2026-12-05: "captured 7 km inside enemy territory" on the sortie page; measured from the edge of the
    enemy's area since 2026-12-07 (the depth the capture chance uses). CHUTE is at x 10 500, the enemy area starts
    at x 8 000: 2.5 km, with or without the own side's area next to it."""
    alone = by_acct(_bailout_scenario(501, polygon=ENEMY_EAST).result(ALWAYS), 1)
    beside = _bailout_scenario(501, polygon=ENEMY_EAST)
    beside.area(2, 601, OWN_WEST)
    with_own = by_acct(beside.result(ALWAYS), 1)
    assert alone.is_captured
    assert with_own.is_captured
    assert alone.enemy_depth_m == pytest.approx(2_500.0)
    assert with_own.enemy_depth_m == pytest.approx(2_500.0)


def test_bailout_over_own_territory_is_not_captured() -> None:
    a = by_acct(_bailout_scenario(area_country=601).result(ALWAYS), 1)
    assert (a.is_captured, a.pilot_status) == (False, "healthy")
    assert a.enemy_depth_m is None


def test_landing_on_enemy_territory_is_captured() -> None:
    sc = Scenario()
    sc.area(1, 501, SQUARE)
    sc.fly_a()
    sc.land(100, 100, pos=FAR)
    sc.end(110, 100, 101, pos=FAR)
    assert by_acct(sc.result(ALWAYS), 1).is_captured


def test_landing_far_from_a_friendly_airfield_is_a_ditching() -> None:
    sc = Scenario()
    sc.airfield(1, 601, Pos(50_000.0, 10.0, 50_000.0))
    sc.fly_a()
    sc.land(100, 100, FAR)  # not at the own spawn point: a ground spawn proves a field (2026-12-19)
    sc.end(110, 100, 101, FAR)
    assert by_acct(sc.result(), 1).outcome == "ditched"


def test_landing_at_a_friendly_airfield_is_a_landing() -> None:
    sc = Scenario()
    sc.airfield(1, 601, Pos(GROUND.x + 500, GROUND.y, GROUND.z))
    sc.airfield(2, 501, Pos(50_000.0, 10.0, 50_000.0))
    sc.fly_a()
    sc.land(100, 100)
    sc.end(110, 100, 101)
    assert by_acct(sc.result(), 1).outcome == "landed"


def test_point_in_polygon() -> None:
    assert point_in_polygon(10_000.0, 10_000.0, SQUARE)
    assert not point_in_polygon(20_000.0, 10_000.0, SQUARE)
    assert not point_in_polygon(10_000.0, 10_000.0, SQUARE[:2])  # fewer than 3 points


def test_depth_in_enemy_territory() -> None:
    enemy = Area(coalition=1, enabled=True, boundary=SQUARE)
    assert depth_in_enemy_territory(Pos(10_500.0, 0.0, 10_000.0), 2, [enemy]) == pytest.approx(1_000.0)
    assert depth_in_enemy_territory(Pos(9_005.0, 0.0, 10_000.0), 2, [enemy]) == pytest.approx(5.0)
    assert depth_in_enemy_territory(Pos(15_000.0, 0.0, 10_000.0), 2, [enemy]) is None  # outside
    assert depth_in_enemy_territory(Pos(10_500.0, 0.0, 10_000.0), 1, [enemy]) is None  # its own side's area
    disabled = Area(coalition=1, enabled=False, boundary=SQUARE)
    assert depth_in_enemy_territory(Pos(10_500.0, 0.0, 10_000.0), 2, [disabled]) is None


def test_an_overlap_with_own_territory_is_not_a_capture() -> None:
    """Maintainer 2026-12-07: where the enemy's area overlaps the pilot's own (Advance to the North, No Guts No Glory),
    the ground is contested, not enemy territory: no capture."""
    sc = _bailout_scenario(area_country=501)
    sc.area(2, 601, ((10_000.0, 8_000.0), (14_000.0, 8_000.0), (14_000.0, 12_000.0), (10_000.0, 12_000.0)))
    a = by_acct(sc.result(ALWAYS), 1)
    assert (a.is_captured, a.pilot_status) == (False, "healthy")
    assert a.enemy_depth_m is None


def test_an_area_owned_by_nobody_is_not_a_capture() -> None:
    """Maintainer 2026-12-07: a neutral area (country 0, coalition 0) on top of an enemy one is no-man's land: no
    capture."""
    sc = _bailout_scenario(area_country=501)
    sc.area(2, 0, SQUARE)
    a = by_acct(sc.result(ALWAYS), 1)
    assert (a.is_captured, a.pilot_status) == (False, "healthy")


def test_the_gap_between_the_sides_is_not_a_capture() -> None:
    """The strip between the two sides' areas that neither side owns (6 to 16 km wide on the September 2026 sample
    missions) is no-man's land: no capture, as before."""
    sc = Scenario()
    sc.area(1, 501, ((20_000.0, 0.0), (40_000.0, 0.0), (40_000.0, 20_000.0), (20_000.0, 20_000.0)))
    sc.area(2, 601, OWN_WEST)
    sc.fly_a()
    sc.end(110, 0, 101)
    sc.remove_bot(110, 101, CHUTE)  # x 10 500: between the two areas
    sc.kill(110.5, -1, 100)
    a = by_acct(sc.result(ALWAYS), 1)
    assert (a.is_captured, a.pilot_status) == (False, "healthy")


# --- the capture chance (maintainer 2026-12-07) -------------------------------------------------------------------
@pytest.mark.parametrize(
    ("depth_m", "chance"),
    [(0.0, 0.0), (5.0, 0.001), (90.0, 0.018), (1_000.0, 0.2), (2_500.0, 0.5), (5_000.0, 1.0), (9_000.0, 1.0)],
)
def test_the_chance_grows_by_twenty_percent_per_km(depth_m: float, chance: float) -> None:
    """+20% per km, gradual: 5 m in is a 0.1% chance, 1 km 20%, from 5 km on certain."""
    assert capture_chance(depth_m, 0.2) == pytest.approx(chance)


def test_a_chance_per_km_of_zero_means_always_captured() -> None:
    """`[replay] capture_chance_per_km = 0` switches the chance off: enemy ground is a capture at any depth, the rule
    before 0.8.5."""
    assert capture_chance(5.0, 0.0) == 1.0
    assert capture_chance(0.0, 0.0) == 1.0


def test_the_roll_is_seeded_so_a_reprocess_gives_the_same_result() -> None:
    """The log has no dice, so the roll is a hash of the mission start (in-game date, time, mission file) and the
    sortie (account, spawn tick, pilot): the same sortie always rolls the same, different ones spread evenly."""
    assert capture_roll("1951.8.29|16:0:0|m.msnbin|acct|120|101") == capture_roll(
        "1951.8.29|16:0:0|m.msnbin|acct|120|101"
    )
    rolls = [capture_roll(f"1951.8.29|16:0:0|m.msnbin|acct|{tick}|101") for tick in range(4_000)]
    assert all(0.0 <= r < 1.0 for r in rolls)
    assert 0.47 < sum(r < 0.5 for r in rolls) / len(rolls) < 0.53
    assert 0.17 < sum(r < 0.2 for r in rolls) / len(rolls) < 0.23


def test_deep_in_enemy_territory_is_always_a_capture_and_the_edge_almost_never() -> None:
    """With the default 20% per km: 6 km in is certain; replaying the same log twice gives the same result."""
    deep = Pos(14_000.0, FAR.y - 1500, 10_000.0)  # 6 km past the edge x 8 000
    sc = _bailout_scenario(501, at=deep, polygon=ENEMY_EAST)
    assert by_acct(sc.result(), 1).is_captured
    edge = Pos(8_005.0, FAR.y - 1500, 10_000.0)  # 5 m in: 0.1%
    first = by_acct(_bailout_scenario(501, at=edge, polygon=ENEMY_EAST).result(), 1)
    again = by_acct(_bailout_scenario(501, at=edge, polygon=ENEMY_EAST).result(), 1)
    assert first.is_captured == again.is_captured
    assert not first.is_captured  # this sortie's roll is above 0.001 (a fixed hash, so this never flips)


def test_a_pilot_who_escapes_capture_still_records_how_far_inside_enemy_territory_they_were() -> None:
    """Maintainer 2026-12-09 (Yalu sortie 2184: down 90 m inside BLUE and not captured): the sortie page says how far
    in the pilot came down when the roll let them get away, too, so the depth is stored for every sortie that ends on
    enemy ground, captured or not."""
    edge = Pos(8_090.0, FAR.y - 1500, 10_000.0)  # 90 m in: 1.8%
    a = by_acct(_bailout_scenario(501, at=edge, polygon=ENEMY_EAST).result(), 1)
    assert not a.is_captured
    assert a.enemy_depth_m == pytest.approx(90.0)


def test_the_roll_is_seeded_on_when_the_mission_was_played() -> None:
    """Maintainer 2026-12-07: the seed is the time the mission was played (the log file's stamp, the mission UID), not
    the in-game date: 2.5 km in (50%), the same sortie gets away in some missions and is captured in others, and the
    in-game date and time play no part."""
    at = Pos(10_500.0, FAR.y - 1500, 10_000.0)
    uids = [f"2026-12-0{day}_20-{minute:02d}-00" for day in range(1, 8) for minute in range(0, 60, 5)]
    captured = [
        by_acct(_bailout_scenario(501, at=at, polygon=ENEMY_EAST).result(mission_uid=uid), 1).is_captured
        for uid in uids
    ]
    assert any(captured)
    assert not all(captured)
    uid = uids[0]
    other_date = _bailout_scenario(501, at=at, polygon=ENEMY_EAST)
    start = other_date.events[0]
    assert isinstance(start, MissionStartEvent)
    other_date.events[0] = replace(start, game_date="1952.3.1", game_time="6:30:0")
    assert by_acct(other_date.result(mission_uid=uid), 1).is_captured == captured[0]
