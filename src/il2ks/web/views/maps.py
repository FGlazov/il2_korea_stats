"""Map overlays and the hot spots page (doc 18, FR-WEB-30..34): GeoJSON in lon/lat for `static/il2ks/map.js`.

Simple reads (TD-22). Everything answers 404 while no map pack is installed (`web.mappack.active_pack()`), and for
hidden missions and sorties where the pages do. The overlays get the page's caching: the ETag middleware keys them on
the data version like every GET (TD-28). The ranges are calendar days in the site's time zone, counted from the request
time: a "yesterday" fetched before midnight is revalidated with the next data change, not at midnight.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Final
from zoneinfo import ZoneInfo

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from il2ks.core.mapgeo import Calibration
from il2ks.db.models import MapEventKind, Mission
from il2ks.queries import maps as reads
from il2ks.queries import missions as mission_reads
from il2ks.queries import sorties as sortie_reads
from il2ks.rule_settings import effective_rules
from il2ks.web import display, map_overlay, mappack
from il2ks.web.admin_rules import base_rules
from il2ks.web.context_processors import site_row
from il2ks.web.map_overlay import Event, Feature, MapSide
from il2ks.web.sortie_view import (
    Lookup,
    counterpart_object_types,
    counterpart_sortie_ids,
    since,
    timeline_entries,
    timeline_position,
    timeline_row,
)

HOTSPOT_CAP: Final = 20_000
"""The most kill spots one hot spots overlay holds (newest first); `il2ks.note` says when it cut."""
GEOJSON: Final = "application/geo+json"

RANGES: Final = ("yesterday", "7d", "30d", "tour")
DEFAULT_RANGE: Final = "7d"
RANGE_LABELS = {
    "yesterday": gettext_lazy("Yesterday"),
    "7d": gettext_lazy("Last 7 days"),
    "30d": gettext_lazy("Last 30 days"),
    "tour": gettext_lazy("This tour"),
}

# The marker style of a timeline kind (doc 18 `group`): what the pilot did to others, what happened to them, the ends.
_GROUPS: Final = {
    "spawn": "start",
    "takeoff": "start",
    "landing": "land",
    "repaired": "land",
    "assist": "assist",
    "friendly_fire": "hit_given",
    "hit_given": "hit_given",
    "bomb_release": "hit_given",
    "rocket_salvo": "hit_given",
    "hit_taken": "hit_taken",
    "damaged": "hit_taken",
    "shot_down": "loss",
    "destroyed": "loss",
    "killed": "loss",
    "died": "loss",
    "bailout": "bailout",
    "disconnect": "end",
    "sortie_end": "end",
}


def _calibration() -> Calibration:
    pack = mappack.active_pack()
    if pack is None:
        raise Http404
    return pack.calibration


def _geojson(document: dict[str, object]) -> HttpResponse:
    return HttpResponse(json.dumps(document, separators=(",", ":")), content_type=GEOJSON)


def _kill_feature(calibration: Calibration, spot: reads.KillSpot) -> Feature:
    air = spot.kind == MapEventKind.AIR_KILL
    return map_overlay.point(
        calibration,
        spot.x,
        spot.z,
        {
            "layer": "kill",
            "kind": "air" if air else "ground",
            "side": map_overlay.side_of_coalition(spot.killer_coalition),
            "title": _("Air kill") if air else _("Ground kill"),
        },
    )


def mission_map(request: HttpRequest, pk: int) -> HttpResponse:
    """`/missions/<pk>/map.geojson`: the mission's areas, airfields and kills."""
    calibration = _calibration()
    mission = mission_reads.visible_mission(pk)
    if mission is None:
        raise Http404
    geometry = map_overlay.mission_geometry(calibration, mission.map_areas, mission.map_airfields)
    features = [
        *geometry.area_features(),
        *geometry.airfield_features(),
        *(_kill_feature(calibration, spot) for spot in reads.mission_spots(mission)),
    ]
    return _geojson(map_overlay.collection(features, map_overlay.fit_box(geometry.points)))


@dataclass(frozen=True, slots=True)
class SortieMap:
    events: list[Event]
    side: MapSide
    mission: Mission


