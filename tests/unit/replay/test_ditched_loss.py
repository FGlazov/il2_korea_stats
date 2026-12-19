"""A ditching is a lost aircraft (maintainer 2026-12-19, doc 13 "Loss, death and cause"): an aircraft that comes down
away from a friendly airfield is lost even without an AType 3, and whoever damaged it gets the kill (the usual
damage-based credit, TD-21). The pilot is alive (or captured). Found on stats.yalu.info sortie 5745: an IL-10 shot up
by an F-80 (64% damage) put down in a field and its pilot ended the sortie; the game wrote no AType 3, so the sortie
lost nothing and the F-80 got no kill."""

from il2ks.core.logparse.events import Pos
from tests.unit.replay.builder import FAR, Scenario, by_acct

AWAY = Pos(50_000.0, 10.0, 50_000.0)  # the only friendly airfield, far from FIELD
FIELD = Pos(20_000.0, 50.0, 20_000.0)  # a field where the aircraft comes down, 25 km from every spawn
NEAR = Pos(FIELD.x + 500, FIELD.y, FIELD.z)  # a friendly airfield 500 m from FIELD


def _shot_up_and_ditched(*, airfield: Pos | None = AWAY) -> Scenario:
    """A (F-86, coalition 2) is damaged by B (MiG-15) in the air, lands at FIELD and ends the sortie in the aircraft."""
    sc = Scenario()
    if airfield is not None:
        sc.airfield(1, 601, airfield)
    sc.airfield(2, 501, Pos(-50_000.0, 10.0, -50_000.0))
    sc.fly_a()
    sc.fly_b()
    sc.damage(60, 200, 100, 0.64)
    sc.land(100, 100, FIELD)
    sc.end(120, 100, 101, FIELD)
    sc.end(300, 200, 201)
    return sc


def test_a_ditching_after_enemy_damage_is_a_loss_and_a_kill() -> None:
    result = _shot_up_and_ditched().result()
    a, b = by_acct(result, 1), by_acct(result, 2)
    assert (a.outcome, a.is_plane_lost, a.loss_cause) == ("ditched", True, "attacker")
    assert (a.is_death, a.pilot_fate) == (False, "in_aircraft")
    assert a.aircraft_status == "damaged"  # written off, not destroyed: the damage stays what the log says
    (kill,) = result.kills
    assert (kill.killer_sortie_index, kill.victim_sortie_index) == (b.index, a.index)
    assert (kill.credit, kill.via, kill.is_friendly, kill.victim_kind) == ("kill", "direct", False, "air")
    assert kill.tick == 100 * 50  # the touchdown
    assert b.kills_air == 1
    assert [e.kind for e in b.timeline if e.kind == "kill"] == ["kill"]
    (lost,) = [e for e in a.timeline if e.kind == "shot_down"]
    assert (lost.tick, lost.detail, lost.pos) == (100 * 50, "ditched", FIELD)
    assert lost.counterpart is not None
    assert lost.counterpart.sortie_index == b.index


def test_a_ditching_splits_credit_by_damage() -> None:
    sc = _shot_up_and_ditched()
    sc.fly(300, 301, 3, aircraft_type="MiG-15bis", country=501)
    sc.damage(70, 300, 100, 0.2)
    sc.end(310, 300, 301)
    result = sc.result()
    a, b, c = by_acct(result, 1), by_acct(result, 2), by_acct(result, 3)
    assert [(k.killer_sortie_index, k.credit) for k in result.kills if k.victim_sortie_index == a.index] == [
        (b.index, "kill"),
        (c.index, "assist"),
    ]


def test_a_ditching_nobody_caused_is_a_loss_of_its_own() -> None:
    """Out of fuel, engine trouble: the aircraft is lost all the same, to nobody."""
    sc = Scenario()
    sc.airfield(1, 601, AWAY)
    sc.fly_a()
    sc.land(100, 100, FIELD)
    sc.end(120, 100, 101, FIELD)
    result = sc.result()
    a = by_acct(result, 1)
    assert (a.outcome, a.is_plane_lost, a.loss_cause, a.is_death) == ("ditched", True, "self", False)
    assert [(k.victim_sortie_index, k.killer_sortie_index) for k in result.kills] == [(a.index, None)]


