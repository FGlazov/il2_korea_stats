"""Influence areas (AType 13/14) and airfields (AType 9): "on enemy territory" and "back at base" checks (TD-21).

Korea area boundaries are 2D `(x, z)` polygons (doc 12).
"""

import math
from dataclasses import dataclass

from il2ks.core.logparse.events import Pos

AIRFIELD_RADIUS_M = 4000.0  # Derived from il2_stats (MIT), see NOTICE: Airfield.on_airfield


@dataclass(slots=True)
class Area:
    coalition: int | None
    enabled: bool
    boundary: tuple[tuple[float, float], ...] = ()


@dataclass(slots=True)
class Airfield:
    coalition: int | None
    pos: Pos


def point_in_polygon(x: float, z: float, polygon: tuple[tuple[float, float], ...]) -> bool:
    """Ray casting on the (x, z) plane.

    # Derived from il2_stats (MIT), see NOTICE: mission_report/helpers.py point_in_polygon
    """
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    p1x, p1z = polygon[0]
    for i in range(1, n + 1):
        p2x, p2z = polygon[i % n]
        if min(p1z, p2z) < z <= max(p1z, p2z) and x <= max(p1x, p2x):
            # p1z != p2z here: the strict bounds above can't hold for a horizontal edge
            crosses = p1x == p2x or x <= (z - p1z) * (p2x - p1x) / (p2z - p1z) + p1x
            if crosses:
                inside = not inside
        p1x, p1z = p2x, p2z
    return inside


def on_enemy_territory(pos: Pos, coalition: int, areas: list[Area]) -> bool:
    """Inside an enabled area of another (non-neutral) coalition, and not inside an enabled area of the own coalition
    or of nobody (neutral, or a country outside `CNTRS`): an overlap is contested ground and a neutral area no-man's
    land, neither is a capture (maintainer 2026-12-07). Outside every area is no capture either.

    # Derived from il2_stats (MIT), see NOTICE: Object.is_on_enemy_territory (the overlap and neutral rules are ours)
    """
    enemy = False
    for area in areas:
        if not area.enabled or not point_in_polygon(pos.x, pos.z, area.boundary):
            continue
        if area.coalition in (None, 0, coalition):
            return False
        enemy = True
    return enemy


def _segment_distance(x: float, z: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    (ax, az), (bx, bz) = a, b
    dx, dz = bx - ax, bz - az
    length2 = dx * dx + dz * dz
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (z - az) * dz) / length2))
    return math.hypot(x - ax - t * dx, z - az - t * dz)


def depth_in_enemy_territory(pos: Pos, coalition: int, areas: list[Area]) -> float | None:
    """Metres (horizontal) from `pos` to the nearest edge of the enemy area it lies in: how far past the enemy's line
    the pilot came down (the capture chance and the sortie page's "km inside enemy territory", maintainer 2026-12-07).
    None when `pos` is not on enemy territory (`on_enemy_territory`: outside, own, contested or nobody's ground)."""
    if not on_enemy_territory(pos, coalition, areas):
        return None
    containing = [
        a.boundary
        for a in areas
        if a.enabled and a.coalition not in (None, 0, coalition) and point_in_polygon(pos.x, pos.z, a.boundary)
    ]
    return min(
        _segment_distance(pos.x, pos.z, boundary[i - 1], boundary[i])
        for boundary in containing
        for i in range(len(boundary))
    )


def at_friendly_airfield(pos: Pos, coalition: int, airfields: list[Airfield]) -> bool:
    """Within 4 km (horizontal) of an airfield of the same coalition. No airfields logged = can't tell = True."""
    friendly = [a for a in airfields if a.coalition == coalition]
    if not airfields:
        return True
    return any(math.hypot(a.pos.x - pos.x, a.pos.z - pos.z) <= AIRFIELD_RADIUS_M for a in friendly)


def nearest_airfield(pos: Pos, airfields: list[Airfield], radius_m: float) -> Airfield | None:
    """The closest airfield of any coalition within `radius_m` (horizontal), or None."""
    closest = min(airfields, key=lambda a: math.hypot(a.pos.x - pos.x, a.pos.z - pos.z), default=None)
    if closest is None or math.hypot(closest.pos.x - pos.x, closest.pos.z - pos.z) > radius_m:
        return None
    return closest
