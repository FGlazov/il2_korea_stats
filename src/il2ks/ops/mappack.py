"""`il2ks map install | status | remove`: the map pack's files (doc 18, FR-OPS-8, TD-29).

The pack is a zip the maintainer hands to server owners (never part of il2ks). Installing validates the whole zip before
anything is written, unpacks into a temp folder under `<data dir>/map/`, writes a gzip copy next to each `.geojson`,
renames the folder to `<name>-<version>`, points `active.json` at it and deletes the older packs. It runs while the
site is up; the caller bumps the data version so page ETags change.
"""

import gzip
import json
import os
import shutil
import stat
import time
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from il2ks.web.mappack import (
    ACTIVE_FILE,
    MANIFEST_FILE,
    MapPack,
    MapPackError,
    load_active,
    map_dir,
    parse_manifest,
)

MAX_UNPACKED_BYTES = 1 << 30  # 1 GB
MAX_MANIFEST_BYTES = 20 << 20
SERVED_SUFFIXES = frozenset({".geojson", ".json", ".webp", ".png", ".txt"})
GZIP_SUFFIXES = frozenset({".geojson"})
README = "README.txt"
_TMP_PREFIX = ".tmp-"
_OLD_PREFIX = ".old-"


@dataclass(frozen=True, slots=True)
class InstallResult:
    pack: MapPack
    files: int
    unpacked_bytes: int
    leftovers: tuple[Path, ...]  # old folders that could not be deleted (a file was open)


@dataclass(frozen=True, slots=True)
class PackStatus:
    pack: MapPack
    size_bytes: int
    vectors: int
    tiles: int


def _safe_member(name: str) -> PurePosixPath:
    """The zip member name as a relative path inside the pack, or `MapPackError`."""
    if not name or "\\" in name or "\x00" in name or name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        raise MapPackError(f"unsafe path in the zip: {name!r}")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in name.rstrip("/").split("/")):
        raise MapPackError(f"unsafe path in the zip: {name!r}")
    return path


def _declared_paths(manifest: dict[str, object]) -> set[str]:
    """Every file the manifest names (not the tile files, which are matched by `tiles/`)."""
    named: set[str] = set()
    vectors = manifest.get("vectors", {})
    if not isinstance(vectors, dict):
        raise MapPackError("manifest vectors must be an object")
    for key, value in vectors.items():  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(value, str):
            raise MapPackError(f"manifest vector {key!r} must be a file path")
        named.add(_checked_name(value))
    rasters = manifest.get("rasters", {})
    if not isinstance(rasters, dict):
        raise MapPackError("manifest rasters must be an object")
    for key, raster in rasters.items():  # pyright: ignore[reportUnknownVariableType]
        template = raster.get("tiles") if isinstance(raster, dict) else None  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
        if not isinstance(template, str) or not all(f"{{{c}}}" in template for c in "zxy"):
            raise MapPackError(f"manifest raster {key!r} needs a tiles template with {{z}}, {{x}} and {{y}}")
        if not _checked_name(template.replace("{z}", "0").replace("{x}", "0").replace("{y}", "0")).startswith("tiles/"):
            raise MapPackError(f"manifest raster {key!r}: tiles must live under tiles/")
    elevation = manifest.get("elevation")
    if elevation is not None:
        file = elevation.get("file") if isinstance(elevation, dict) else None  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
        if not isinstance(file, str):
            raise MapPackError("manifest elevation needs a file path")
        named.add(_checked_name(file))
    return named


def _checked_name(name: str) -> str:
    path = _safe_member(name)
    if path.suffix.lower() not in SERVED_SUFFIXES:
        raise MapPackError(f"file type not allowed in a pack: {name!r}")
    return str(path)


