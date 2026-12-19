"""Per-sortie breakdowns: damage exchanges per counterpart, hits per ammo type, friendly fire, and the key-event
timeline (TD-08)."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from il2ks.core.replay.damage import CountedDamage, counted_damage, damaged_at
from il2ks.core.replay.fate import crew_death
from il2ks.core.replay.judge import Verdict
from il2ks.core.replay.model import MissionFacts, Party, SortieState, TrackedObject, is_gun_ammo, party_of
from il2ks.core.replay.result import AmmoHits, Counterpart, DamageExchange, KillResult, TimelineEntry


@dataclass(frozen=True, slots=True)
class GunHits:
    """Gun hits (bullets and shells; no ordnance, no explosions) a sortie gave, by what they landed on: an aircraft (or
    its crew and turrets) or anything else (vehicles, ships, statics, ...). Friendly targets count too."""

    air: int = 0
    ground: int = 0


type Breakdown = tuple[tuple[DamageExchange, ...], tuple[AmmoHits, ...], GunHits]


@dataclass(slots=True)
class _Exchange:
    counterpart: Counterpart
    dealt: float = 0.0
    taken: float = 0.0
    hits_dealt: int = 0
    hits_taken: int = 0


@dataclass(slots=True)
class _Breakdown:
    exchanges: dict[tuple[str, int], _Exchange] = field(default_factory=dict[tuple[str, int], _Exchange])
    given: dict[str, int] = field(default_factory=dict[str, int])
    received: dict[str, int] = field(default_factory=dict[str, int])
    gun_air: int = 0
    gun_ground: int = 0

    def exchange(self, party: Party) -> _Exchange:
        index = party.index if isinstance(party, SortieState) else None
        obj_type = party.aircraft_type if isinstance(party, SortieState) else party.object_type
        key = (obj_type, -1 if index is None else index)
        found = self.exchanges.get(key)
        if found is None:
            coalition = party.coalition
            found = self.exchanges[key] = _Exchange(Counterpart(obj_type, index, coalition))
        return found


def _counted_on(obj: TrackedObject, target_party: Party, verdicts: dict[int, Verdict]) -> list[CountedDamage]:
    """The damage that counts on one object (`damage.py`): the aircraft's (or vehicle's) own lines, capped at 100% per
    flight leg for a player sortie (up to its cutoff), at 100% in all for any other object. Damage to a pilot, gunner
    or crew bot, or to a turret of any aircraft (player or AI), is not damage to the aircraft and is left out, so the
    dealt amount against one aircraft never exceeds 100%."""
    if obj.is_bot:
        return []
    if isinstance(target_party, SortieState):
        if obj is not target_party.vehicle:
            return []
        verdict = verdicts[target_party.index]
        return counted_damage(obj, verdict.cutoff_tick, verdict.repairs)
    if obj is not obj.root and obj.root.info.is_air:  # an AI bomber's turret: not damage to the aircraft either
        return []
    return counted_damage(obj)


def breakdowns(facts: MissionFacts, verdicts: list[Verdict]) -> dict[int, Breakdown]:
    """Damage and hits from each player sortie to its counterparts, and back. Self damage is left out. Damage is the
    capped aircraft damage of `_counted_on`; `verdicts` carry the repairs the rules assumed."""
    ends = {s.index: v.end_tick for s, v in zip(facts.sorties, verdicts, strict=True)}
    cutoffs = {s.index: v.cutoff_tick for s, v in zip(facts.sorties, verdicts, strict=True)}
    by_index = {s.index: v for s, v in zip(facts.sorties, verdicts, strict=True)}
    per_sortie = {s.index: _Breakdown() for s in facts.sorties}
    for obj in facts.objects:
        target_party = party_of(obj)
        for counted in _counted_on(obj, target_party, by_index):
            record = counted.record
            if record.attacker is None or counted.amount <= 0:
                continue
            attacker_party = party_of(record.attacker)
            if attacker_party is target_party:
                continue
            if isinstance(attacker_party, SortieState) and record.tick <= ends[attacker_party.index]:
                per_sortie[attacker_party.index].exchange(target_party).dealt += counted.amount
            if isinstance(target_party, SortieState):
                per_sortie[target_party.index].exchange(attacker_party).taken += counted.amount
        for hit in obj.hit_log:
            if hit.attacker is None:
                continue
            attacker_party = party_of(hit.attacker)
            if attacker_party is target_party:
                continue
            if isinstance(attacker_party, SortieState) and hit.tick <= ends[attacker_party.index]:
                book = per_sortie[attacker_party.index]
                book.exchange(target_party).hits_dealt += 1
                book.given[hit.ammo] = book.given.get(hit.ammo, 0) + 1
                if is_gun_ammo(hit.ammo):
                    if obj.root.info.is_air:
                        book.gun_air += 1
                    else:
                        book.gun_ground += 1
            if isinstance(target_party, SortieState) and hit.tick <= cutoffs[target_party.index]:
                book = per_sortie[target_party.index]
                book.exchange(attacker_party).hits_taken += 1
                book.received[hit.ammo] = book.received.get(hit.ammo, 0) + 1
    out: dict[int, Breakdown] = {}
    for index, book in per_sortie.items():
        exchanges = tuple(
            DamageExchange(e.counterpart, e.dealt, e.taken, e.hits_dealt, e.hits_taken)
            for _, e in sorted(book.exchanges.items())
        )
        ammo = tuple(
            AmmoHits(a, book.given.get(a, 0), book.received.get(a, 0))
            for a in sorted(set(book.given) | set(book.received))
        )
        out[index] = (exchanges, ammo, GunHits(book.gun_air, book.gun_ground))
    return out


@dataclass(frozen=True, slots=True)
class FriendlyFire:
    """What one sortie did to its own side. Added to `SortieResult` as `friendly_*`."""

    kills_air: int = 0
    kills_ground: int = 0
    hits: int = 0
    damage: float = 0.0

    @property
    def kills(self) -> int:
        return self.kills_air + self.kills_ground


def _friendly_shooter(
    attacker: TrackedObject | None, target: Party, tick: int, ends: dict[int, int]
) -> SortieState | None:
    """The player sortie behind a damage or hit line if it landed on a friendly object, else None. Friendly = same
    non-zero coalition, and not the sortie's own aircraft, crew or turrets (`party_of` folds those into the sortie)."""
    if attacker is None:
        return None
    shooter = party_of(attacker)
    if not isinstance(shooter, SortieState) or shooter is target or tick > ends[shooter.index]:
        return None
    if shooter.coalition == 0 or target.coalition != shooter.coalition:
        return None
    return shooter


