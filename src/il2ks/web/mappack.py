"""The installed map pack (doc 18, FR-OPS-8, TD-29): where it is, its manifest, its calibration and its URLs.

`active_pack()` returns the pack pages should use, or None when no pack is installed (then no page shows a map). The
installer is `il2ks.ops.mappack`; the files are served by `il2ks.web.views.mapdata`.

On disk: `<data dir>/map/active.json` (`{"name", "version"}`) names the active pack, whose files live in
`<data dir>/map/<name>-<version>/` with `manifest.json` at its root.
"""

import json
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from il2ks.core.mapgeo import Calibration, CalibrationError

CREDIT_COMBATBOX = "combatbox"
FORMAT = 1
MAP_DIR = "map"
ACTIVE_FILE = "active.json"
MANIFEST_FILE = "manifest.json"
SAFE_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
CREDITS = frozenset({CREDIT_COMBATBOX})

log = logging.getLogger("il2ks.mappack")


class MapPackError(Exception):
    """A pack (zip or installed folder) that il2ks cannot use; the message says why."""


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


def parse_manifest(manifest: object, root: Path) -> MapPack:
    """Check the manifest's own fields (format, name, version, credit, calibration); `MapPackError` otherwise."""
    if not isinstance(manifest, dict):
        raise MapPackError("manifest.json is not a JSON object")
    data: dict[str, object] = {str(k): v for k, v in manifest.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    fmt = data.get("format")
    if isinstance(fmt, bool) or fmt != FORMAT:
        raise MapPackError(f"unsupported pack format {fmt!r} (this il2ks reads format {FORMAT}); update il2ks")
    name, version, credit = data.get("name"), data.get("version"), data.get("credit")
    if not isinstance(name, str) or SAFE_PART.fullmatch(name) is None:
        raise MapPackError(f"manifest name {name!r} is not a safe folder name (letters, digits, . _ -)")
    if not isinstance(version, str) or SAFE_PART.fullmatch(version) is None:
        raise MapPackError(f"manifest version {version!r} is not a safe folder name (letters, digits, . _ -)")
    if not isinstance(credit, str) or credit not in CREDITS:
        raise MapPackError(f"manifest credit {credit!r} is not one il2ks knows")
    calibration = data.get("calibration")
    if not isinstance(calibration, dict):
        raise MapPackError("manifest has no calibration object")
    try:
        cal = Calibration.from_json({str(k): v for k, v in calibration.items()})  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    except CalibrationError as exc:
        raise MapPackError(f"manifest calibration is unusable: {exc}") from exc
    return MapPack(name=name, version=version, root=root, manifest=data, calibration=cal, credit=credit)


def map_dir(data_dir: Path) -> Path:
    return data_dir / MAP_DIR


def load_active(data_dir: Path) -> MapPack:
    """Read `active.json`, then the pack it names. `MapPackError` if anything is missing or broken."""
    base = map_dir(data_dir)
    try:
        record = json.loads((base / ACTIVE_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise MapPackError("no map pack installed") from None
    except (OSError, ValueError) as exc:
        raise MapPackError(f"{ACTIVE_FILE} cannot be read: {exc}") from exc
    if not isinstance(record, dict):
        raise MapPackError(f"{ACTIVE_FILE} is not a JSON object")
    fields: dict[str, object] = {str(k): v for k, v in record.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    name, version = fields.get("name"), fields.get("version")
    if not (
        isinstance(name, str)
        and isinstance(version, str)
        and SAFE_PART.fullmatch(name)
        and SAFE_PART.fullmatch(version)
    ):
        raise MapPackError(f"{ACTIVE_FILE} names no valid pack")
    root = base / f"{name}-{version}"
    try:
        manifest = json.loads((root / MANIFEST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MapPackError(f"{root / MANIFEST_FILE} cannot be read: {exc}") from exc
    pack = parse_manifest(manifest, root)
    if (pack.name, pack.version) != (name, version):
        raise MapPackError(f"{root.name} holds a manifest for {pack.slug}")
    return pack


@dataclass(frozen=True, slots=True)
class _Cached:
    active_path: str
    active_stamp: tuple[int, int]
    manifest_stamp: tuple[int, int]  # (-1, -1) when there is no usable pack
    pack: MapPack | None


_cache: _Cached | None = None


def _stamp(path: Path) -> tuple[int, int]:
    try:
        st = path.stat()
    except OSError:
        return (-1, -1)
    return (st.st_mtime_ns, st.st_size)


def active_pack() -> MapPack | None:
    """The installed pack, or None. Cheap to call on every request: the parsed manifest is cached, keyed on the
    mtime and size of `active.json` and of the manifest (two `stat` calls). A broken pack logs one warning, then stays
    None until the files change."""
    global _cache
    from django.conf import settings

    data_dir = Path(settings.DATA_DIR)
    active = map_dir(data_dir) / ACTIVE_FILE
    stamp = _stamp(active)
    if stamp == (-1, -1):
        return None  # nothing installed: the normal case, no warning
    cached = _cache
    if (
        cached is not None
        and cached.active_path == str(active)
        and cached.active_stamp == stamp
        and (cached.pack is None or _stamp(cached.pack.root / MANIFEST_FILE) == cached.manifest_stamp)
    ):
        return cached.pack
    try:
        pack: MapPack | None = load_active(data_dir)
    except MapPackError as exc:
        log.warning("the installed map pack is unusable, maps are off: %s", exc)
        pack = None
    manifest_stamp = _stamp(pack.root / MANIFEST_FILE) if pack is not None else (-1, -1)
    _cache = _Cached(str(active), stamp, manifest_stamp, pack)
    return pack