def validate_zip(zf: zipfile.ZipFile) -> tuple[MapPack, list[zipfile.ZipInfo]]:
    """Check a pack zip completely; returns the manifest's pack (`root` is a placeholder) and the files to unpack."""
    infos = zf.infolist()
    seen: set[str] = set()
    files: list[zipfile.ZipInfo] = []
    total = 0
    for info in infos:
        path = _safe_member(info.filename)
        key = str(path).casefold()  # Windows folders are case-insensitive
        if key in seen:
            raise MapPackError(f"duplicate name in the zip: {info.filename!r}")
        seen.add(key)
        mode = info.external_attr >> 16
        kind = stat.S_IFMT(mode)  # 0 when the zip carries no file type (Python's writestr)
        if kind and kind not in {stat.S_IFREG, stat.S_IFDIR}:
            raise MapPackError(f"symlink or special file in the zip: {info.filename!r}")
        if info.is_dir():
            continue
        total += info.file_size
        if total > MAX_UNPACKED_BYTES:
            raise MapPackError("the pack is bigger than 1 GB unpacked")
        files.append(info)
    names = {str(PurePosixPath(i.filename)) for i in files}
    if MANIFEST_FILE not in names:
        raise MapPackError(f"{MANIFEST_FILE} is missing at the root of the zip")
    info = zf.getinfo(MANIFEST_FILE)
    if info.file_size > MAX_MANIFEST_BYTES:
        raise MapPackError(f"{MANIFEST_FILE} is unreasonably big")
    try:
        manifest = json.loads(zf.read(MANIFEST_FILE).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise MapPackError(f"{MANIFEST_FILE} is not valid JSON: {exc}") from exc
    pack = parse_manifest(manifest, Path())
    declared = _declared_paths(dict(pack.manifest))
    missing = sorted(declared - names)
    if missing:
        raise MapPackError(f"the manifest names files that are not in the zip: {', '.join(missing[:5])}")
    allowed = declared | {MANIFEST_FILE, README}
    for file in files:
        name = str(PurePosixPath(file.filename))
        if name in allowed:
            continue
        if name.startswith("tiles/") and PurePosixPath(name).suffix.lower() in {".webp", ".png"}:
            continue
        raise MapPackError(f"file in the zip that the manifest does not name: {name!r}")
    return pack, files


def _extract(zf: zipfile.ZipFile, files: list[zipfile.ZipInfo], dest: Path) -> int:
    """Unpack (counting the real bytes, not the declared ones) and gzip the .geojson files."""
    total = 0
    for info in files:
        target = dest / PurePosixPath(info.filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, target.open("wb") as out:
            while chunk := src.read(1 << 20):
                total += len(chunk)
                if total > MAX_UNPACKED_BYTES:
                    raise MapPackError("the pack is bigger than 1 GB unpacked")
                out.write(chunk)
        if target.suffix.lower() in GZIP_SUFFIXES:
            gz_path = target.parent / (target.name + ".gz")
            with (
                target.open("rb") as raw,
                gz_path.open("wb") as gz_file,
                gzip.GzipFile(filename="", mode="wb", fileobj=gz_file, compresslevel=9, mtime=0) as gz,
            ):
                shutil.copyfileobj(raw, gz)
    return total


def _rmtree(path: Path, *, attempts: int = 5, pause: float = 0.4, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Delete a folder; on Windows a file may be open for a moment. True when it is gone."""

    def make_writable(func: Callable[[str], object], name: str, _exc: BaseException) -> None:
        os.chmod(name, stat.S_IWRITE)
        func(name)

    for attempt in range(attempts):
        try:
            shutil.rmtree(path, onexc=make_writable)
        except OSError:
            if not path.exists():
                return True
            if attempt + 1 < attempts:
                sleep(pause)
            continue
        return True
    return not path.exists()


def _write_active(base: Path, pack: MapPack) -> None:
    tmp = base / f"{ACTIVE_FILE}.{uuid.uuid4().hex}.tmp"
    tmp.write_text(json.dumps({"name": pack.name, "version": pack.version}), encoding="utf-8")
    os.replace(tmp, base / ACTIVE_FILE)


def install(zip_path: Path, data_dir: Path, *, sleep: Callable[[float], None] = time.sleep) -> InstallResult:
    """Validate and install the pack zip. Raises `MapPackError` (nothing is left half-installed) or `OSError`."""
    try:
        zf = zipfile.ZipFile(zip_path)
    except FileNotFoundError:
        raise MapPackError(f"{zip_path} does not exist") from None
    except zipfile.BadZipFile as exc:
        raise MapPackError(f"{zip_path} is not a zip file: {exc}") from exc
    with zf:
        pack, files = validate_zip(zf)
        base = map_dir(data_dir)
        base.mkdir(parents=True, exist_ok=True)
        tmp = base / f"{_TMP_PREFIX}{uuid.uuid4().hex}"
        try:
            tmp.mkdir()
            unpacked = _extract(zf, files, tmp)
            final = base / pack.slug
            aside: Path | None = None
            if final.exists():  # the same version again: replace it
                aside = base / f"{_OLD_PREFIX}{uuid.uuid4().hex}"
                final.rename(aside)
            tmp.rename(final)
        except BaseException:
            _rmtree(tmp, sleep=sleep)
            raise
    installed = MapPack(
        name=pack.name,
        version=pack.version,
        root=final,
        manifest=pack.manifest,
        calibration=pack.calibration,
        credit=pack.credit,
    )
    _write_active(base, installed)
    leftovers = tuple(_delete_others(base, keep=installed.slug, sleep=sleep))
    return InstallResult(installed, len(files), unpacked, leftovers)


def _delete_others(base: Path, *, keep: str | None, sleep: Callable[[float], None]) -> list[Path]:
    stuck: list[Path] = []
    for entry in sorted(base.iterdir()):
        if entry.is_dir() and entry.name != keep and not _rmtree(entry, sleep=sleep):
            stuck.append(entry)
    return stuck


def status(data_dir: Path) -> PackStatus | None:
    """The installed pack with its size and counts, or None when none is installed. `MapPackError` if it is broken."""
    if not (map_dir(data_dir) / ACTIVE_FILE).exists():
        return None
    pack = load_active(data_dir)
    size = vectors = tiles = 0
    for path in pack.root.rglob("*"):
        if not path.is_file():
            continue
        size += path.stat().st_size
        rel = path.relative_to(pack.root).parts
        if rel[0] == "tiles":
            tiles += 1
        elif path.suffix.lower() == ".geojson":
            vectors += 1
    return PackStatus(pack, size, vectors, tiles)


def remove(data_dir: Path, *, sleep: Callable[[float], None] = time.sleep) -> tuple[bool, list[Path]]:
    """Delete the record and every pack folder. Returns (something was installed, folders that could not go)."""
    base = map_dir(data_dir)
    if not base.is_dir():
        return False, []
    had = (base / ACTIVE_FILE).exists() or any(p.is_dir() for p in base.iterdir())
    (base / ACTIVE_FILE).unlink(missing_ok=True)
    stuck = _delete_others(base, keep=None, sleep=sleep)
    if not stuck:
        _rmtree(base, sleep=sleep)
    return had, stuck
