"""The final map state in the result (doc 18): enabled areas with their last owner, and the airfields."""

from il2ks.core.logparse.events import InfluenceAreaEvent, ObjectId, Pos
from il2ks.core.replay.result import MapAirfield, MapArea
from tests.unit.replay.builder import Scenario

SQUARE = ((0.0, 0.0), (1000.0, 0.0), (1000.0, 1000.0), (0.0, 1000.0))


def test_enabled_areas_and_airfields_are_in_the_result() -> None:
    sc = Scenario()
    sc.area(1, 501, SQUARE)
    sc.area(2, 601, ((5.0, 5.0), (9.0, 5.0), (9.0, 9.0)))
    sc.airfield(7, 601, Pos(100.0, 20.0, 200.0))
    sc.mission_end(10)
    result = sc.result()
    assert result.map_areas == (MapArea(1, SQUARE), MapArea(2, ((5.0, 5.0), (9.0, 5.0), (9.0, 9.0))))
    assert result.map_airfields == (MapAirfield(2, 100.0, 200.0),)


def test_disabled_areas_are_left_out() -> None:
    sc = Scenario()
    sc.area(1, 501, SQUARE)
    sc.add(InfluenceAreaEvent(tick=5, area_id=ObjectId(1), country=501, enabled=False, bc=(0, 0, 0)))
    sc.area(2, 601, SQUARE)
    sc.mission_end(10)
    assert [a.coalition for a in sc.result().map_areas] == [2]


def test_an_area_that_changed_owner_has_its_last_owner() -> None:
    sc = Scenario()
    sc.area(1, 501, SQUARE)
    sc.add(InfluenceAreaEvent(tick=500, area_id=ObjectId(1), country=601, enabled=True, bc=(0, 0, 0)))
    sc.mission_end(20)
    assert [a.coalition for a in sc.result().map_areas] == [2]


def test_a_mission_without_areas_has_none() -> None:
    sc = Scenario()
    sc.mission_end(10)
    result = sc.result()
    assert (result.map_areas, result.map_airfields) == ((), ())
