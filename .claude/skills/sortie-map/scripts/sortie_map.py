"""Draw one sortie in its map context: the front, the airfields, the escape band, and the aircraft's events.

The one standard script behind the `sortie-map` skill, so every map looks the same. What the site shows comes from
il2ks's own replay of the log (`il2ks.core`), never re-derived: the mission's areas and airfields, the sortie's timeline
(takeoffs, landings, hit rows, kills, the loss, bailout, disconnect, end), its outcome, pilot fate, killer, and the
capture depth, chance and roll. The raw log lines of the aircraft (its id, its pilot bot and its turrets, from its spawn
until the id is reused) add what the timeline leaves out: the flight track, gun bursts, releases, rockets, wheels, and
the positions of hit rows (the replay keeps a hit row's tick, not where it happened).

Every kind of mark is a named layer (`LAYERS`), so a busy map can be thinned with `--hide` or `--only`.

Run from the il2_korea_stats repo root (the il2ks package plus two drawing libraries that aren't project dependencies):

    uv run --with matplotlib --with shapely python .claude/skills/sortie-map/scripts/sortie_map.py \
        --log <mission .txt.zip / .txt / folder of [N].txt parts> --pilot <name> [--at 1:45:05 | --nth 2] --out <png> \
        [--hide guns,wheels | --only track,kills_air,downed]

`--at` is the sortie's spawn as mission time (the "Time" column of a mission page, h:mm:ss or m:ss): the nearest spawn
of that pilot wins. `--nth` picks that pilot's n-th sortie of the mission (1-based). Neither: the pilot's only sortie.
"""

from __future__ import annotations

import argparse
import bisect
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.patches import Polygon as PolygonPatch
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from il2ks.core.catalog.loader import load_default_catalog
from il2ks.core.logparse.events import (
    TICKS_PER_SECOND,
    BailoutEvent,
    BotRemovedEvent,
    DamageEvent,
    Event,
    GunBurstEvent,
    KillEvent,
    LandingEvent,
    ObjectSpawnEvent,
    PlayerSpawnEvent,
    Pos,
    RocketFiredEvent,
    SortieEndEvent,
    StoreReleaseEvent,
    TakeoffEvent,
    WheelsOffEvent,
    WheelsOnEvent,
)
from il2ks.core.logparse.files import group_mission_files, parse_mission
from il2ks.core.logparse.parser import ParseStats
from il2ks.core.replay.capture import capture_chance, capture_roll, capture_seed
from il2ks.core.replay.config import ReplayRules
from il2ks.core.replay.result import KillResult, MissionResult, SortieResult, TimelineEntry
from il2ks.core.replay.state import Replay

# --- the house style: change it here, and every map changes with it -------------------------------------------------
SIDE = {1: ("RED", "#c8453c"), 2: ("BLUE", "#3f6fb5")}  # coalition -> (name, colour), as the site names the sides
NEUTRAL = "#8a8a8a"  # no side: environment, self, unknown
INK = "#222222"
MUTED = "#777777"
GRID = "#dddddd"
AREA_ALPHA = 0.10
BAND_ALPHA = 0.18
FIGSIZE = (16, 8.5)
DPI = 130
ZOOM_PAD_M = 6_000  # around the sortie's own positions on the right panel
AFTER_END_S = 60  # raw lines of the aircraft kept after the sortie's end (a wreck still takes hits and burns)
HIT_SIZE = (5.0, 20.0)  # marker size of a hit row at 0 and 100% damage (by the square root, so area ~ damage)


@dataclass(frozen=True, slots=True)
class Layer:
    marker: str
    size: float
    label: str  # the legend line; "" = no legend entry
    panel: str = "zoom"  # "zoom" or "both"