def friendly_fire(facts: MissionFacts, verdicts: list[Verdict], kills: list[KillResult]) -> dict[int, FriendlyFire]:
    """Friendly kills, hits and damage per player sortie (index -> totals), apart from the normal counters.

    Hits and damage count up to the shooter's end tick like `breakdowns` does for hits and damage dealt. A fence is no
    friendly fire, like it is no ground kill."""
    ends = {s.index: v.end_tick for s, v in zip(facts.sorties, verdicts, strict=True)}
    n_air = {i: 0 for i in ends}
    n_ground = {i: 0 for i in ends}
    n_hits = {i: 0 for i in ends}
    damage = {i: 0.0 for i in ends}
    for k in kills:
        if k.is_friendly and k.credit == "kill" and not k.victim_is_fence and k.killer_sortie_index in ends:
            (n_air if k.victim_kind == "air" else n_ground)[k.killer_sortie_index] += 1
    for obj in facts.objects:
        if obj.info.is_fence:
            continue
        target = party_of(obj)
        for record in obj.damage_log:
            shooter = _friendly_shooter(record.attacker, target, record.tick, ends)
            if shooter is not None:
                damage[shooter.index] += record.amount
        for hit in obj.hit_log:
            shooter = _friendly_shooter(hit.attacker, target, hit.tick, ends)
            if shooter is not None:
                n_hits[shooter.index] += 1
    return {i: FriendlyFire(n_air[i], n_ground[i], n_hits[i], damage[i]) for i in ends}


def counterpart_of(party: Party) -> Counterpart:
    if isinstance(party, SortieState):
        return Counterpart(party.aircraft_type, party.index, party.coalition)
    return Counterpart(party.object_type, None, party.coalition)


STILL_GOING = frozenset({"in_flight", "landed", "not_taken_off"})
"""The outcomes of an open sortie that is not over: a landed pilot can take off again."""


