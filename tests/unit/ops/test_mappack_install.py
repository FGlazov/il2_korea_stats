"""Map pack validation and the builder/installer round trip (FR-OPS-8, TD-29, doc 18). Synthetic data only."""

import json
import stat
import zipfile
from pathlib import Path

import pytest

from il2ks.devtools import mappack_build
from il2ks.ops import mappack
from il2ks.web.mappack import MapPackError
from tests.mappack_fixture import build_pack_zip, make_manifest, tiny_webp


def bad(tmp_path: Path, match: str, **kwargs: object) -> None:
    zip_path = build_pack_zip(tmp_path / "pack.zip", **kwargs)  # pyright: ignore[reportArgumentType]
    with pytest.raises(MapPackError, match=match):
        mappack.install(zip_path, tmp_path / "data")
    assert not list((tmp_path / "data" / "map").glob("*"))  # nothing half-installed


def test_good_pack_installs_and_gzips_vectors(tmp_path: Path) -> None:
    result = mappack.install(build_pack_zip(tmp_path / "p.zip"), tmp_path / "data")

    root = tmp_path / "data" / "map" / "testland-1.0"
    assert result.pack.root == root
    assert (root / "vectors" / "coastline.geojson.gz").is_file()
    assert (root / "tiles" / "hillshade" / "0" / "0" / "0.webp").read_bytes() == tiny_webp()
    assert json.loads((tmp_path / "data" / "map" / "active.json").read_text()) == {"name": "testland", "version": "1.0"}


def test_not_a_zip(tmp_path: Path) -> None:
    path = tmp_path / "x.zip"
    path.write_text("nope")
    with pytest.raises(MapPackError, match="not a zip"):
        mappack.install(path, tmp_path / "data")


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(MapPackError, match="does not exist"):
        mappack.install(tmp_path / "none.zip", tmp_path / "data")


def test_manifest_missing(tmp_path: Path) -> None:
    bad(tmp_path, "manifest.json is missing", skip=("manifest.json",))


def test_manifest_not_json(tmp_path: Path) -> None:
    bad(tmp_path, "not valid JSON", extra={"manifest.json": b"{oops"})


def test_unknown_format(tmp_path: Path) -> None:
    bad(tmp_path, "unsupported pack format 2", manifest={**make_manifest(), "format": 2})


@pytest.mark.parametrize("field", ["name", "version"])
@pytest.mark.parametrize("value", ["../evil", "a/b", "a\\b", "", ".hidden", "x" * 80, "C:"])
def test_unsafe_name_or_version(tmp_path: Path, field: str, value: str) -> None:
    bad(tmp_path, "safe folder name", manifest={**make_manifest(), field: value})


def test_unknown_credit(tmp_path: Path) -> None:
    bad(tmp_path, "credit", manifest={**make_manifest(), "credit": "someone"})


def test_calibration_rejected(tmp_path: Path) -> None:
    bad(tmp_path, "calibration is unusable", manifest={**make_manifest(), "calibration": {"scale": 1}})


def test_manifest_names_a_missing_file(tmp_path: Path) -> None:
    bad(tmp_path, "not in the zip", skip=("vectors/coastline.geojson",))


@pytest.mark.parametrize(
    "name",
    ["../evil.txt", "vectors/../../evil.txt", "/abs.txt", "C:/abs.txt", "tiles/../../x.webp", "./x.txt"],
)
def test_unsafe_zip_paths(tmp_path: Path, name: str) -> None:
    bad(tmp_path, "unsafe path", extra={name: b"x"})


def test_unlisted_file(tmp_path: Path) -> None:
    bad(tmp_path, "does not name", extra={"extras/backdoor.json": b"{}"})


def test_unlisted_file_type_under_tiles(tmp_path: Path) -> None:
    bad(tmp_path, "does not name", extra={"tiles/hillshade/0/0/1.exe": b"MZ"})


def test_raster_template_outside_tiles(tmp_path: Path) -> None:
    manifest = make_manifest()
    manifest["rasters"] = {"x": {"tiles": "other/{z}/{x}/{y}.webp"}}
    bad(tmp_path, "under tiles/", manifest=manifest)


def test_disallowed_vector_file_type(tmp_path: Path) -> None:
    manifest = make_manifest()
    manifest["vectors"] = {"coastline": "vectors/run.exe"}
    bad(tmp_path, "file type not allowed", manifest=manifest, extra={"vectors/run.exe": b"MZ"})


def test_symlink_rejected(tmp_path: Path) -> None:
    path = build_pack_zip(tmp_path / "p.zip")
    with zipfile.ZipFile(path, "a") as zf:
        info = zipfile.ZipInfo("tiles/link.webp")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(MapPackError, match="symlink"):
        mappack.install(path, tmp_path / "data")


def test_duplicate_names_rejected(tmp_path: Path) -> None:
    path = build_pack_zip(tmp_path / "p.zip")
    with zipfile.ZipFile(path, "a") as zf, pytest.warns(UserWarning, match="Duplicate"):
        zf.writestr("README.txt", "again")
    with pytest.raises(MapPackError, match="duplicate"):
        mappack.install(path, tmp_path / "data")


