"""The capture chance (maintainer 2026-12-07): a pilot down on enemy ground is captured with a chance that grows with
how far past the enemy's line they came down, `[replay] capture_chance_per_km` (20% per km: 5 m in is 0.1%, 1 km 20%,
from 5 km on certain). The log has no dice, so the roll is a hash of when the mission was played (the log file's stamp)
and the sortie: every reprocess, and the live reading, gives the same result, and over many sorties the rolls spread
evenly over [0, 1)."""

import hashlib

from il2ks.core.replay.model import MissionFacts, SortieState

_ROLL_BITS = 64


def capture_chance(depth_m: float, per_km: float) -> float:
    """The chance of a capture `depth_m` metres inside enemy territory, 0..1. `per_km` 0 switches the chance off:
    always a capture (the rule before 0.8.5)."""
    if per_km <= 0:
        return 1.0
    return min(1.0, max(0.0, depth_m) / 1000.0 * per_km)


def capture_roll(seed: str) -> float:
    """A number in [0, 1) that depends only on `seed` (not on Python's salted `hash`)."""
    digest = hashlib.blake2b(seed.encode("utf-8"), digest_size=_ROLL_BITS // 8).digest()
    return int.from_bytes(digest, "big") / 2**_ROLL_BITS


def capture_seed(facts: MissionFacts, sortie: SortieState) -> str:
    """When the mission was played (the mission UID: the log file's real-time stamp, not the in-game date; maintainer
    2026-12-07) and the sortie (account, spawn tick, pilot bot), so each sortie of each mission rolls once and the same
    way on every replay."""
    return "|".join((facts.mission_uid, str(sortie.account_uuid), str(sortie.spawn_tick), str(sortie.bot_id)))