def test_a_damaged_aircraft_that_lands_at_a_friendly_airfield_is_not_lost() -> None:
    result = _shot_up_and_ditched(airfield=NEAR).result()
    a = by_acct(result, 1)
    assert (a.outcome, a.is_plane_lost, a.loss_cause) == ("landed", False, "none")
    assert not result.kills


def test_without_a_logged_friendly_airfield_a_landing_is_no_ditching() -> None:
    result = _shot_up_and_ditched(airfield=None).result()
    a = by_acct(result, 1)
    assert (a.outcome, a.is_plane_lost) == ("landed", False)
    assert not result.kills


def test_leaving_the_server_after_a_ditching_still_loses_the_aircraft() -> None:
    """A disconnect from the ground is no death (FR-ING-21), but the aircraft in the field is lost and credited."""
    sc = _shot_up_and_ditched()
    sc.disconnect(120.5, 1)
    result = sc.result()
    a, b = by_acct(result, 1), by_acct(result, 2)
    assert (a.outcome, a.is_plane_lost, a.loss_cause, a.is_death) == ("ditched", True, "attacker", False)
    assert [(k.killer_sortie_index, k.credit) for k in result.kills] == [(b.index, "kill")]


def test_a_sortie_forced_by_the_mission_end_in_a_field_is_lost() -> None:
    sc = Scenario()
    sc.airfield(1, 601, AWAY)
    sc.fly_a()
    sc.fly_b()
    sc.damage(60, 200, 100, 0.5)
    sc.land(100, 100, FIELD)
    sc.mission_end(1000)
    sc.end(1000.1, 100, 101, FIELD)
    sc.end(1000.2, 200, 201, FAR)
    result = sc.result()
    a, b = by_acct(result, 1), by_acct(result, 2)
    assert (a.outcome, a.is_plane_lost, a.ended_by_mission_end) == ("ditched", True, True)
    assert [(k.killer_sortie_index, k.victim_sortie_index) for k in result.kills] == [(b.index, a.index)]


def test_a_sortie_that_takes_off_again_from_the_field_is_not_lost() -> None:
    """Only where the aircraft comes to rest counts: a field landing followed by a takeoff and a landing at home."""
    sc = Scenario()
    sc.airfield(1, 601, NEAR)
    sc.fly_a()
    sc.land(100, 100, FAR)
    sc.takeoff(200, 100, FAR)
    sc.land(300, 100, FIELD)
    sc.end(320, 100, 101, FIELD)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.is_plane_lost) == ("landed", False)


def test_a_landing_where_the_own_side_spawns_is_no_ditching() -> None:
    """A ground spawn of the own side proves an active friendly field, even without its AType 9 line. A field that is
    not active in the mission (no AType 9, nobody spawns there) is a ditching (maintainer 2026-12-19)."""
    sc = _shot_up_and_ditched()
    sc.player(50, 400, 401, 4, pos=FIELD)  # a team mate spawns on the parking spot of that unlisted field
    sc.end(60, 400, 401, FIELD)
    result = sc.result()
    a = by_acct(result, 1)
    assert (a.outcome, a.is_plane_lost) == ("landed", False)
    assert not [k for k in result.kills if k.victim_sortie_index == a.index]


def test_a_landing_where_the_enemy_spawns_is_a_ditching() -> None:
    sc = _shot_up_and_ditched()
    sc.player(50, 400, 401, 4, aircraft_type="MiG-15bis", country=501, pos=FIELD)
    sc.end(60, 400, 401, FIELD)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.is_plane_lost) == ("ditched", True)


def test_an_air_start_proves_no_field() -> None:
    sc = _shot_up_and_ditched()
    sc.player(50, 400, 401, 4, pos=FIELD, in_air=0)
    sc.end(60, 400, 401, FIELD)
    a = by_acct(sc.result(), 1)
    assert (a.outcome, a.is_plane_lost) == ("ditched", True)
