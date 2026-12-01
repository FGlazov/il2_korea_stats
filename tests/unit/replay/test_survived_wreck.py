"""A pilot is dead when the log says so (doc 13, "Loss, death and cause"; maintainer, 2026-11-30).

Two reports from stats.yalu.info: a pilot who crash-landed at the airfield with a missing gear leg, and a wounded pilot
strafed after landing, both ended the sortie from the cockpit and were shown as dead. Their logs have an AType 3 for the
aircraft only: the game writes the pilot's own AType 3 when the pilot dies. The scenarios follow those two logs.

The pilot goes down with a destroyed aircraft only when it was still in the air at the sortie end, where the log can
never say what became of the pilot. Leaving the server is the same question (FR-ING-21): in the air after damage in the
last `disconnect_damage_window_s`, or in a destroyed aircraft still in the air.
"""

import pytest

from il2ks.core.logparse.events import LandingEvent, ObjectId, WheelsOnEvent
from il2ks.core.replay.config import ReplayRules
from il2ks.core.replay.result import SortieResult
from tests.unit.replay.builder import FAR, GROUND, NO, Scenario, by_acct, tick

RUNWAY = GROUND


def _crash_landing(sc: Scenario, *, wheels: bool = True) -> None:
    """The yalu F-86: one hit of 0.3% long before, a touchdown, the aircraft destroyed by its own crash (no attacker on
    the kill line), and the landing event two ticks after the destruction."""
    sc.fly_a()
    sc.fly_b()
    sc.damage(300, 200, 100, 0.003)
    if wheels:
        sc.add(WheelsOnEvent(tick=tick(1000), object_id=ObjectId(100), pos=RUNWAY))
    sc.damage(1007, NO, 100, 0.9, pos=RUNWAY)
    sc.kill(1007, NO, 100, pos=RUNWAY)
    sc.add(LandingEvent(tick=tick(1007) + 2, object_id=ObjectId(100), pos=RUNWAY))


def _strafed_after_landing(sc: Scenario) -> None:
    """The yalu F-51: landed, then the aircraft is destroyed by a strafing MiG, which also wounds the pilot (74%)."""
    sc.fly_a()
    sc.fly_b()
    sc.land(1000, 100)
    sc.damage(1016, 200, 100, 0.06, pos=RUNWAY)
    sc.damage(1016, 200, 101, 0.46, pos=RUNWAY)
    sc.damage(1018, 200, 100, 0.89, pos=RUNWAY)
    sc.kill(1018, 200, 100, pos=RUNWAY)
    sc.damage(1018, 200, 101, 0.28, pos=RUNWAY)


def test_a_crash_landing_the_pilot_walks_away_from_is_not_a_death() -> None:
    sc = Scenario()
    _crash_landing(sc)
    sc.end(1032, 100, 101, pos=RUNWAY)
    sc.remove_bot(1032, 101, RUNWAY)
    a = by_acct(sc.result(), 1)
    assert (a.is_plane_lost, a.aircraft_status, a.damage_taken) == (True, "destroyed", 1.0)
    assert (a.is_death, a.pilot_status, a.pilot_damage) == (False, "healthy", 0.0)
    assert a.pilot_fate == "in_aircraft"


def test_a_crash_landing_without_any_wheel_line_is_still_not_a_death() -> None:
    """A gear-up landing: the landing event after the destruction is the only ground evidence."""
    sc = Scenario()
    _crash_landing(sc, wheels=False)
    sc.end(1032, 100, 101, pos=RUNWAY)
    assert not by_acct(sc.result(), 1).is_death


def test_a_wounded_pilot_strafed_after_landing_is_not_dead() -> None:
    sc = Scenario()
    _strafed_after_landing(sc)
    sc.end(1020.7, 100, 101, pos=RUNWAY)
    sc.remove_bot(1020.7, 101, RUNWAY)
    result = sc.result()
    a, b = by_acct(result, 1), by_acct(result, 2)
    assert (a.is_plane_lost, a.strafed_on_ground, a.outcome) == (True, True, "shot_down")
    assert (a.is_death, a.pilot_status) == (False, "wounded")
    assert a.pilot_damage == pytest.approx(0.74)
    assert b.kills_air == 1  # the kill of the aircraft stays


