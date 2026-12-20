"""Log x/z metres to WGS84 lon/lat for the maps (doc 18 "Calibration", TD-29).

Two steps, both from the map pack's `calibration`:
1. log metres to the pack's grid metres: a rotation and scale about `center_m`, then a shift;
2. grid metres to lon/lat: bilinear between the nodes of the pack's 10 km grid.

Pure Python: the server converts every position it sends to the browser.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Self

type LonLat = tuple[float, float]


class CalibrationError(ValueError):
    """The pack's calibration is missing a key or has the wrong shape."""


@dataclass(frozen=True, slots=True)
class Calibration:
    center_x: float
    center_z: float
    shift_x: float
    shift_z: float
    scale: float
    rotation_rad: float
    x_top_m: float  # grid x of row 0 (the northern edge); rows go south
    x_step_m: float
    z_step_m: float  # grid z of column c is c * z_step_m
    nodes: tuple[tuple[LonLat, ...], ...]  # nodes[column][row]

    @classmethod
    def from_json(cls, data: Mapping[str, object]) -> Self:
        """Read the manifest's `calibration` object (doc 18). Raises `CalibrationError` on anything malformed."""
        try:
            center = _pair(data["center_m"])
            shift = _pair(data["shift_m"])
            grid = data["grid"]
            if not isinstance(grid, Mapping):
                raise CalibrationError("grid must be an object")
            raw_nodes = grid["nodes"]  # pyright: ignore[reportUnknownVariableType]
            if not isinstance(raw_nodes, Sequence):
                raise CalibrationError("grid.nodes must be a list")
            nodes = tuple(tuple(_pair(node) for node in _seq(column)) for column in raw_nodes)  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
            cal = cls(
                center_x=center[0],
                center_z=center[1],
                shift_x=shift[0],
                shift_z=shift[1],
                scale=_num(data["scale"]),
                rotation_rad=_num(data["rotation_rad"]),
                x_top_m=_num(grid["x_top_m"]),  # pyright: ignore[reportUnknownArgumentType]
                x_step_m=_num(grid["x_step_m"]),  # pyright: ignore[reportUnknownArgumentType]
                z_step_m=_num(grid["z_step_m"]),  # pyright: ignore[reportUnknownArgumentType]
                nodes=nodes,
            )
        except KeyError as exc:
            raise CalibrationError(f"missing key {exc}") from exc
        if len(cal.nodes) < 2 or any(len(column) != len(cal.nodes[0]) for column in cal.nodes) or len(cal.nodes[0]) < 2:
            raise CalibrationError("grid.nodes must be a rectangular table of at least 2 x 2 nodes")
        if cal.x_step_m <= 0 or cal.z_step_m <= 0 or cal.scale <= 0:
            raise CalibrationError("steps and scale must be positive")
        return cal

    def to_grid(self, x: float, z: float) -> tuple[float, float]:
        """Log metres to grid metres (step 1)."""
        dx, dz = x - self.center_x, z - self.center_z
        cos, sin = math.cos(self.rotation_rad), math.sin(self.rotation_rad)
        gx = self.scale * (dx * cos - dz * sin) + self.center_x + self.shift_x
        gz = self.scale * (dx * sin + dz * cos) + self.center_z + self.shift_z
        return gx, gz

    def to_lonlat(self, x: float, z: float) -> LonLat:
        """Log x (north) / z (east) metres to (lon, lat), rounded to 6 decimals (~0.1 m). Outside the grid the nearest
        cell is extended, not clamped to its edge, so a position just past the edge still lands past it."""
        gx, gz = self.to_grid(x, z)
        columns, rows = len(self.nodes), len(self.nodes[0])
        c = gz / self.z_step_m
        r = (self.x_top_m - gx) / self.x_step_m
        c0 = min(max(math.floor(c), 0), columns - 2)
        r0 = min(max(math.floor(r), 0), rows - 2)
        fc, fr = c - c0, r - r0
        a0, a1 = self.nodes[c0][r0], self.nodes[c0][r0 + 1]
        b0, b1 = self.nodes[c0 + 1][r0], self.nodes[c0 + 1][r0 + 1]
        lon = (a0[0] * (1 - fr) + a1[0] * fr) * (1 - fc) + (b0[0] * (1 - fr) + b1[0] * fr) * fc
        lat = (a0[1] * (1 - fr) + a1[1] * fr) * (1 - fc) + (b0[1] * (1 - fr) + b1[1] * fr) * fc
        return round(lon, 6), round(lat, 6)


def _num(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise CalibrationError(f"expected a number, got {value!r}")
    if not math.isfinite(value):
        raise CalibrationError("numbers must be finite")
    return float(value)


def _seq(value: object) -> Sequence[object]:
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise CalibrationError(f"expected a list, got {value!r}")
    return value  # pyright: ignore[reportUnknownVariableType]


def _pair(value: object) -> tuple[float, float]:
    items = _seq(value)
    if len(items) != 2:
        raise CalibrationError(f"expected two numbers, got {value!r}")
    return _num(items[0]), _num(items[1])
