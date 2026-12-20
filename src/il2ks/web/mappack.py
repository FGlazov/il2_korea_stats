"""The installed map pack (doc 18, FR-OPS-8, TD-29): where it is, its manifest, its calibration and its URLs.

Contract for the map pages (2026-12-20): `active_pack()` returns the pack pages should use, or None when no pack is
installed (then no page shows a map). The install command, the file view and the cache of the parsed manifest are filled
in by the map pack work; until then `active_pack()` always returns None.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from il2ks.core.mapgeo import Calibration

CREDIT_COMBATBOX = "combatbox"


@dataclass(frozen=True, slots=True)
class MapPack:
    name: str  # e.g. "korea"
    version: str  # e.g. "2026.12.20"
    root: Path  # the unpacked pack folder: <data dir>/map/<name>-<version>/
    manifest: Mapping[str, object]  # manifest.json as parsed
    calibration: Calibration
    credit: str  # the manifest's `credit` ("combatbox")

    @property
    def slug(self) -> str:
        """`<name>-<version>`: the folder name and the URL segment, so a new pack gets new URLs (immutable caching)."""
        return f"{self.name}-{self.version}"

    @property
    def base_url(self) -> str:
        """URL prefix of the pack's files, ending with a slash: `/map-data/<slug>/`."""
        return f"/map-data/{self.slug}/"


def active_pack() -> MapPack | None:
    """The installed pack, or None. Cheap to call on every request (the parsed manifest is cached)."""
    return None
