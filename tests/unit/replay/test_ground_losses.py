"""Ground losses (design_doc/13_game_rules.md, OQ-32): `taxi_accident` and `strafed_on_ground`.

They only label losses that already count as lost planes (a crash before takeoff costs the aircraft; the pilot is dead
only when the log has the pilot's own AType 3, maintainer 2026-11-30, `test_survived_wreck.py`).
- taxi accident = lost, the aircraft never took off before the loss, `loss_cause` self (an air start never qualifies);
- strafed on the ground = lost to an attacker while on the ground: never took off, or landed and not airborne since,
  with significant attacker damage (>= 5% of DMG) after that landing; a damaged aircraft that fails its landing, or
  burns down after it, is crashed (OQ-112, maintainer 2026-10-04) while the kill credit stays;
- gunners are never flagged.

Ids: player A (aircraft 100, bot 101), enemy B (aircraft 200, bot 201), see `builder.py`.
"""

from il2ks.core.replay.config import ReplayRules
from il2ks.core.replay.result import MissionResult, SortieResult
from tests.unit.replay.builder import FAR, GROUND, NO, Scenario, by_acct


def _flags(s: SortieResult) -> tuple[bool, bool]:
    return s.taxi_accident, s.strafed_on_ground


def _parked_a_destroyed(attacker: int, *, with_hits: bool = False) -> MissionResult:
    """A never takes off. `attacker` (an object id, or NO for the environment) destroys the parked aircraft."""
    sc = Scenario()
    sc.fly_b()
    sc.player(0, 100, 101, 1)
    if attacker != NO:
        sc.damage(29, attacker, 100, 0.6, pos=GROUND)
        if with_hits:
            sc.hit(29, attacker, 100)
    sc.kill(30, attacker, 100, pos=GROUND)
    sc.end(30.1, 100, 101, GROUND)
    return sc.result()


# --- taxi accidents -------------------------------------------------------------------------------------------------


def test_crash_before_takeoff_with_no_attacker_is_a_taxi_accident() -> None:
    """It stays a lost plane, the flag is only a label. No death: the log has no AType 3 for the pilot (2026-11-30)."""
    a = by_acct(_parked_a_destroyed(NO), 1)
    assert _flags(a) == (True, False)
    assert (a.outcome, a.is_plane_lost, a.is_death, a.loss_cause) == ("crashed", True, False, "self")
    destroyed = next(e for e in a.timeline if e.kind == "destroyed")
    assert destroyed.detail == "taxi_accident"


def _crash_after_takeoff(seconds: float, rules: ReplayRules | None = None) -> SortieResult:
    """A takes off at 5 s and crashes on its own `seconds` later."""
    sc = Scenario()
    sc.fly_a()
    sc.kill(5 + seconds, NO, 100, pos=FAR)
    sc.end(5 + seconds + 0.1, 100, 101, FAR)
    return by_acct(sc.result(rules), 1)


def test_crash_in_the_first_minute_after_takeoff_is_a_taxi_accident() -> None:
    """Maintainer, 2026-11-03: off the ground, then into the trees or a hill, with nobody else involved."""
    for seconds in (2, 30, 60):
        a = _crash_after_takeoff(seconds)
        assert (a.outcome, a.loss_cause, a.takeoffs) == ("crashed", "self", 1), seconds
        assert _flags(a) == (True, False), seconds
        assert next(e for e in a.timeline if e.kind == "destroyed").detail == "taxi_accident"


def test_crash_more_than_a_minute_after_takeoff_is_not_a_taxi_accident() -> None:
    a = _crash_after_takeoff(61)
    assert (a.outcome, a.loss_cause) == ("crashed", "self")
    assert _flags(a) == (False, False)
    assert next(e for e in a.timeline if e.kind == "destroyed").detail == ""


def test_the_window_after_takeoff_is_a_rule() -> None:
    assert _flags(_crash_after_takeoff(90, ReplayRules(takeoff_accident_s=120.0))) == (True, False)
    assert _flags(_crash_after_takeoff(30, ReplayRules(takeoff_accident_s=0.0))) == (False, False)


def test_crash_soon_after_takeoff_with_attacker_damage_is_not_a_taxi_accident() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(20, 200, 100, 0.3)
    sc.kill(30, NO, 100, pos=FAR)
    sc.end(30.1, 100, 101, FAR)
    a = by_acct(sc.result(), 1)
    assert a.loss_cause == "attacker"
    assert _flags(a) == (False, False)