def test_case_only_duplicate_rejected(tmp_path: Path) -> None:
    bad(tmp_path, "duplicate", extra={"readme.txt": b"x"})


def test_too_big_unpacked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mappack, "MAX_UNPACKED_BYTES", 1000)
    bad(tmp_path, "bigger than 1 GB", extra={"tiles/hillshade/0/0/9.webp": b"x" * 2000})


def test_reinstall_same_version_replaces(tmp_path: Path) -> None:
    data = tmp_path / "data"
    mappack.install(build_pack_zip(tmp_path / "a.zip"), data)
    mappack.install(build_pack_zip(tmp_path / "b.zip", extra={"tiles/hillshade/0/0/2.webp": tiny_webp()}), data)

    assert sorted(p.name for p in (data / "map").iterdir()) == ["active.json", "testland-1.0"]
    assert (data / "map" / "testland-1.0" / "tiles" / "hillshade" / "0" / "0" / "2.webp").is_file()


def test_new_version_removes_the_old_folder(tmp_path: Path) -> None:
    data = tmp_path / "data"
    mappack.install(build_pack_zip(tmp_path / "a.zip", version="1.0"), data)
    mappack.install(build_pack_zip(tmp_path / "b.zip", version="2.0"), data)

    assert sorted(p.name for p in (data / "map").iterdir()) == ["active.json", "testland-2.0"]


def test_folder_that_cannot_be_deleted_is_reported_not_fatal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "data"
    mappack.install(build_pack_zip(tmp_path / "a.zip", version="1.0"), data)
    real = mappack._rmtree  # pyright: ignore[reportPrivateUsage]
    stuck_name = "testland-1.0"

    def fake(path: Path, **kw: object) -> bool:
        return False if path.name == stuck_name else real(path, **kw)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(mappack, "_rmtree", fake)
    result = mappack.install(build_pack_zip(tmp_path / "b.zip", version="2.0"), data)

    assert [p.name for p in result.leftovers] == [stuck_name]
    assert json.loads((data / "map" / "active.json").read_text())["version"] == "2.0"


def test_rmtree_retries_then_gives_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "f"
    folder.mkdir()
    calls: list[float] = []

    def locked(*_a: object, **_k: object) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(mappack.shutil, "rmtree", locked)
    assert mappack._rmtree(folder, attempts=3, sleep=calls.append) is False  # pyright: ignore[reportPrivateUsage]
    assert len(calls) == 2


def test_status_and_remove(tmp_path: Path) -> None:
    data = tmp_path / "data"
    assert mappack.status(data) is None
    assert mappack.remove(data) == (False, [])
    mappack.install(build_pack_zip(tmp_path / "a.zip"), data)

    info = mappack.status(data)
    assert info is not None
    assert (info.pack.slug, info.vectors, info.tiles) == ("testland-1.0", 3, 1)

    assert mappack.remove(data) == (True, [])
    assert not (data / "map").exists()
    assert mappack.status(data) is None


def write_source(src: Path) -> Path:
    """A synthetic Combat Box-shaped source folder and a calibration fit."""
    maps = src / "map"
    for rel in mappack_build.VECTORS.values():
        (maps / rel).parent.mkdir(parents=True, exist_ok=True)
        (maps / rel).write_text(json.dumps({"type": "FeatureCollection", "features": []}))
    # the Korea grid shape the builder insists on: 45 lines west to east, 89 points north to south
    columns = [[[124.0 + 0.1 * c, 40.8 - 0.045 * i] for i in range(89)] for c in range(45)]
    features = [
        {
            "type": "Feature",
            "properties": {"type": "grid_ns", "col": c + 1},
            "geometry": {"type": "LineString", "coordinates": col},
        }
        for c, col in enumerate(columns)
    ]
    (maps / mappack_build.VECTORS["grid_major"]).write_text(
        json.dumps({"type": "FeatureCollection", "features": features})
    )
    (maps / "hillshade" / "5" / "1").mkdir(parents=True)
    (maps / "hillshade" / "5" / "1" / "2.webp").write_bytes(tiny_webp())
    (maps / "korea_elevation.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    fit = src / "fit.json"
    fit.write_text(json.dumps({"center_m": [1, 1], "shift_m": [0, 0], "scale": 1.0, "rotation_rad": 0.0}))
    return fit


def test_builder_output_installs(tmp_path: Path) -> None:
    fit = write_source(tmp_path / "src")
    out = tmp_path / "out" / "pack.zip"

    summary = mappack_build.build(tmp_path / "src", fit, "2026.12.20", out)
    result = mappack.install(out, tmp_path / "data")

    assert summary.tiles == {"hillshade": 1, "forest": 0}
    assert result.pack.slug == "korea-2026.12.20"
    assert (result.pack.root / "extras" / "elevation.png").is_file()
    assert (result.pack.root / "tiles" / "hillshade" / "5" / "1" / "2.webp").is_file()
