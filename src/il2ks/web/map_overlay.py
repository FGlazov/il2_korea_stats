"""Overlay GeoJSON builders for the map pages (doc 18 "Overlay GeoJSON"): log metres in, lon/lat features out.

Pure presentation: the views read, this module only reshapes. Text in `title` comes in already translated.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from il2ks.core.mapgeo import Calibration, LonLat

type MapSide = Literal["redfor", "blufor", "none"]
type Feature = dict[str, object]

FIT_MARGIN = 0.15  # of the box's span, each side
FIT_MIN_MARGIN_DEG = 0.03  # a lone event still gets a usable box


def side_of_coalition(coalition: object) -> MapSide:
    """Coalition 1 is REDFOR, 2 BLUFOR, anything else (or none) no side."""
    if coalition == 1:
        return "redfor"
    if coalition == 2:
        return "blufor"
    return "none"


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def point(calibration: Calibration, x: float, z: float, properties: Mapping[str, object]) -> Feature:
    lon, lat = calibration.to_lonlat(x, z)
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": dict(properties)}


def close_ring(ring: list[list[float]]) -> list[list[float]]:
    return ring if ring[0] == ring[-1] else [*ring, ring[0]]


@dataclass(frozen=True, slots=True)
class MissionGeometry:
    """A mission's areas (closed rings) and airfields in lon/lat, and the points they span."""

    areas: list[tuple[MapSide, list[list[float]]]]
    airfields: list[tuple[MapSide, LonLat]]

    @property
    def points(self) -> list[LonLat]:
        return [(p[0], p[1]) for _, ring in self.areas for p in ring] + [lonlat for _, lonlat in self.airfields]

    def area_features(self) -> list[Feature]:
        return [
            {
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {"layer": "area", "side": side},
            }
            for side, ring in self.areas
        ]

    def airfield_features(self) -> list[Feature]:
        return [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {"layer": "airfield", "side": side},
            }
            for side, (lon, lat) in self.airfields
        ]


def mission_geometry(calibration: Calibration, areas: object, airfields: object) -> MissionGeometry:
    """`Mission.map_areas` and `map_airfields` in lon/lat. Rings are closed; malformed entries and areas under 3 points
    are dropped."""
    rings: list[tuple[MapSide, list[list[float]]]] = []
    for item in cast("list[object]", areas) if isinstance(areas, list) else []:
        if not isinstance(item, dict):
            continue
        area = cast("dict[str, object]", item)
        points = area.get("points")
        ring: list[list[float]] = []
        for raw in cast("list[object]", points) if isinstance(points, list) else []:
            pair = cast("list[object]", raw) if isinstance(raw, list | tuple) else []
            x, z = (_number(pair[0]), _number(pair[1])) if len(pair) == 2 else (None, None)
            if x is not None and z is not None:
                lon, lat = calibration.to_lonlat(x, z)
                ring.append([lon, lat])
        if len(ring) >= 3:
            rings.append((side_of_coalition(area.get("coalition")), close_ring(ring)))
    fields: list[tuple[MapSide, LonLat]] = []
    for item in cast("list[object]", airfields) if isinstance(airfields, list) else []:
        if not isinstance(item, dict):
            continue
        field = cast("dict[str, object]", item)
        x, z = _number(field.get("x")), _number(field.get("z"))
        if x is not None and z is not None:
            fields.append((side_of_coalition(field.get("coalition")), calibration.to_lonlat(x, z)))
    return MissionGeometry(rings, fields)


def fit_box(points: Iterable[LonLat]) -> list[float] | None:
    """[west, south, east, north] around `points` with a margin, or None without points."""
    found = list(points)
    if not found:
        return None
    west, east = min(p[0] for p in found), max(p[0] for p in found)
    south, north = min(p[1] for p in found), max(p[1] for p in found)
    pad_x = max((east - west) * FIT_MARGIN, FIT_MIN_MARGIN_DEG)
    pad_y = max((north - south) * FIT_MARGIN, FIT_MIN_MARGIN_DEG)
    return [round(west - pad_x, 6), round(south - pad_y, 6), round(east + pad_x, 6), round(north + pad_y, 6)]


def collection(
    features: Sequence[Feature], fit: list[float] | None = None, note: str | None = None
) -> dict[str, object]:
    """The FeatureCollection with the `il2ks` foreign member (`fit`, `note`)."""
    return {"type": "FeatureCollection", "features": list(features), "il2ks": {"fit": fit, "note": note}}


@dataclass(frozen=True, slots=True)
class Event:
    """One sortie event with a position, ready to draw."""

    tick: int
    x: float
    z: float
    kind: str
    group: str
    t: str
    s: int  # whole seconds since spawn, for the replay (FR-WEB-35)
    title: str


def event_features(
    calibration: Calibration, events: Sequence[Event], side: MapSide
) -> tuple[list[Feature], list[LonLat]]:
    """The `event` features and the `track` line through them in tick order (none with fewer than two events), plus the
    positions (for the fit box)."""
    ordered = sorted(events, key=lambda e: e.tick)
    positions = [calibration.to_lonlat(e.x, e.z) for e in ordered]
    features: list[Feature] = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "layer": "event",
                "kind": e.kind,
                "group": e.group,
                "t": e.t,
                "s": e.s,
                "title": e.title,
                "side": side,
            },
        }
        for e, (lon, lat) in zip(ordered, positions, strict=True)
    ]
    if len(positions) >= 2:
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": [[lon, lat] for lon, lat in positions]},
                "properties": {"layer": "track", "side": side},
            }
        )
    return features, positions
