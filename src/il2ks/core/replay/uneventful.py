"""Sorties in which nothing happened (doc 13, "Sorties without anything in them"; maintainer 2026-11-30).

A player who spawns, changes their mind and leaves is no sortie worth showing: `ingest` does not store a sortie marked
`SortieResult.uneventful`. The rule errs on the side of keeping: anything noteworthy keeps the sortie.
"""

from collections.abc import Iterable

from il2ks.core.replay.result import KillResult, SingleAttackerKill, SortieResult

QUIET_TIMELINE_KINDS = frozenset({"spawn", "sortie_end", "disconnect"})
"""What the timeline of a sortie without events holds. Every other entry is something that happened: a takeoff, a hit
given or taken, a kill, a loss, a death, a bailout."""


def ammo_used(sortie: SortieResult) -> bool:
    """Any round, bomb or rocket gone, as far as the log says: the stores at the sortie end (AType 4) against the
    loaded ones, a release event, a gun hit. Without an AType 4 (a disconnect) only the events can tell."""
    left = sortie.ammo_left
    return (
        (left is not None and left != sortie.ammo_loaded)
        or bool(sortie.rounds_fired)
        or sortie.store_releases > 0
        or sortie.rocket_salvos > 0
        or sortie.gun_hits_air > 0
        or sortie.gun_hits_ground > 0
    )


def nothing_happened(sortie: SortieResult) -> bool:
    """The sortie on its own: it is over, the aircraft never left the ground, nothing was done to it and it did
    nothing. A sortie that is still going (a live snapshot has no `sortie_end` for it yet) is never empty: the pilot on
    the parking may still take off."""
    kinds = {entry.kind for entry in sortie.timeline}
    return (
        sortie.outcome == "not_taken_off"
        and "sortie_end" in kinds
        and kinds <= QUIET_TIMELINE_KINDS
        and not (sortie.is_death or sortie.is_plane_lost or sortie.is_captured)
        and sortie.aircraft_status == "unharmed"
        and sortie.pilot_status == "healthy"
        and sortie.damage_taken == 0
        and sortie.pilot_damage == 0
        and not sortie.damage  # no hit or damage exchanged with anybody, in either direction
        and not (sortie.taxi_accident or sortie.strafed_on_ground or sortie.botched_landing)
        and sortie.kills_air == sortie.kills_ground == sortie.assists == 0
        and sortie.friendly_kills == sortie.friendly_hits == 0
        and sortie.friendly_damage == 0
        and not ammo_used(sortie)
    )


def uneventful_sorties(
    sorties: Iterable[SortieResult], kills: Iterable[KillResult], single_attacker_kills: Iterable[SingleAttackerKill]
) -> frozenset[int]:
    """The indexes of the sorties nothing happened in, and that no other record of the mission names.

    A sortie named by a kill, by another sortie's damage breakdown or timeline, or by a kept gunner aboard (the gunner's
    row points at its pilot's) is kept whatever its own facts say, so dropping the others leaves no dangling link."""
    rows = list(sorties)
    quiet = {s.index for s in rows if nothing_happened(s)}
    named: set[int | None] = set()
    for kill in kills:
        named.update((kill.killer_sortie_index, kill.victim_sortie_index))
    named.update(kill.victim_sortie_index for kill in single_attacker_kills)
    for s in rows:
        named.update(exchange.counterpart.sortie_index for exchange in s.damage)
        named.update(entry.counterpart.sortie_index for entry in s.timeline if entry.counterpart is not None)
    quiet -= named
    quiet -= {s.parent_sortie_index for s in rows if s.index not in quiet and s.parent_sortie_index is not None}
    return frozenset(quiet)