# Layer name -> how it is drawn. The order is the drawing order (later on top) and the legend order.
LAYERS: dict[str, Layer] = {
    "band": Layer("", 0, "", "both"),  # the escape band (enemy ground near the front)
    "airfields": Layer("^", 9, "airfield (side colour)", "both"),
    "track": Layer("", 0, "track (the aircraft's logged positions)", "both"),
    "guns": Layer(".", 2.5, "gun burst (AType 24)"),
    "stores": Layer("s", 5, "bomb / store released"),
    "rockets": Layer(">", 5, "rockets fired"),
    "wheels": Layer("o", 4, "wheels off / on (hollow)"),
    "spawn": Layer("s", 8, "spawn"),
    "takeoff": Layer("^", 9, "takeoff"),
    "landing": Layer("v", 9, "landing"),
    "repaired": Layer("P", 8, "repaired on the ground"),
    "hits_taken": Layer("o", 0, "hit taken (attacker's colour, area ~ damage)"),
    "hits_given": Layer("o", 0, "hit given (hollow, at the target)"),
    "assists": Layer("+", 10, "assist (target's position)"),
    "kills_ground": Layer("P", 11, "ground kill (target's position)"),
    "kills_air": Layer("*", 15, "air kill (target's position)"),
    "friendly_fire": Layer("*", 12, "friendly kill"),
    "downed": Layer("X", 14, "aircraft lost", "both"),
    "pilot": Layer("h", 11, "crew member killed / died"),
    "bailout": Layer("D", 9, "bailout"),
    "disconnect": Layer("x", 11, "left the server"),
    "end": Layer("o", 18, "sortie end (ring)", "both"),
    "times": Layer("", 0, ""),  # mission-time labels on the big events
}
TIMELINE_LAYER = {  # timeline kind -> layer (hit rows and kills are drawn from their own sources)
    "spawn": "spawn",
    "takeoff": "takeoff",
    "landing": "landing",
    "repaired": "repaired",
    "shot_down": "downed",
    "destroyed": "downed",
    "killed": "pilot",
    "died": "pilot",
    "bailout": "bailout",
    "disconnect": "disconnect",
    "sortie_end": "end",
}


@dataclass(slots=True)
class Raw:
    """The aircraft's own log lines (by ID, within its life), as positions and marks."""

    track: list[tuple[int, Pos]] = field(default_factory=list[tuple[int, Pos]])
    guns: list[Pos] = field(default_factory=list[Pos])
    stores: list[Pos] = field(default_factory=list[Pos])
    rockets: list[Pos] = field(default_factory=list[Pos])
    wheels_off: list[Pos] = field(default_factory=list[Pos])
    wheels_on: list[Pos] = field(default_factory=list[Pos])
    dealt_at: dict[int, list[Pos]] = field(default_factory=dict[int, list[Pos]])  # tick -> target positions damaged

    def at(self, tick: int) -> Pos | None:
        """The aircraft's position at `tick`, linear between the logged positions (clamped at both ends)."""
        if not self.track:
            return None
        ticks = [t for t, _ in self.track]
        i = bisect.bisect_left(ticks, tick)
        if i == 0:
            return self.track[0][1]
        if i == len(ticks):
            return self.track[-1][1]
        (t0, a), (t1, b) = self.track[i - 1], self.track[i]
        f = (tick - t0) / (t1 - t0) if t1 > t0 else 0.0
        return Pos(a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f, a.z + (b.z - a.z) * f)


@dataclass(frozen=True, slots=True)
class Picked:
    result: MissionResult
    sortie: SortieResult
    raw: Raw
    areas: dict[int, BaseGeometry]  # coalition -> enabled area (union of its polygons)
    airfields: list[tuple[int | None, float, float]]  # (coalition, z, x)
    roll: float
    per_km: float


