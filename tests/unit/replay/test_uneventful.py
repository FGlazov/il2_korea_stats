"""Sorties in which nothing happened (doc 13, "Sorties without anything in them"; maintainer 2026-11-30).

A player who spawns, changes their mind and leaves has no place in the stats: `SortieResult.uneventful` marks such a
sortie and `ingest` does not store it. Anything noteworthy keeps the sortie: a takeoff, damage or a hit taken (strafed,
a taxiing mishap), a lost aircraft, ammunition used, anything done to somebody else.
"""

from il2ks.core.logparse.events import SortieEndEvent
from il2ks.core.replay.state import Replay
from tests.unit.replay.builder import FAR, GROUND, NO, FakeCatalog, Scenario, by_acct, ids, tick


def _spawn_and_leave(sc: Scenario, t: float = 30) -> None:
    sc.player(0, 100, 101, 1)
    sc.end(t, 100, 101, ammo_used=False)
    sc.remove_bot(t, 101, GROUND)


def test_spawning_and_leaving_is_uneventful() -> None:
    sc = Scenario()
    _spawn_and_leave(sc)
    a = by_acct(sc.result(), 1)
    assert a.outcome == "not_taken_off"
    assert a.uneventful


def test_climbing_out_of_the_parked_aircraft_is_uneventful() -> None:
    """The other way to leave: out of the cockpit, which the game logs as AType 4 `PLID:0` with zero ammunition. That is
    an empty record (doc 12), not "everything fired"."""
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.end(30, 0, 101)
    sc.remove_bot(30, 101, GROUND)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.pilot_fate, a.ammo_left) == ("not_taken_off", "exited_on_ground", None)
    assert a.uneventful


def test_a_long_wait_on_the_ground_is_still_uneventful() -> None:
    sc = Scenario()
    _spawn_and_leave(sc, t=1800)
    assert by_acct(sc.result(), 1).uneventful


def test_a_flight_is_never_uneventful() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.land(600, 100)
    sc.end(650, 100, 101, ammo_used=False)
    assert not by_acct(sc.result(), 1).uneventful


def test_an_air_start_is_never_uneventful() -> None:
    sc = Scenario()
    sc.player(0, 100, 101, 1, in_air=0, pos=FAR)
    sc.end(20, 100, 101, FAR, ammo_used=False)
    assert not by_acct(sc.result(), 1).uneventful


def test_damage_while_taxiing_keeps_the_sortie() -> None:
    """An oopsie on the taxiway: the aircraft is damaged but not lost."""
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.damage(15, NO, 100, 0.08, pos=GROUND)
    sc.end(30, 100, 101, ammo_used=False)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.aircraft_status) == ("not_taken_off", "damaged")
    assert not a.uneventful


def test_a_taxi_accident_keeps_the_sortie() -> None:
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.kill(15, NO, 100, pos=GROUND)
    sc.end(30, 100, 101, ammo_used=False)
    a = by_acct(sc.result(), 1)
    assert (a.is_plane_lost, a.taxi_accident) == (True, True)
    assert not a.uneventful


def test_being_strafed_keeps_the_sortie_even_without_damage() -> None:
    """Hit lines only (the log can omit the damage): the attacker's page names this sortie."""
    sc = Scenario()
    sc.fly_b()
    sc.player(10, 100, 101, 1)
    sc.hit(20, 200, 100)
    sc.end(30, 100, 101, ammo_used=False)
    assert not by_acct(sc.result(), 1).uneventful


def test_a_wounded_pilot_keeps_the_sortie() -> None:
    sc = Scenario()
    sc.fly_b()
    sc.player(10, 100, 101, 1)
    sc.damage(20, 200, 101, 0.2, pos=GROUND)
    sc.end(30, 100, 101, ammo_used=False)
    a = by_acct(sc.result(), 1)
    assert a.pilot_status == "wounded"
    assert not a.uneventful


def test_firing_the_guns_on_the_ground_keeps_the_sortie() -> None:
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.end(30, 100, 101)  # 60 rounds gone
    assert not by_acct(sc.result(), 1).uneventful


def test_shooting_somebody_from_the_parking_keeps_the_sortie() -> None:
    sc = Scenario()
    sc.fly_b()
    sc.player(10, 100, 101, 1)
    sc.hit(20, 100, 200)
    sc.damage(20, 100, 200, 0.1)
    sc.end(30, 100, 101, ammo_used=False)
    assert not by_acct(sc.result(), 1).uneventful


def test_leaving_the_server_from_the_parking_is_uneventful() -> None:
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.remove_bot(25, 101, GROUND)
    sc.disconnect(25.5, 1)
    a = by_acct(sc.result(), 1)
    assert a.pilot_fate == "disconnected"
    assert a.uneventful


def test_parked_when_the_mission_ends_is_uneventful() -> None:
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.mission_end(100)
    sc.end(100.1, 100, 101, ammo_used=False)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.ended_by_mission_end) == ("not_taken_off", True)
    assert a.uneventful


def test_a_sortie_that_is_still_going_is_not_uneventful() -> None:
    """A live snapshot: the pilot sits on the parking right now and may still take off."""
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    replay = Replay(FakeCatalog())
    for event in sc.events:
        replay.feed(event)
    (live,) = replay.snapshot().sorties
    assert (live.outcome, live.uneventful) == ("not_taken_off", False)
    replay.feed(
        SortieEndEvent(
            tick=tick(30), aircraft_id=ids(100), bot_id=ids(101), bullets=100, shells=50, bombs=0, rockets=4, pos=GROUND
        )
    )
    (over,) = replay.snapshot().sorties
    assert over.uneventful
    (final,) = replay.finish().sorties
    assert final.uneventful


def test_a_log_that_stops_with_the_pilot_parked_is_uneventful_once_final() -> None:
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    assert by_acct(sc.result(), 1).uneventful


# --- gunners -----------------------------------------------------------------------------------------------------


def _parked_crew(sc: Scenario) -> None:
    """Pilot (acct 2) and gunner (acct 3) of an IL-10 that never leaves the parking."""
    sc.player(0, 200, 201, 2, aircraft_type="IL-10", country=501)
    sc.player(1, 500, 501, 3, aircraft_type="Turret_IL10", country=501, parent=200)


def test_a_parked_crew_that_leaves_is_uneventful_as_a_whole() -> None:
    sc = Scenario()
    _parked_crew(sc)
    sc.end(40, 500, 501, ammo_used=False)
    sc.end(41, 200, 201, ammo_used=False)
    result = sc.result()
    assert by_acct(result, 2).uneventful
    assert by_acct(result, 3).uneventful


def test_the_pilot_stays_while_the_gunner_has_something_to_show() -> None:
    """The gunner hit an aircraft from the parked IL-10: the gunner's sortie names the pilot's, so both stay."""
    sc = Scenario()
    sc.fly_a()
    _parked_crew(sc)
    sc.hit(20, 500, 100)
    sc.damage(20, 500, 100, 0.1)
    sc.end(40, 500, 501, ammo_used=False)
    sc.end(41, 200, 201, ammo_used=False)
    result = sc.result()
    assert not by_acct(result, 3).uneventful
    assert not by_acct(result, 2).uneventful


def test_a_gunner_who_leaves_a_parked_aircraft_that_flies_later_is_uneventful() -> None:
    sc = Scenario()
    _parked_crew(sc)
    sc.end(40, 500, 501, ammo_used=False)
    sc.takeoff(60, 200)
    sc.land(600, 200)
    sc.end(650, 200, 201, ammo_used=False)
    result = sc.result()
    assert by_acct(result, 3).uneventful
    assert not by_acct(result, 2).uneventful
