"""The map data of a saved mission (doc 18): `Mission.map_areas`, `map_airfields` and the `MissionMapEvent` rows."""

from dataclasses import replace

import pytest

from il2ks.core.logparse.events import Pos
from il2ks.core.replay.result import KillResult, MapAirfield, MapArea, MissionResult
from il2ks.db.models import Mission, MissionMapEvent, PlayerSortie
from tests.factories import kill, mission, save, sortie

pytestmark = pytest.mark.django_db


def at(
    k: KillResult, pos: Pos | None, *, killer_coalition: int | None = 1, victim_coalition: int | None = 2
) -> KillResult:
    return replace(k, pos=pos, killer_coalition=killer_coalition, victim_coalition=victim_coalition)


def result(*kills: KillResult) -> MissionResult:
    return mission((sortie(0, 1), sortie(1, 2)), kills)


def events() -> list[MissionMapEvent]:
    return list(MissionMapEvent.objects.order_by("tick"))


def test_kills_with_a_position_become_rows_and_assists_and_position_less_ones_do_not() -> None:
    save(
        result(
            at(kill(100, 0, 1), Pos(1000.4, 55.0, 2000.6)),
            at(kill(200, 0, 1, credit="assist"), Pos(5.0, 0.0, 5.0)),
            at(kill(300, 0, 1), None),
        )
    )
    [row] = events()
    assert (row.tick, row.x, row.z, row.killer_coalition, row.victim_coalition) == (100, 1000.0, 2001.0, 1, 2)
    assert (row.time - Mission.objects.get().started_at).total_seconds() == 2.0  # tick 100 = 2 s


def test_the_kind_follows_the_victim() -> None:
    save(
        result(
            at(kill(100, 0, 1), Pos(1.0, 0.0, 1.0)),
            at(kill(200, 0, None, victim_kind="ground", victim_type="M46 Patton"), Pos(2.0, 0.0, 2.0)),
        )
    )
    assert [e.kind for e in events()] == ["air_kill", "ground_kill"]


def test_the_killer_sortie_is_linked_for_players_and_null_for_ai() -> None:
    save(
        result(
            at(kill(100, 0, 1), Pos(1.0, 0.0, 1.0)),
            at(kill(200, None, 1, killer_type="MiG-15bis"), Pos(2.0, 0.0, 2.0)),
        )
    )
    first, second = events()
    killer = PlayerSortie.objects.get(player__account_uuid=sortie(0, 1).account_uuid)
    assert first.killer_sortie_id == killer.pk
    assert second.killer_sortie_id is None


def test_crashes_without_a_killer_and_fences_are_no_hot_spots() -> None:
    """Review 2026-12-20: a kill line with no credited party (AID -1, `killer_type` None: a crash) is no kill, and a
    fence is on the timeline but never a ground kill (`victim_is_fence`); neither may heat up the map."""
    save(
        result(
            at(kill(100, None, 1, killer_type=None), Pos(1.0, 0.0, 1.0)),
            at(
                replace(kill(200, 0, None, victim_kind="ground", victim_type="Fence"), victim_is_fence=True),
                Pos(2.0, 0.0, 2.0),
            ),
            at(kill(300, 0, 1), Pos(3.0, 0.0, 3.0)),
        )
    )
    assert [e.tick for e in events()] == [300]


def test_a_second_save_rewrites_without_duplicates() -> None:
    first = result(at(kill(100, 0, 1), Pos(1.0, 0.0, 1.0)), at(kill(200, 0, 1), Pos(2.0, 0.0, 2.0)))
    save(first)
    save(first)
    assert len(events()) == 2
    save(result(at(kill(100, 0, 1), Pos(9.0, 0.0, 9.0))))  # live -> final with fewer kills
    [row] = events()
    assert (row.x, row.z) == (9.0, 9.0)


def test_the_rows_go_with_the_mission() -> None:
    mission_row = save(result(at(kill(100, 0, 1), Pos(1.0, 0.0, 1.0))))
    assert MissionMapEvent.objects.count() == 1
    mission_row.delete()
    assert MissionMapEvent.objects.count() == 0


def test_areas_and_airfields_are_stored_rounded_with_neutral_as_null() -> None:
    base = result()
    save(
        replace(
            base,
            map_areas=(
                MapArea(1, ((0.04, 0.0), (10.06, 0.0), (10.0, 10.0))),
                MapArea(0, ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))),
            ),
            map_airfields=(MapAirfield(2, 100.123, 200.987),),
        )
    )
    row = Mission.objects.get()
    assert row.map_areas == [
        {"coalition": 1, "points": [[0.0, 0.0], [10.1, 0.0], [10.0, 10.0]]},
        {"coalition": None, "points": [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]]},
    ]
    assert row.map_airfields == [{"coalition": 2, "x": 100.1, "z": 201.0}]


def test_a_mission_without_map_data_stores_empty_lists() -> None:
    save(result())
    row = Mission.objects.get()
    assert (row.map_areas, row.map_airfields) == ([], [])