def test_bailout_soon_after_takeoff_is_not_a_taxi_accident() -> None:
    """The pilot left the aircraft: it did not crash with them at the controls."""
    sc = Scenario()
    sc.fly_a()
    _eject(sc, 30)
    sc.end(30.5, 0, 101)
    sc.remove_bot(31, 101, FAR)
    sc.kill(40, NO, 100, pos=FAR)
    a = by_acct(sc.result(), 1)
    assert (a.pilot_fate, a.loss_cause) == ("bailed_out", "self")
    assert _flags(a) == (False, False)


def test_crash_soon_after_a_takeoff_from_a_resupply_is_a_taxi_accident() -> None:
    """Every takeoff of the sortie counts, not only the first."""
    sc = Scenario()
    sc.fly_a()
    sc.land(300, 100)
    sc.takeoff(400, 100)
    sc.kill(430, NO, 100, pos=FAR)
    sc.end(430.1, 100, 101, FAR)
    a = by_acct(sc.result(), 1)
    assert (a.loss_cause, a.takeoffs) == ("self", 2)
    assert _flags(a) == (True, False)


def test_air_start_crash_is_not_a_taxi_accident() -> None:
    sc = Scenario()
    sc.player(0, 100, 101, 1, in_air=0, pos=FAR)
    sc.kill(10, NO, 100, pos=FAR)
    sc.end(10.1, 100, 101, FAR)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.loss_cause, a.takeoffs) == ("crashed", "self", 0)
    assert _flags(a) == (False, False)


def test_landed_then_destroyed_by_the_environment_is_not_a_taxi_accident() -> None:
    """It did take off earlier in the sortie, so it isn't "before the first takeoff"."""
    sc = Scenario()
    sc.fly_a()
    sc.land(100, 100)
    sc.kill(120, NO, 100, pos=GROUND)
    sc.end(121, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.loss_cause) == ("crashed", "self")
    assert _flags(a) == (False, False)


def test_disconnect_on_the_ground_after_damage_is_no_death_and_no_loss() -> None:
    """FR-ING-21 as of 2026-11-30: leaving the server is a death only from the air. A damaged aircraft that still
    stands on the ground is neither lost nor a taxi accident."""
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.damage(20, NO, 100, 0.4, pos=GROUND)
    sc.disconnect(25, 1)
    sc.remove_bot(25, 101, GROUND)
    a = by_acct(sc.result(), 1)
    assert (a.pilot_fate, a.is_death, a.is_plane_lost, a.loss_cause) == ("disconnected", False, False, "none")
    assert _flags(a) == (False, False)


def test_disconnect_after_wrecking_the_aircraft_on_the_ground_is_a_taxi_accident_without_a_death() -> None:
    """The aircraft was destroyed before the player left (OQ-36): a lost plane like any other crash before takeoff."""
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.damage(20, NO, 100, 1.0, pos=GROUND)
    sc.kill(20, NO, 100, pos=GROUND)
    sc.disconnect(25, 1)
    sc.remove_bot(25, 101, GROUND)
    a = by_acct(sc.result(), 1)
    assert (a.pilot_fate, a.is_death, a.is_plane_lost, a.loss_cause) == ("disconnected", False, True, "self")
    assert _flags(a) == (True, False)


def test_disconnect_on_the_ground_without_damage_is_no_loss_and_no_flag() -> None:
    sc = Scenario()
    sc.player(0, 100, 101, 1)
    sc.disconnect(25, 1)
    sc.remove_bot(25, 101, GROUND)
    a = by_acct(sc.result(), 1)
    assert (a.is_death, a.is_plane_lost) == (False, False)
    assert _flags(a) == (False, False)


def test_gunners_are_never_flagged() -> None:
    sc = Scenario()
    sc.player(0, 200, 201, 2, aircraft_type="IL-10", country=501)
    sc.player(1, 500, 501, 3, aircraft_type="Turret_IL10", country=501, parent=200)
    sc.kill(20, NO, 200, pos=GROUND)
    sc.end(20.1, 500, 501, GROUND)
    sc.end(20.1, 200, 201, GROUND)
    result = sc.result()
    pilot, gunner = by_acct(result, 2), by_acct(result, 3)
    assert (gunner.role, gunner.is_plane_lost) == ("gunner", True)
    assert _flags(gunner) == (False, False)
    assert _flags(pilot) == (True, False)


# --- strafed on the ground ---------------------------------------------------------------------------------------


def test_parked_aircraft_destroyed_by_an_attacker_before_takeoff_is_strafed() -> None:
    result = _parked_a_destroyed(200, with_hits=True)
    a, b = by_acct(result, 1), by_acct(result, 2)
    assert _flags(a) == (False, True)
    # strafed in the parked aircraft, and the log has no AType 3 for the pilot: the aircraft is lost, the pilot lives
    assert (a.outcome, a.is_plane_lost, a.is_death, a.loss_cause) == ("shot_down", True, False, "attacker")
    assert next(e for e in a.timeline if e.kind == "shot_down").detail == "strafed"
    assert b.kills_air == 1  # the kill credit is unchanged


