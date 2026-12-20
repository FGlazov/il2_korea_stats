"""Reads for the map overlays (doc 18, FR-WEB-32/34): simple selects over `MissionMapEvent`, none aggregated (TD-22)."""

from dataclasses import dataclass
from datetime import datetime

from il2ks.db.models import Mission, MissionMapEvent, Tour


@dataclass(frozen=True, slots=True)
class KillSpot:
    """One kill credit's position (log metres) and who made it."""

    kind: str  # MapEventKind value: "air_kill" / "ground_kill"
    x: float
    z: float
    killer_coalition: int | None


def _spot(row: tuple[str, float, float, int | None]) -> KillSpot:
    return KillSpot(row[0], row[1], row[2], row[3])


def mission_spots(mission: Mission) -> list[KillSpot]:
    """Every kill spot of one mission, in time order."""
    rows = (
        MissionMapEvent.objects.filter(mission=mission)
        .order_by("tick", "pk")
        .values_list("kind", "x", "z", "killer_coalition")
    )
    return [_spot(row) for row in rows]


def mission_has_spots(mission: Mission) -> bool:
    return MissionMapEvent.objects.filter(mission=mission).exists()


def range_spots(since: datetime | None, until: datetime | None, tour: Tour | None, limit: int) -> list[KillSpot]:
    """The newest `limit` kill spots of the visible missions with `since <= time < until` (a bound may be None); with
    `tour` only that tour's period. The caller asks for one more than it shows to learn whether it cut."""
    rows = MissionMapEvent.objects.filter(mission__is_hidden=False)
    if since is not None:
        rows = rows.filter(time__gte=since)
    if until is not None:
        rows = rows.filter(time__lt=until)
    if tour is not None:
        # The tour's own period, not `mission__tour`: a join through the mission cannot ride the (time, kind) index and
        # sorted the tour's whole table. An event happens after its mission started, so it lies in the mission's tour.
        rows = rows.filter(time__gte=tour.started_at)
        if tour.ended_at is not None:
            rows = rows.filter(time__lt=tour.ended_at)
    ordered = rows.order_by("-time", "-pk").values_list("kind", "x", "z", "killer_coalition")[:limit]
    return [_spot(row) for row in ordered]


def latest_visible_mission() -> Mission | None:
    """The newest visible mission (any, live or finished): the front drawn behind the hot spots."""
    # No `-pk` tie-break: with it SQLite cannot walk `mission_started_list` and sorts the whole table.
    return Mission.objects.visible().order_by("-started_at").first()


def current_tour() -> Tour | None:
    """The newest tour row (what pages call the current tour, `queries.tours.current_tour_of`)."""
    return Tour.objects.order_by("-started_at").first()