def mission_time(text: str) -> float:
    """'1:45:05' / '45:05' / '40' -> seconds."""
    seconds = 0.0
    for part in text.split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def clock(tick: int) -> str:
    s = int(tick / TICKS_PER_SECOND)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _raw(events: list[Event], s: SortieResult) -> Raw:
    """The lines of the sortie's aircraft, its pilot bot and its turrets, from its spawn until an ID is reused."""
    start = next(
        i
        for i, e in enumerate(events)
        if isinstance(e, PlayerSpawnEvent) and e.tick == s.spawn_tick and e.aircraft_id == s.aircraft_id
    )
    own = {s.aircraft_id, s.bot_id}
    last = s.end_tick + AFTER_END_S * TICKS_PER_SECOND
    raw = Raw(track=[(s.spawn_tick, s.spawn_pos)])
    for e in events[start + 1 :]:
        if e.tick > last:
            break
        if isinstance(e, PlayerSpawnEvent | ObjectSpawnEvent):
            new = e.aircraft_id if isinstance(e, PlayerSpawnEvent) else e.object_id
            if e.parent_id == s.aircraft_id:  # a turret, a gunner, or the pilot bot logged again (AType 12)
                own.add(new)
                if isinstance(e, PlayerSpawnEvent):
                    own.add(e.bot_id)
            elif new in own:
                break  # the ID now names another object
            continue
        match e:
            case DamageEvent() | KillEvent() if e.target_id in own:
                raw.track.append((e.tick, e.pos))
            case DamageEvent() if e.attacker_id in own:
                raw.dealt_at.setdefault(e.tick, []).append(e.pos)
            case GunBurstEvent() if e.object_id in own:
                raw.track.append((e.tick, e.pos))
                raw.guns.append(e.pos)
            case StoreReleaseEvent() if e.object_id in own:
                raw.track.append((e.tick, e.pos))
                raw.stores.append(e.pos)
            case RocketFiredEvent() if e.object_id in own:
                raw.track.append((e.tick, e.pos))
                raw.rockets.append(e.pos)
            case WheelsOffEvent() if e.object_id in own:
                raw.track.append((e.tick, e.pos))
                raw.wheels_off.append(e.pos)
            case WheelsOnEvent() if e.object_id in own:
                raw.track.append((e.tick, e.pos))
                raw.wheels_on.append(e.pos)
            case TakeoffEvent() | LandingEvent() if e.object_id in own:
                raw.track.append((e.tick, e.pos))
            case SortieEndEvent() if e.aircraft_id in own:
                raw.track.append((e.tick, e.pos))
            case BotRemovedEvent() if e.bot_id == s.bot_id:
                raw.track.append((e.tick, e.pos))
            case BailoutEvent() if e.bot_id == s.bot_id:
                raw.track.append((e.tick, e.pos))
            case _:
                pass
    raw.track = [(t, p) for t, p in raw.track if not (p.x == 0 and p.z == 0)]
    raw.track.sort(key=lambda tp: tp[0])  # stable: same-tick lines keep the log's order
    return raw


def load(log: Path, pilot: str, at: str | None, nth: int | None) -> Picked:
    paths = sorted(log.iterdir()) if log.is_dir() else [log]
    logs = group_mission_files(paths, txt_as="archive")
    if len(logs) != 1:
        sys.exit(f"{log}: expected exactly one mission, found {len(logs)}")
    replay = Replay(load_default_catalog())
    events: list[Event] = []
    for event in parse_mission(logs[0], ParseStats()):
        events.append(event)
        replay.feed(event)
    facts = replay._facts  # areas and airfields aren't part of MissionResult
    result = replay.finish()
    mine = [(s, state) for s, state in zip(result.sorties, facts.sorties, strict=True) if s.name == pilot]
    if not mine:
        names = sorted({s.name for s in result.sorties})
        sys.exit(f"no sortie of {pilot!r} in this mission; pilots: {', '.join(names)}")
    if at is not None:
        want = mission_time(at) * TICKS_PER_SECOND
        sortie, state = min(mine, key=lambda p: abs(p[0].spawn_tick - want))
    elif nth is not None:
        sortie, state = mine[nth - 1]
    elif len(mine) == 1:
        sortie, state = mine[0]
    else:
        spawns = ", ".join(clock(s.spawn_tick) for s, _ in mine)
        sys.exit(f"{pilot} flew {len(mine)} sorties (spawns at {spawns}): pick one with --at or --nth")
    areas: dict[int, BaseGeometry] = {}
    for area in facts.areas.values():
        if area.coalition not in SIDE or not area.enabled or len(area.boundary) < 3:
            continue
        poly = Polygon([(z, x) for x, z in area.boundary])  # plot east (z) across, north (x) up
        poly = poly if poly.is_valid else poly.buffer(0)
        areas[area.coalition] = areas[area.coalition].union(poly) if area.coalition in areas else poly
    airfields = [(a.coalition, a.pos.z, a.pos.x) for a in facts.airfields.values()]
    rules = ReplayRules()
    roll = capture_roll(capture_seed(facts, state))
    return Picked(result, sortie, _raw(events, sortie), areas, airfields, roll, rules.capture_chance_per_km)


