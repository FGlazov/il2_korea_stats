"""Log x/z to lon/lat (doc 18 "Calibration", `core.mapgeo`)."""

import math

import pytest

from il2ks.core.mapgeo import Calibration, CalibrationError

# A 2 x 3 grid: columns at z = 0 and 10 km, rows at x = 20, 10 and 0 km (north first). Lon grows with z, lat with x.
NODES = [
    [[124.0, 40.2], [124.0, 40.1], [124.0, 40.0]],
    [[124.1, 40.2], [124.1, 40.1], [124.1, 40.0]],
]


def calibration(**changes: object) -> dict[str, object]:
    data: dict[str, object] = {
        "center_m": [10000, 5000],
        "shift_m": [0, 0],
        "scale": 1,
        "rotation_rad": 0,
        "grid": {"x_top_m": 20000, "x_step_m": 10000, "z_step_m": 10000, "nodes": NODES},
    }
    data.update(changes)
    return data


def test_grid_nodes_map_to_their_lon_lat() -> None:
    cal = Calibration.from_json(calibration())
    assert cal.to_lonlat(20000, 0) == (124.0, 40.2)
    assert cal.to_lonlat(0, 10000) == (124.1, 40.0)


def test_between_nodes_is_bilinear() -> None:
    cal = Calibration.from_json(calibration())
    assert cal.to_lonlat(15000, 5000) == pytest.approx((124.05, 40.15))


def test_the_shift_moves_log_positions_onto_the_grid() -> None:
    """The Korea grid starts ~30 km inside the log's coordinates: a shift of -10 km puts log x 30 km on grid x 20 km."""
    cal = Calibration.from_json(calibration(shift_m=[-10000, 0]))
    assert cal.to_lonlat(30000, 0) == (124.0, 40.2)


def test_rotation_and_scale_turn_about_the_centre() -> None:
    cal = Calibration.from_json(calibration(rotation_rad=math.pi / 2, scale=0.5))
    assert cal.to_grid(10000, 5000) == pytest.approx((10000, 5000))  # the centre stays
    gx, gz = cal.to_grid(12000, 5000)  # 2 km north of the centre: a quarter turn and half the length
    assert (gx, gz) == pytest.approx((10000, 6000))


def test_positions_past_the_edge_extend_the_nearest_cell() -> None:
    cal = Calibration.from_json(calibration())
    lon, lat = cal.to_lonlat(25000, -5000)
    assert lon == pytest.approx(123.95)
    assert lat == pytest.approx(40.25)


@pytest.mark.parametrize(
    "changes",
    [
        {"scale": 0},
        {"scale": "1"},
        {"shift_m": [0]},
        {"center_m": [math.inf, 0]},
        {"grid": {"x_top_m": 0, "x_step_m": 1, "z_step_m": 1, "nodes": [[[0, 0]]]}},
        {"grid": {"x_top_m": 0, "x_step_m": 1, "z_step_m": 1, "nodes": [[[0, 0], [0, 1]], [[0, 0]]]}},
        {"grid": {"x_top_m": 0, "x_step_m": 1, "z_step_m": 1}},
    ],
)
def test_a_malformed_calibration_is_refused(changes: dict[str, object]) -> None:
    with pytest.raises(CalibrationError):
        Calibration.from_json(calibration(**changes))