def timeline(
    sortie: SortieState,
    verdict: Verdict,
    kills: list[KillResult],
    hits: Sequence[TimelineEntry] = (),
    *,
    final: bool = True,
) -> tuple[TimelineEntry, ...]:
    """Key events with positions (no flight track, TD-08). Ordered by tick, then by insertion.

    Not `final`: a sortie that is still going has no `sortie_end` yet (FR-ING-15). One that is lost keeps it, even if
    the log hasn't closed it yet: it ended."""
    airframe = sortie.airframe
    # The hits come right after the spawn, so on one tick a hit sorts before the kill or loss it led to.
    entries: list[TimelineEntry] = [TimelineEntry(sortie.spawn_tick, "spawn", sortie.spawn_type, sortie.spawn_pos)]
    entries += hits
    end = verdict.end_tick
    active = verdict.active_end_tick
    entries += [TimelineEntry(t, "takeoff", pos=p) for t, p in airframe.takeoffs if sortie.spawn_tick <= t <= active]
    entries += [TimelineEntry(t, "landing", pos=p) for t, p in airframe.landings if sortie.spawn_tick <= t <= active]
    if (
        verdict.repairs
    ):  # a landing with damage on it, followed by a takeoff: the aircraft is assumed repaired (damage.py)
        counted = counted_damage(airframe, verdict.cutoff_tick, verdict.repairs)
        positions = dict(airframe.landings)
        entries += [
            TimelineEntry(t, "repaired", pos=positions.get(t))
            for t in verdict.repairs
            if damaged_at(counted, t, verdict.repairs)
        ]
    for kill in kills:
        if kill.killer_sortie_index == sortie.index and not kill.is_friendly:
            entries.append(
                TimelineEntry(
                    kill.tick,
                    "kill" if kill.credit == "kill" else "assist",
                    kill.victim_type,
                    kill.pos,
                    Counterpart(kill.victim_type, kill.victim_sortie_index, kill.victim_coalition),
                    ram=kill.ram,
                )
            )
        elif kill.killer_sortie_index == sortie.index:
            entries.append(TimelineEntry(kill.tick, "friendly_fire", kill.victim_type, kill.pos))
    loss = verdict.loss
    killer = next((k for k in kills if k.victim_sortie_index == sortie.index and k.credit == "kill"), None)
    rammed = killer is not None and killer.ram
    if killer is not None and killer.killer_type is not None:
        counterpart = Counterpart(killer.killer_type, killer.killer_sortie_index, killer.killer_coalition)
    elif verdict.killer is not None:  # no KillResult names this sortie as victim (a gunner's), so use the verdict's
        counterpart = counterpart_of(verdict.killer)
    else:
        counterpart = None
    if loss is not None:
        kind = "shot_down" if verdict.loss_cause == "attacker" else "destroyed"
        detail = (
            "taxi_accident"
            if verdict.taxi_accident
            else "strafed"
            if verdict.strafed_on_ground
            else "botched_landing"
            if verdict.crash_landing
            else ""
        )
        entries.append(TimelineEntry(loss.tick, kind, detail, loss.pos, counterpart, ram=rammed))
    elif verdict.ditch_tick is not None:  # lost by a ditching: no AType 3, the touchdown away from a friendly airfield
        kind = "shot_down" if verdict.loss_cause == "attacker" else "destroyed"
        pos = next((p for t, p in airframe.landings if t == verdict.ditch_tick), None)
        entries.append(TimelineEntry(verdict.ditch_tick, kind, "ditched", pos, counterpart))
    elif verdict.died_tick is not None:  # the crew member died but the aircraft wasn't lost
        crew = crew_death(sortie)
        kind = "killed" if verdict.loss_cause == "attacker" else "died"
        pos = crew.destroyed_pos if crew is not None else None
        entries.append(TimelineEntry(verdict.died_tick, kind, pos=pos, counterpart=counterpart, ram=rammed))
    if verdict.fate == "bailed_out":
        bot = sortie.bot
        tick = bot.bailout_tick if bot.bailout_tick is not None else bot.removed_tick
        entries.append(
            TimelineEntry(tick if tick is not None else end, "bailout", pos=bot.removed_pos or bot.bailout_pos)
        )
    if verdict.disconnect_tick is not None or verdict.fate == "disconnected":
        # A pilot who had left the aircraft (AType 4 `PLID:0`) leaves the server where he stood, not where it stands
        left = sortie.bot.removed_pos if sortie.end_aircraft_id == 0 else None
        entries.append(
            TimelineEntry(
                verdict.disconnect_tick if verdict.disconnect_tick is not None else end,
                "disconnect",
                pos=left or airframe.pos,
            )
        )
    going = not final and sortie.is_open and not verdict.ended_by_mission_end and verdict.outcome in STILL_GOING
    if not going:
        end_pos = sortie.end_pos or sortie.bot.removed_pos
        detail = "mission_end" if verdict.ended_by_mission_end else verdict.outcome
        entries.append(TimelineEntry(end, "sortie_end", detail, end_pos))
    return tuple(sorted(entries, key=lambda e: e.tick))  # sorted() is stable


__all__ = ["FriendlyFire", "breakdowns", "counterpart_of", "friendly_fire", "timeline"]