def test_a_pilot_killed_on_the_ground_is_dead() -> None:
    """The same strafing, but the game logs the pilot's own AType 3."""
    sc = Scenario()
    _strafed_after_landing(sc)
    sc.kill(1018, 200, 101, pos=RUNWAY)
    sc.end(1020.7, 100, 101, pos=RUNWAY)
    a = by_acct(sc.result(), 1)
    assert (a.is_death, a.pilot_status, a.pilot_damage) == (True, "dead", 1.0)


def test_a_taxi_accident_the_pilot_survives_is_an_aircraft_lost_but_no_death() -> None:
    """OQ-32, revised 2026-11-30: the crash before takeoff still costs the aircraft and keeps its flag."""
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.damage(20, NO, 100, 1.0, pos=GROUND)
    sc.kill(20, NO, 100, pos=GROUND)
    sc.end(40, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.is_plane_lost, a.taxi_accident, a.outcome) == (True, True, "crashed")
    assert not a.is_death


def test_ending_the_sortie_in_a_destroyed_aircraft_still_in_the_air_is_a_death() -> None:
    """No ground contact before the end: the pilot went down with the aircraft, whatever the missing line would say."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(100, 200, 100, 0.6)
    sc.kill(101, 200, 100)
    sc.end(110, 100, 101, pos=FAR)
    a = by_acct(sc.result(), 1)
    assert (a.is_plane_lost, a.is_death, a.pilot_status) == (True, True, "dead")


def test_a_wreck_that_reached_the_ground_before_the_sortie_end_did_not_kill_a_pilot_the_log_keeps_alive() -> None:
    """Destroyed low in the air, then the wreck touches the ground (AType 6), and no AType 3 for the pilot."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(100, 200, 100, 0.6)
    sc.kill(101, 200, 100)
    sc.add(LandingEvent(tick=tick(104), object_id=ObjectId(100), pos=GROUND))
    sc.end(130, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.is_plane_lost, a.outcome) == (True, "shot_down")
    assert not a.is_death


# --- leaving the server (FR-ING-21) ------------------------------------------------------------------------------


def _left_server(sc: Scenario, t: float, *, pos: object = None) -> SortieResult:
    """No AType 4: the pilot is removed and the account disconnects (doc 12, the disconnect shape)."""
    sc.remove_bot(t, 101, FAR if pos is None else GROUND)
    sc.disconnect(t + 0.5, 1)
    return by_acct(sc.result(), 1)


def test_leaving_the_server_after_a_crash_landing_is_not_a_death() -> None:
    sc = Scenario()
    _crash_landing(sc)
    a = _left_server(sc, 1032, pos=GROUND)
    assert a.pilot_fate == "disconnected"
    assert (a.is_plane_lost, a.aircraft_status) == (True, "destroyed")
    assert not a.is_death


def test_leaving_the_server_after_landing_a_damaged_aircraft_is_neither_a_death_nor_a_loss() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(980, 200, 100, 0.4)
    sc.land(1000, 100)
    a = _left_server(sc, 1010, pos=GROUND)
    assert (a.is_death, a.is_plane_lost) == (False, False)


def test_leaving_the_server_from_the_air_within_a_minute_of_damage_is_a_death() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(100, 200, 100, 0.4)
    a = _left_server(sc, 150)
    assert (a.is_death, a.is_plane_lost, a.loss_cause) == (True, True, "attacker")
    assert by_acct(sc.result(), 2).kills_air == 1


def test_leaving_the_server_from_the_air_more_than_a_minute_after_the_damage_is_not_a_death() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(100, 200, 100, 0.4)
    a = _left_server(sc, 170)
    assert (a.is_death, a.is_plane_lost) == (False, False)


def test_the_disconnect_window_is_a_rule_setting() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(100, 200, 100, 0.4)
    sc.remove_bot(170, 101, FAR)
    sc.disconnect(170.5, 1)
    assert ReplayRules().disconnect_damage_window_s == 60.0
    assert by_acct(sc.result(ReplayRules(disconnect_damage_window_s=120.0)), 1).is_death


def test_leaving_the_server_in_a_destroyed_aircraft_still_in_the_air_is_a_death() -> None:
    """Destroyed long before (a long fall): no damage in the last minute, but the aircraft never reached the ground."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(100, 200, 100, 0.6)
    sc.kill(101, 200, 100)
    a = _left_server(sc, 200)
    assert (a.is_death, a.is_plane_lost, a.loss_cause) == (True, True, "attacker")