def _polygons(geom: BaseGeometry) -> list[Polygon]:
    if isinstance(geom, Polygon):
        return [geom] if not geom.is_empty else []
    if isinstance(geom, MultiPolygon):
        return list(geom.geoms)
    return [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]


def _fill(ax: plt.Axes, geom: BaseGeometry, colour: str, alpha: float, *, edge: bool, hatch: str | None = None) -> None:
    for poly in _polygons(geom):
        ax.add_patch(
            PolygonPatch(
                list(poly.exterior.coords),
                closed=True,
                facecolor=colour,
                alpha=alpha,
                edgecolor=colour if edge else "none",
                lw=1.2,
                hatch=hatch,
            )
        )


def _side(coalition: int | None) -> str:
    return SIDE[coalition][1] if coalition in SIDE else NEUTRAL


def _hit_size(damage: float | None) -> float:
    lo, hi = HIT_SIZE
    return lo + (hi - lo) * math.sqrt(min(max(damage or 0.0, 0.0), 1.0))


def summary(p: Picked) -> str:
    s = p.sortie
    lines = [
        (
            f"{s.name}, {s.aircraft_type} ({SIDE.get(s.coalition, ('?', ''))[0]}), spawned {clock(s.spawn_tick)}"
            f" ({s.spawn_type}), ended {clock(s.end_tick)}"
        ),
        f"outcome {s.outcome}, pilot {s.pilot_status} ({s.pilot_fate}), flight {s.flight_time_s / 60:.1f} min",
        f"aircraft lost: {'yes' if s.is_plane_lost else 'no'} ({s.loss_cause}), damage taken {s.damage_taken:.0%}",
        (
            f"kills: {s.kills_air} air, {s.kills_ground} ground, {s.assists} assists; "
            f"{s.rounds_fired if s.rounds_fired is not None else '?'} rounds, "
            f"{s.store_releases} releases, {s.rocket_salvos} rocket salvos"
        ),
    ]
    killers = [
        k
        for k in p.result.kills
        if k.victim_sortie_index == s.index and k.credit == "kill" and k.killer_type is not None
    ]
    if killers:
        k = killers[0]
        who = p.result.sorties[k.killer_sortie_index].name if k.killer_sortie_index is not None else "AI"
        lines.append(f"kill credited to {who} ({k.killer_type}), via {k.via}")
    if s.enemy_depth_m is not None:
        chance = capture_chance(s.enemy_depth_m, p.per_km)
        verdict = "CAPTURED" if s.is_captured else "escaped"
        lines.append(
            f"down {s.enemy_depth_m / 1000:.1f} km inside enemy ground: chance {chance:.0%},"
            f" roll {p.roll:.2f} -> {verdict}"
        )
    else:
        lines.append("not down on enemy ground: no capture roll")
    return "\n".join(lines)


@dataclass(slots=True)
class Mark:
    layer: str
    pos: Pos
    tick: int
    colour: str = INK
    size: float | None = None
    hollow: bool = False