def _sortie_map(pk: int) -> SortieMap:
    """The positioned events of a visible sortie, with the timeline's own wording for the titles (404 when hidden)."""
    sortie = sortie_reads.visible_sortie(pk)
    if sortie is None:
        raise Http404
    lookup = Lookup(
        sortie_reads.sorties_by_id(counterpart_sortie_ids(sortie, [])),
        sortie_reads.objects_by_log_name(counterpart_object_types(sortie)),
    )
    events: list[Event] = []
    for entry in timeline_entries(sortie):
        position = timeline_position(entry)
        if position is None:
            continue
        row = timeline_row(sortie, entry, lookup)
        if row.kind in ("kill", "fence"):
            group = "air_kill" if row.icon == "event/kill-air" else "ground_kill"
        else:
            group = _GROUPS.get(row.kind, "end")
        who = (row.who.name or _("Hidden player")) if row.who is not None else ""
        tick = entry.get("tick")
        events.append(
            Event(
                tick=tick if isinstance(tick, int) else 0,
                x=position[0],
                z=position[1],
                kind=row.kind,
                group=group,
                t=since(sortie.spawned_at, row.at).removeprefix("+"),
                s=max(0, round((row.at - sortie.spawned_at).total_seconds())),
                title=" \N{MIDDLE DOT} ".join(part for part in (row.label, row.text, who) if part),
            )
        )
    side = display.side_of(sortie.country)
    return SortieMap(events, side or "none", sortie.mission)


def sortie_map(request: HttpRequest, pk: int) -> HttpResponse:
    """`/sorties/<pk>/map.geojson`: the sortie's positioned events, the line through them and the mission's areas."""
    calibration = _calibration()
    found = _sortie_map(pk)
    geometry = map_overlay.mission_geometry(calibration, found.mission.map_areas, [])
    features, points = map_overlay.event_features(calibration, found.events, found.side)
    return _geojson(map_overlay.collection([*geometry.area_features(), *features], map_overlay.fit_box(points)))


# --- hot spots ----------------------------------------------------------------------------------------------------
def resolve_range(raw: str) -> str:
    """`?range=` as one of `RANGES`; anything else is the default (a link always shows a page)."""
    return raw if raw in RANGES else DEFAULT_RANGE


def site_timezone(request: HttpRequest) -> ZoneInfo:
    """The site's time zone (the tours' zone: the admin's setting over the server's)."""
    rules = effective_rules(base_rules(), site_row(request).rule_settings_applied)
    return ZoneInfo(rules.tours.timezone_name)


def range_bounds(key: str, now: datetime, zone: ZoneInfo) -> tuple[datetime | None, datetime | None]:
    """[since, until) of a range in UTC: calendar days of `zone`. Yesterday is the one whole day before today; the 7
    and 30 day ranges are that many calendar days ending with today (so far)."""
    midnight = datetime.combine(now.astimezone(zone).date(), time.min, tzinfo=zone)

    def day(offset: int) -> datetime:
        local = datetime.combine(midnight.date() - timedelta(days=offset), time.min)
        return local.replace(tzinfo=zone).astimezone(UTC)

    match key:
        case "yesterday":
            return day(1), day(0)
        case "7d":
            return day(6), None
        case "30d":
            return day(29), None
        case _:
            return None, None


def hotspots_map(request: HttpRequest) -> HttpResponse:
    """`/hotspots/map.geojson?range=yesterday|7d|30d|tour`: the kill spots of the range (newest first, at most
    `HOTSPOT_CAP`) and the latest mission's areas."""
    calibration = _calibration()
    key = resolve_range(request.GET.get("range", ""))
    since_, until = range_bounds(key, timezone.now(), site_timezone(request))
    tour = reads.current_tour() if key == "tour" else None
    note: str | None = None
    if key == "tour" and tour is None:
        spots: list[reads.KillSpot] = []
    else:
        spots = reads.range_spots(since_, until, tour, HOTSPOT_CAP + 1)
        if len(spots) > HOTSPOT_CAP:
            spots = spots[:HOTSPOT_CAP]
            note = _("Showing the newest %(n)s kills of this range.") % {"n": display.num(HOTSPOT_CAP)}
    latest = reads.latest_visible_mission()
    geometry = map_overlay.mission_geometry(calibration, latest.map_areas if latest else [], [])
    features = [*geometry.area_features(), *(_kill_feature(calibration, spot) for spot in spots)]
    return _geojson(map_overlay.collection(features, None, note))


def hotspots(request: HttpRequest) -> HttpResponse:
    """`/hotspots/?range=`: the hot spots map of many missions with its range picker (FR-WEB-34)."""
    if mappack.active_pack() is None:
        raise Http404
    key = resolve_range(request.GET.get("range", ""))
    return render(
        request,
        "il2ks/hotspots.html",
        {
            "page_title": _("Hot spots"),
            "range": key,
            "range_options": [(value, RANGE_LABELS[value]) for value in RANGES if value != DEFAULT_RANGE],
            "default_range_label": RANGE_LABELS[DEFAULT_RANGE],
            "map_overlay_url": reverse("web:hotspots-map") + f"?range={key}",
            "map_label": _("Map of where kills happened"),
        },
    )
