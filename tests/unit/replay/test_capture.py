"""Replay scenario tests: capture on enemy territory and landing at friendly airfields (TD-21, il2_stats rules)."""

import pytest

from il2ks.core.logparse.events import Pos
from il2ks.core.replay.areas import Area, distance_to_friendly_territory, point_in_polygon
from tests.unit.replay.builder import FAR, GROUND, Scenario, by_acct

SQUARE = ((9_000.0, 9_000.0), (12_000.0, 9_000.0), (12_000.0, 11_000.0), (9_000.0, 11_000.0))
CHUTE = Pos(FAR.x + 500, FAR.y - 1500, FAR.z)  # inside SQUARE


def _bailout_scenario(area_country: int) -> Scenario:
    sc = Scenario()
    sc.area(1, area_country, SQUARE)
    sc.fly_a()  # coalition 2
    sc.end(110, 0, 101)
    sc.remove_bot(110, 101, CHUTE)
    sc.kill(110.5, -1, 100)
    return sc


def test_bailout_over_enemy_territory_is_captured() -> None:
    a = by_acct(_bailout_scenario(area_country=501).result(), 1)  # 501 = coalition 1 = enemy
    assert a.pilot_fate == "bailed_out"
    assert (a.is_captured, a.pilot_status) == (True, "captured")
    assert a.captured_depth_m is None  # the own side (601) has no area: nothing to measure against


def test_a_capture_records_how_far_inside_enemy_territory_it_was() -> None:
    """Maintainer 2026-12-05: "captured 7 km inside enemy territory" on the sortie page. CHUTE is at x 10 500, and the
    own side's area ends at x 8 000: 2.5 km."""
    sc = _bailout_scenario(area_country=501)
    sc.area(2, 601, ((0.0, 0.0), (8_000.0, 0.0), (8_000.0, 20_000.0), (0.0, 20_000.0)))
    a = by_acct(sc.result(), 1)
    assert a.is_captured
    assert a.captured_depth_m == pytest.approx(2_500.0)


def test_bailout_over_own_territory_is_not_captured() -> None:
    a = by_acct(_bailout_scenario(area_country=601).result(), 1)
    assert (a.is_captured, a.pilot_status) == (False, "healthy")
    assert a.captured_depth_m is None


def test_landing_on_enemy_territory_is_captured() -> None:
    sc = Scenario()
    sc.area(1, 501, SQUARE)
    sc.fly_a()
    sc.land(100, 100, pos=FAR)
    sc.end(110, 100, 101, pos=FAR)
    assert by_acct(sc.result(), 1).is_captured


def test_landing_far_from_a_friendly_airfield_is_a_ditching() -> None:
    sc = Scenario()
    sc.airfield(1, 601, Pos(50_000.0, 10.0, 50_000.0))
    sc.fly_a()
    sc.land(100, 100)
    sc.end(110, 100, 101)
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


def test_distance_to_friendly_territory() -> None:
    own = Area(coalition=2, enabled=True, boundary=SQUARE)
    assert distance_to_friendly_territory(Pos(10_000.0, 0.0, 10_000.0), 2, [own]) == 0.0  # inside
    assert distance_to_friendly_territory(Pos(15_000.0, 0.0, 10_000.0), 2, [own]) == pytest.approx(3_000.0)
    assert distance_to_friendly_territory(Pos(15_000.0, 0.0, 15_000.0), 2, [own]) == pytest.approx(5_000.0)  # corner
    disabled = Area(coalition=2, enabled=False, boundary=SQUARE)
    enemy = Area(coalition=1, enabled=True, boundary=SQUARE)
    assert distance_to_friendly_territory(Pos(15_000.0, 0.0, 10_000.0), 2, [disabled, enemy]) is None


def test_an_overlap_with_own_territory_is_not_a_capture() -> None:
    """Maintainer 2026-12-07: where the enemy's area overlaps the pilot's own (Advance to the North, No Guts No Glory),
    the ground is contested, not enemy territory: no capture."""
    sc = _bailout_scenario(area_country=501)
    sc.area(2, 601, ((10_000.0, 8_000.0), (14_000.0, 8_000.0), (14_000.0, 12_000.0), (10_000.0, 12_000.0)))
    a = by_acct(sc.result(), 1)
    assert (a.is_captured, a.pilot_status) == (False, "healthy")
    assert a.captured_depth_m is None


def test_an_area_owned_by_nobody_is_not_a_capture() -> None:
    """Maintainer 2026-12-07: a neutral area (country 0, coalition 0) on top of an enemy one is no-man's land: no
    capture."""
    sc = _bailout_scenario(area_country=501)
    sc.area(2, 0, SQUARE)
    a = by_acct(sc.result(), 1)
    assert (a.is_captured, a.pilot_status) == (False, "healthy")


def test_the_gap_between_the_sides_is_not_a_capture() -> None:
    """The strip between the two sides' areas that neither side owns (6 to 16 km wide on the September 2026 sample
    missions) is no-man's land: no capture, as before."""
    sc = Scenario()
    sc.area(1, 501, ((20_000.0, 0.0), (40_000.0, 0.0), (40_000.0, 20_000.0), (20_000.0, 20_000.0)))
    sc.area(2, 601, ((0.0, 0.0), (8_000.0, 0.0), (8_000.0, 20_000.0), (0.0, 20_000.0)))
    sc.fly_a()
    sc.end(110, 0, 101)
    sc.remove_bot(110, 101, CHUTE)  # x 10 500: between the two areas
    sc.kill(110.5, -1, 100)
    a = by_acct(sc.result(), 1)
    assert (a.is_captured, a.pilot_status) == (False, "healthy")