def marks(p: Picked) -> list[Mark]:
    """Every mark of the sortie, by layer (the map draws the ones the filter lets through)."""
    s, raw = p.sortie, p.raw
    own_colour = _side(s.coalition)
    out: list[Mark] = []
    out += [Mark("guns", q, 0, own_colour) for q in raw.guns]
    out += [Mark("stores", q, 0, INK) for q in raw.stores]
    out += [Mark("rockets", q, 0, INK) for q in raw.rockets]
    out += [Mark("wheels", q, 0, MUTED, hollow=True) for q in raw.wheels_off + raw.wheels_on]
    for e in s.timeline:
        if e.kind in ("hit_taken", "hit_given"):
            out += _hit_marks(e, raw)
            continue
        layer = TIMELINE_LAYER.get(e.kind)
        if layer is None:
            continue  # kills, assists and friendly fire come from the kill list (it knows air from ground)
        pos = e.pos if e.pos is not None and not (e.pos.x == 0 and e.pos.z == 0) else raw.at(e.tick)
        if layer == "disconnect":
            pos = raw.at(e.tick)  # the timeline puts the aircraft's last known position here
        if pos is not None:
            out.append(Mark(layer, pos, e.tick, INK, hollow=layer == "end"))
    for k in p.result.kills:
        if k.killer_sortie_index != s.index:
            continue
        pos = k.pos or raw.at(k.tick)
        if pos is not None:
            out.append(Mark(_kill_layer(k), pos, k.tick, _side(k.victim_coalition)))
    return out


def _kill_layer(k: KillResult) -> str:
    if k.is_friendly:
        return "friendly_fire"
    if k.credit != "kill":
        return "assists"
    return "kills_air" if k.victim_kind == "air" else "kills_ground"


def _hit_marks(e: TimelineEntry, raw: Raw) -> list[Mark]:
    size = _hit_size(e.damage)
    who = e.counterpart.coalition if e.counterpart is not None else None
    if e.kind == "hit_taken":
        pos = raw.at(e.tick)
        return [Mark("hits_taken", pos, e.tick, _side(who), size)] if pos is not None else []
    targets = raw.dealt_at.get(e.tick) or ([raw.at(e.tick)] if raw.at(e.tick) is not None else [])
    return [Mark("hits_given", q, e.tick, _side(who), size, hollow=True) for q in targets[:1] if q is not None]


def _draw_mark(ax: plt.Axes, m: Mark) -> None:
    style = LAYERS[m.layer]
    size = m.size if m.size is not None else style.size
    face = "none" if m.hollow else m.colour
    edge = m.colour if m.hollow or m.layer in ("guns", "assists") else ("white" if m.layer != "end" else INK)
    if m.layer == "end":
        edge, face = INK, "none"
    width = 1.8 if m.layer == "end" else (1.2 if m.hollow or m.layer == "assists" else 0.8)
    alpha = 0.55 if m.layer in ("guns", "hits_taken", "hits_given", "wheels") else 1.0
    z = 6 + list(LAYERS).index(m.layer) / 100
    ax.plot(
        m.pos.z, m.pos.x, marker=style.marker, ms=size, mfc=face, mec=edge, mew=width, alpha=alpha, ls="none", zorder=z
    )


TIME_WORD = {
    "takeoff": "takeoff",
    "landing": "landing",
    "kills_air": "air kill",
    "kills_ground": "ground kill",
    "downed": "lost",
    "pilot": "crew killed",
    "bailout": "bailout",
    "disconnect": "left server",
    "end": "end",
}
LABEL_CELL_M = 1_500  # events closer than this share one label


