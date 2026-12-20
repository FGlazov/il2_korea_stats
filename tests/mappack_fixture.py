"""A tiny synthetic format-1 map pack zip for tests (doc 18). Never real map data: everything here is made up."""

import io
import json
import zipfile
from pathlib import Path

from PIL import Image

VECTOR_KEYS = ("coastline", "grid_major", "airfield_areas")


def tiny_webp() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (4, 4), (90, 120, 60)).save(out, format="WEBP")
    return out.getvalue()


def feature_collection(seed: int) -> dict[str, object]:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"n": seed},
                "geometry": {"type": "LineString", "coordinates": [[124.0 + seed, 37.0], [125.0, 38.0 + seed]]},
            }
        ],
    }


def make_manifest(name: str = "testland", version: str = "1.0") -> dict[str, object]:
    return {
        "format": 1,
        "name": name,
        "version": version,
        "credit": "combatbox",
        "bounds": [124.0, 37.0, 126.0, 39.0],
        "vectors": {key: f"vectors/{key}.geojson" for key in VECTOR_KEYS},
        "rasters": {
            "hillshade": {"tiles": "tiles/hillshade/{z}/{x}/{y}.webp", "tile_size": 512, "minzoom": 0, "maxzoom": 1}
        },
        "calibration": {
            "center_m": [10000, 10000],
            "shift_m": [0, 0],
            "scale": 1.0,
            "rotation_rad": 0.0,
            "grid": {
                "x_top_m": 20000,
                "x_step_m": 10000,
                "z_step_m": 10000,
                # nodes[column][row]: 2 columns x 2 rows
                "nodes": [[[124.0, 39.0], [124.0, 37.0]], [[126.0, 39.0], [126.0, 37.0]]],
            },
        },
    }


def build_pack_zip(
    out: Path,
    *,
    name: str = "testland",
    version: str = "1.0",
    manifest: dict[str, object] | None = None,
    extra: dict[str, bytes] | None = None,
    skip: tuple[str, ...] = (),
) -> Path:
    """Write the pack zip to `out`. `manifest` replaces the generated one; `extra` adds members (name -> bytes);
    `skip` leaves named members out."""
    data = manifest if manifest is not None else make_manifest(name, version)
    members: dict[str, bytes] = {"manifest.json": json.dumps(data).encode(), "README.txt": b"synthetic test pack\n"}
    for seed, key in enumerate(VECTOR_KEYS):
        members[f"vectors/{key}.geojson"] = json.dumps(feature_collection(seed)).encode()
    members["tiles/hillshade/0/0/0.webp"] = tiny_webp()
    members.update(extra or {})
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for member, payload in members.items():
            if member not in skip:
                zf.writestr(member, payload)
    return out