def test_kill_line_naming_an_attacker_is_enough_before_takeoff() -> None:
    """No hit or damage lines (the log can omit them): the kill line alone names the attacker."""
    sc = Scenario()
    sc.fly_b()
    sc.player(0, 100, 101, 1)
    sc.kill(30, 200, 100, pos=GROUND)
    sc.end(30.1, 100, 101, GROUND)
    assert _flags(by_acct(sc.result(), 1)) == (False, True)


def test_landed_aircraft_destroyed_by_an_attacker_is_strafed() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.land(100, 100)
    sc.hit(120, 200, 100)
    sc.damage(120, 200, 100, 0.5, pos=GROUND)
    sc.kill(125, 200, 100, pos=GROUND)
    sc.end(125.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert _flags(a) == (False, True)
    assert (a.outcome, a.loss_cause, a.takeoffs, a.landings) == ("shot_down", "attacker", 1, 1)


def test_landed_after_being_shot_up_in_the_air_then_destroyed_is_strafed() -> None:
    """Maintainer, 2026-10-04: a real landing (AType 6) strictly before the loss, then destroyed by an attacker on the
    ground, is strafing even though the aircraft took damage in the air first."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.hit(80, 200, 100)
    sc.damage(80, 200, 100, 0.6)
    sc.land(100, 100)
    sc.damage(110, 200, 100, 0.2, pos=GROUND)
    sc.kill(115, 200, 100, pos=GROUND)
    sc.end(115.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.loss_cause) == ("shot_down", "attacker")
    assert _flags(a) == (False, True)


def test_crash_landing_after_being_shot_up_is_crashed_not_strafed() -> None:
    """A crash-landing resolves the loss at the landing tick: not a landing. A damaged plane failing its landing is
    damage not done by someone else: crashed (OQ-112); the earlier attacker keeps the kill."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.hit(80, 200, 100)
    sc.damage(80, 200, 100, 0.6)
    sc.damage(100, 200, 100, 0.5, pos=GROUND)
    sc.kill(100, 200, 100, pos=GROUND)
    sc.land(100, 100)
    sc.end(100.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.loss_cause) == ("crashed", "self")
    assert by_acct(sc.result(), 2).kills_air == 1
    assert _flags(a) == (False, False)


def test_a_hit_on_the_pilot_before_a_real_landing_does_not_stop_the_strafing() -> None:
    """The kill line names an attacker after the landing: strafed (the pilot bot hit in the air changes nothing)."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.hit(80, 200, 101)
    sc.land(100, 100)
    sc.kill(120, 200, 100, pos=GROUND)
    sc.end(120.1, 100, 101)
    assert _flags(by_acct(sc.result(), 1)) == (False, True)


def test_shot_up_then_landed_then_destroyed_by_the_environment_is_crashed() -> None:
    """The attacker's damage was all before the landing and the destruction is by the environment: not strafing, and
    the aircraft was not destroyed by another object on the ground, so it is crashed (OQ-112)."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(80, 200, 100, 0.6)
    sc.land(100, 100)
    sc.kill(120, NO, 100, pos=GROUND)
    sc.end(120.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.loss_cause) == ("crashed", "self")
    assert _flags(a) == (False, False)


def test_destroyed_in_the_air_is_not_strafed() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(60, 200, 100, 0.9)
    sc.kill(60.5, 200, 100)
    sc.end(60.6, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.loss_cause) == ("shot_down", "attacker")
    assert _flags(a) == (False, False)


def test_airborne_again_after_a_landing_is_not_strafed() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.land(60, 100)
    sc.takeoff(100, 100)
    sc.damage(150, 200, 100, 0.9)
    sc.kill(151, 200, 100)
    sc.end(151.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert _flags(a) == (False, False)


def test_air_start_shot_down_is_not_strafed() -> None:
    sc = Scenario()
    sc.fly_b()
    sc.player(0, 100, 101, 1, in_air=0, pos=FAR)
    sc.damage(10, 200, 100, 0.9)
    sc.kill(10.5, 200, 100)
    sc.end(10.6, 100, 101)
    assert _flags(by_acct(sc.result(), 1)) == (False, False)


def test_strafed_flag_is_independent_of_the_post_end_window() -> None:
    """The kill line comes 3 s after the sortie end (inside the 5 s ground window): still a ground loss."""
    sc = Scenario()
    sc.fly_b()
    sc.player(0, 100, 101, 1)
    sc.damage(29, 200, 100, 0.9, pos=GROUND)
    sc.end(30, 100, 101, GROUND)
    sc.kill(33, 200, 100, pos=GROUND)
    a = by_acct(sc.result(), 1)
    assert (a.is_plane_lost, _flags(a)) == (True, (False, True))


def test_kill_line_naming_an_earlier_attacker_alone_does_not_make_a_landed_aircraft_strafed() -> None:
    """OQ-112: the attacker's damage was all before the landing and the kill line after it only names him: the
    damaged plane failed its landing (crashed). The kill credit is unchanged."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(80, 200, 100, 0.6)
    sc.land(100, 100)
    sc.kill(120, 200, 100, pos=GROUND)
    sc.end(120.1, 100, 101)
    result = sc.result()
    a = by_acct(result, 1)
    assert (a.outcome, a.loss_cause, a.is_plane_lost, a.is_death) == ("crashed", "self", True, False)
    assert _flags(a) == (False, False)
    assert next(e for e in a.timeline if e.kind == "destroyed").detail == ""
    assert by_acct(result, 2).kills_air == 1


def test_small_damage_after_the_landing_is_not_significant() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(80, 200, 100, 0.6)
    sc.land(100, 100)
    sc.damage(110, 200, 100, 0.02, pos=GROUND)
    sc.kill(120, 200, 100, pos=GROUND)
    sc.end(120.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, _flags(a)) == ("crashed", (False, False))


def test_significant_damage_after_the_landing_is_strafed_even_with_a_threshold_amount() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(80, 200, 100, 0.6)
    sc.land(100, 100)
    sc.damage(110, 200, 100, 0.05, pos=GROUND)
    sc.kill(120, 200, 100, pos=GROUND)
    sc.end(120.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, _flags(a)) == ("shot_down", (False, True))


# --- OQ-112 side effects: failed landing needs a pilot who was still in the aircraft ----------------------------------


def _eject(sc: Scenario, t: float) -> None:
    """The pilot body AType 12 for bot 101 with `PID:-1`: the log shows the ejection."""
    sc.declare(t, 101, "BotPlanePilot_Test", 601, parent=-1, pos=FAR)


def test_a_pilot_killed_in_the_air_is_shot_down_even_if_the_wreck_lands_before_it_is_destroyed() -> None:
    """B kills A's pilot (AType 3 on the bot), the wreck logs AType 6, then AType 3 names B: not a failed landing."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(80, 200, 100, 0.6)
    sc.kill(85, 200, 101)
    sc.land(100, 100)
    sc.kill(120, 200, 100, pos=GROUND)
    sc.end(120.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.loss_cause, a.is_death) == ("shot_down", "attacker", True)


def test_a_pilot_who_bailed_out_before_the_empty_plane_landed_is_not_a_failed_landing() -> None:
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.damage(80, 200, 100, 0.6)
    _eject(sc, 90)
    sc.end(90.5, 0, 101)
    sc.remove_bot(91, 101, FAR)
    sc.land(100, 100)
    sc.kill(120, 200, 100, pos=GROUND)
    a = by_acct(sc.result(), 1)
    assert (a.pilot_fate, a.loss_cause) == ("bailed_out", "attacker")
    assert a.outcome == "shot_down"


def test_a_kill_line_after_a_little_damage_after_the_landing_is_not_strafing() -> None:
    """OQ-112: the kill line counts as evidence only with no attacker damage at all in the log (doc 13)."""
    sc = Scenario()
    sc.fly_a()
    sc.fly_b()
    sc.land(100, 100)
    sc.damage(110, 200, 100, 0.02, pos=GROUND)
    sc.kill(120, 200, 100, pos=GROUND)
    sc.end(120.1, 100, 101)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.loss_cause, _flags(a)) == ("crashed", "self", (False, False))


def test_a_zero_threshold_still_needs_damage_after_the_landing() -> None:
    """`strafed_min_damage = 0`: any damage after the landing counts, but no damage at all does not."""
    rules = ReplayRules(strafed_min_damage=0.0)
    quiet = Scenario()
    quiet.fly_a()
    quiet.fly_b()
    quiet.damage(80, 200, 100, 0.6)
    quiet.land(100, 100)
    quiet.kill(120, 200, 100, pos=GROUND)
    quiet.end(120.1, 100, 101)
    assert _flags(by_acct(quiet.result(rules), 1)) == (False, False)
    loud = Scenario()
    loud.fly_a()
    loud.fly_b()
    loud.damage(80, 200, 100, 0.6)
    loud.land(100, 100)
    loud.damage(110, 200, 100, 0.01, pos=GROUND)
    loud.kill(120, 200, 100, pos=GROUND)
    loud.end(120.1, 100, 101)
    assert _flags(by_acct(loud.result(rules), 1)) == (False, True)