def _time_labels(ax: plt.Axes, all_marks: list[Mark]) -> None:
    """One label per spot: its big events as "m:ss what", in time order, counted when they repeat in a minute."""
    cells: dict[tuple[int, int], list[Mark]] = {}
    for m in all_marks:
        if m.layer in TIME_WORD:
            cells.setdefault((round(m.pos.x / LABEL_CELL_M), round(m.pos.z / LABEL_CELL_M)), []).append(m)
    for group in cells.values():
        group.sort(key=lambda m: m.tick)
        rows: dict[tuple[str, int], tuple[int, int]] = {}  # (layer, minute) -> (first tick, count)
        for m in group:
            key = (m.layer, m.tick // (60 * TICKS_PER_SECOND))
            first, count = rows.get(key, (m.tick, 0))
            rows[key] = (first, count + 1)
        text = "\n".join(
            f"{clock(first)} {f'{count} ' if count > 1 else ''}{TIME_WORD[layer]}{'s' if count > 1 else ''}"
            for (layer, _), (first, count) in rows.items()
        )
        ax.annotate(
            text,
            (group[0].pos.z, group[0].pos.x),
            xytext=(10, -6),
            textcoords="offset points",
            va="top",
            fontsize=7.5,
            color=INK,
            bbox={"boxstyle": "round,pad=0.25", "fc": "white", "ec": "none", "alpha": 0.75},
            zorder=9,
        )


def draw(p: Picked, out: Path, title: str | None, shown: set[str]) -> None:
    s = p.sortie
    own = s.coalition
    enemy = 2 if own == 1 else 1
    band_km = 1 / p.per_km if p.per_km > 0 else 0.0  # where the capture chance is below 100%
    band = (
        p.areas[enemy].intersection(p.areas[own].buffer(band_km * 1000))
        if "band" in shown and band_km and enemy in p.areas and own in p.areas
        else None
    )
    all_marks = [m for m in marks(p) if m.layer in shown]
    pts = [(q.z, q.x) for _, q in p.raw.track]
    fig, axes = plt.subplots(1, 2, figsize=FIGSIZE, gridspec_kw={"width_ratios": [1, 1.35]})
    for ax, zoom in zip(axes, (False, True), strict=True):
        for coalition, geom in p.areas.items():
            _fill(ax, geom, SIDE[coalition][1], AREA_ALPHA, edge=True)
        if band is not None:
            _fill(ax, band, SIDE[enemy][1], BAND_ALPHA, edge=False, hatch="///")
        if "airfields" in shown:
            for coalition, z, x in p.airfields:
                ax.plot(z, x, marker="^", ms=9, color=_side(coalition), mec="white", mew=1, ls="none", zorder=4)
        if pts and "track" in shown:
            ax.plot(
                [z for z, _ in pts], [x for _, x in pts], "-", color=INK, lw=1.1 if zoom else 1.4, alpha=0.7, zorder=5
            )
        for m in all_marks:
            if zoom or LAYERS[m.layer].panel == "both":
                _draw_mark(ax, m)
        if zoom and "times" in shown:
            _time_labels(ax, all_marks)
        if zoom:
            last = s.end_tick + AFTER_END_S * TICKS_PER_SECOND
            every = pts + [(m.pos.z, m.pos.x) for m in all_marks if m.tick <= last]  # a late assist can be far away
            if every:
                zs, xs = [z for z, _ in every], [x for _, x in every]
                half = max(max(zs) - min(zs), max(xs) - min(xs)) / 2 + ZOOM_PAD_M  # square: fills the panel
                cz, cx = (min(zs) + max(zs)) / 2, (min(xs) + max(xs)) / 2
                ax.set_xlim(cz - half, cz + half)
                ax.set_ylim(cx - half, cx + half)
            ax.set_title(title or f"Sortie of {s.name}: {s.aircraft_type}", fontsize=12, color=INK, loc="left")
        else:
            if p.areas:
                bounds = MultiPolygon([q for g in p.areas.values() for q in _polygons(g)]).bounds
                ax.set_xlim(bounds[0], bounds[2])
                ax.set_ylim(bounds[1], bounds[3])
            ax.set_title("Front", fontsize=12, color=INK, loc="left")
        ax.set_aspect("equal")
        ax.tick_params(colors=MUTED, labelsize=8)
        ax.set_xlabel("east (z, m)", color=MUTED, fontsize=9)
        ax.set_ylabel("north (x, m)", color=MUTED, fontsize=9)
        for spine in ax.spines.values():
            spine.set_color(GRID)
    fig.legend(
        handles=_legend(p, band, band_km, enemy, shown, all_marks),
        loc="lower left",
        bbox_to_anchor=(0.36, 0.0),  # right of the summary text
        ncol=3,
        frameon=False,
        fontsize=8.5,
    )
    fig.text(0.01, 0.015, summary(p), fontsize=9.5, color=INK, va="bottom", family="monospace")
    fig.tight_layout(rect=(0, 0.17, 1, 1))
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=DPI)
    print(out)
    print(summary(p))
    counts: dict[str, int] = {}
    for m in all_marks:
        counts[m.layer] = counts.get(m.layer, 0) + 1
    print("marks: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


def _legend(
    p: Picked, band: BaseGeometry | None, band_km: float, enemy: int, shown: set[str], all_marks: list[Mark]
) -> list[Patch | Line2D]:
    handles: list[Patch | Line2D] = [
        Patch(fc=colour, alpha=0.25, ec=colour, label=f"{name} area")
        for c, (name, colour) in SIDE.items()
        if c in p.areas
    ]
    if band is not None:
        handles.append(
            Patch(
                fc=SIDE[enemy][1],
                alpha=0.3,
                hatch="///",
                ec="none",
                label=f"{SIDE[enemy][0]} ground < {band_km:g} km past the front ({p.per_km:.0%}/km capture)",
            )
        )
    present = {m.layer for m in all_marks}
    if "airfields" in shown and p.airfields:
        present.add("airfields")
    if "track" in shown and p.raw.track:
        present.add("track")
    for name, style in LAYERS.items():
        if name not in present or not style.label:
            continue
        if name == "track":
            handles.append(Line2D([], [], color=INK, ls="-", label=style.label))
            continue
        hollow = name in ("wheels", "hits_given", "end")
        size = min(style.size or 9, 10)
        colour = (
            MUTED if name in ("airfields", "hits_taken", "hits_given", "kills_air", "kills_ground", "assists") else INK
        )
        handles.append(
            Line2D(
                [],
                [],
                marker=style.marker,
                ls="none",
                ms=size,
                mfc="none" if hollow else colour,
                mec=colour,
                label=style.label,
            )
        )
    return handles


def _layers(text: str) -> set[str]:
    names = {n.strip() for n in text.split(",") if n.strip()}
    unknown = names - LAYERS.keys()
    if unknown:
        sys.exit(f"unknown layer(s) {', '.join(sorted(unknown))}; layers: {', '.join(LAYERS)}")
    return names


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--log", type=Path, required=True, help="the mission's .txt.zip / .txt, or a folder of its parts")
    ap.add_argument("--pilot", required=True, help="the pilot's name as in the log (NAME:)")
    ap.add_argument("--at", help="spawn as mission time, h:mm:ss or m:ss (a mission page's Time column)")
    ap.add_argument("--nth", type=int, help="the pilot's n-th sortie of the mission, 1-based")
    ap.add_argument("--title", help="title of the zoomed panel, e.g. 'Sortie 5745: Kemnilov's IL-10'")
    ap.add_argument("--hide", default="", help=f"layers to leave out, comma-separated: {', '.join(LAYERS)}")
    ap.add_argument("--only", default="", help="draw only these layers (the areas are always drawn)")
    ap.add_argument("--out", type=Path, required=True, help="the PNG to write (outside the repo and sample_data)")
    args = ap.parse_args()
    shown = _layers(args.only) if args.only else set(LAYERS)
    shown -= _layers(args.hide)
    draw(load(args.log, args.pilot, args.at, args.nth), args.out, args.title, shown)


if __name__ == "__main__":
    main()
