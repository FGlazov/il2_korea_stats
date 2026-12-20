"""`il2ks dev map-pack`: build a map pack zip (doc 18, format 1) from the Combat Box Korea map files.

Maintainer tool. The map data is Combat Box's and is never part of the project: the source folder and the zip stay
outside the repo, and the zip is handed to server owners, who install it with `il2ks map install`.

The source folder has the layout of the Combat Box site: `map/korea_*.geojson`, `map/hillshade/{z}/{x}/{y}.webp`,
`map/forest/{z}/{x}/{y}.webp`, `map/korea_elevation.png`.
"""

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path

from il2ks.core.mapgeo import Calibration

FORMAT = 1

VECTORS = {  # manifest key -> source file
    "coastline": "korea_coastline.geojson",
    "rivers_lite": "korea_rivers_lite.geojson",
    "rivers": "korea_rivers.geojson",
    "roads": "korea_roads.geojson",
    "railroads": "korea_railroads.geojson",
    "urban": "korea_urban.geojson",
    "city_labels": "korea_cities_labels.geojson",
    "airfield_labels": "korea_airfields_labels.geojson",
    "airfield_surfaces": "korea_airfield_surfaces.geojson",
    "airfield_areas": "korea_airfields_polygons.geojson",
    "grid_major": "korea_grid_major.geojson",
    "grid_minor": "korea_grid_minor.geojson",
    "grid_labels": "korea_grid_labels.geojson",
    "grid_minor_labels": "korea_grid_minor_labels.geojson",
    "spot_heights": "korea_spot_heights.geojson",
    "contours": "korea_contours.geojson",
}
RASTERS = {"hillshade": (5, 11), "forest": (5, 9)}  # name -> (minzoom, maxzoom)
TILE_SIZE = 512
GRID = {
    "x_top_m": 440000,
    "x_step_m": 5000,
    "z_step_m": 10000,
}  # the Korea grid: 44 x 44 squares of 10 km, points every 5 km

README = """IL-2 Korea map pack {version} for il2ks

This map is based on work done by the Combat Box team (korea.combatbox.net), used with their permission.
Do not redistribute it: server owners get it from the il2ks maintainer.

Install (from the folder with your il2ks.toml, or inside the Docker container):
    il2ks map install {zip_name}
Check:   il2ks map status
Remove:  il2ks map remove
"""


class MapPackBuildError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class BuildSummary:
    vectors: int
    tiles: dict[str, int]
    bytes_written: int


def grid_nodes(grid_major: dict[str, object]) -> list[list[list[float]]]:
    """The calibration's node table from the grid's north-south lines: one list per column (`col` 1..n, west to east),
    each the line's points north to south."""
    features = grid_major.get("features")
    if not isinstance(features, list):
        raise MapPackBuildError("grid_major has no features")
    columns: dict[int, list[list[float]]] = {}
    for feature in features:  # pyright: ignore[reportUnknownVariableType]
        props = feature.get("properties") or {}  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if props.get("type") == "grid_ns":  # pyright: ignore[reportUnknownMemberType]
            coords = feature["geometry"]["coordinates"]  # pyright: ignore[reportUnknownVariableType]
            columns[int(props["col"])] = [[float(p[0]), float(p[1])] for p in coords]  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    if not columns or sorted(columns) != list(range(1, len(columns) + 1)):
        raise MapPackBuildError("grid_major's north-south lines are not numbered 1..n")
    nodes = [columns[c] for c in sorted(columns)]
    if len({len(column) for column in nodes}) != 1:
        raise MapPackBuildError("grid_major's north-south lines have different point counts")
    rows = len(nodes[0])
    if (rows - 1) * GRID["x_step_m"] != GRID["x_top_m"] or (len(nodes) - 1) * GRID["z_step_m"] != GRID["x_top_m"]:
        raise MapPackBuildError(
            f"grid_major has {len(nodes)} lines of {rows} points; the Korea grid needs "
            f"{GRID['x_top_m'] // GRID['z_step_m'] + 1} lines of {GRID['x_top_m'] // GRID['x_step_m'] + 1}"
        )
    if any(column[0][1] <= column[-1][1] for column in nodes):
        raise MapPackBuildError("grid_major's north-south lines must run north to south")
    if any(nodes[c][0][0] >= nodes[c + 1][0][0] for c in range(len(nodes) - 1)):
        raise MapPackBuildError("grid_major's columns must run west to east")
    return nodes


def bounds_of(nodes: list[list[list[float]]]) -> list[float]:
    lons = [p[0] for column in nodes for p in column]
    lats = [p[1] for column in nodes for p in column]
    return [round(min(lons), 6), round(min(lats), 6), round(max(lons), 6), round(max(lats), 6)]


def _work_tree() -> Path | None:
    """The source checkout this module runs from (the folder with pyproject.toml and .git), or None when installed."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file() and (parent / ".git").exists():
            return parent
    return None


def refuse_inside_repo(path: Path, work_tree: Path | None) -> None:
    """The map data must never be committed (doc 18): no source or pack inside the checkout, except under the
    gitignored `.il2ks-data/`."""
    if work_tree is None:
        return
    resolved = path.resolve()
    if resolved.is_relative_to(work_tree) and not resolved.is_relative_to(work_tree / ".il2ks-data"):
        raise MapPackBuildError(f"{path} is inside the repo: keep map data outside it (or under .il2ks-data/)")


def build(source: Path, calibration_file: Path, version: str, out: Path, name: str = "korea") -> BuildSummary:
    for path in (source, out):
        refuse_inside_repo(path, _work_tree())
    maps = source / "map"
    missing = [f for f in VECTORS.values() if not (maps / f).is_file()]
    if missing:
        raise MapPackBuildError(f"missing in {maps}: {', '.join(missing)}")
    fit = json.loads(calibration_file.read_text(encoding="utf-8"))
    grid_major = json.loads((maps / VECTORS["grid_major"]).read_text(encoding="utf-8"))
    nodes = grid_nodes(grid_major)
    calibration: dict[str, object] = {
        "center_m": fit["center_m"],
        "shift_m": fit["shift_m"],
        "scale": fit["scale"],
        "rotation_rad": fit["rotation_rad"],
        "grid": {**GRID, "nodes": nodes},
    }
    Calibration.from_json(calibration)  # refuse to build a pack il2ks can't read
    bounds = bounds_of(nodes)
    manifest: dict[str, object] = {
        "format": FORMAT,
        "name": name,
        "version": version,
        "credit": "combatbox",
        "bounds": bounds,
        "vectors": {key: f"vectors/{key}.geojson" for key in VECTORS},
        "rasters": {
            raster: {
                "tiles": f"tiles/{raster}/{{z}}/{{x}}/{{y}}.webp",
                "tile_size": TILE_SIZE,
                "minzoom": lo,
                "maxzoom": hi,
            }
            for raster, (lo, hi) in RASTERS.items()
        },
        "calibration": calibration,
    }
    elevation = maps / "korea_elevation.png"
    if elevation.is_file():
        manifest["elevation"] = {
            "file": "extras/elevation.png",
            "bounds": bounds,
            "encoding": "grey value x 10 = metres, 255 = sea",
        }
    tiles: dict[str, int] = {}
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
        zf.writestr("README.txt", README.format(version=version, zip_name=out.name))
        for key, file in VECTORS.items():
            data = json.loads((maps / file).read_text(encoding="utf-8"))
            zf.writestr(f"vectors/{key}.geojson", json.dumps(data, separators=(",", ":")))
        if elevation.is_file():
            zf.write(elevation, "extras/elevation.png", compress_type=zipfile.ZIP_STORED)
        for raster, (lo, hi) in RASTERS.items():
            count = 0
            for tile in sorted((maps / raster).glob("*/*/*.webp")):
                z, x, y = tile.parts[-3], tile.parts[-2], tile.stem
                if not (z.isdigit() and x.isdigit() and y.isdigit() and lo <= int(z) <= hi):
                    continue
                if tile.read_bytes()[:4] != b"RIFF":  # a saved error page, not a tile
                    continue
                zf.write(tile, f"tiles/{raster}/{z}/{x}/{y}.webp", compress_type=zipfile.ZIP_STORED)
                count += 1
            tiles[raster] = count
    return BuildSummary(vectors=len(VECTORS), tiles=tiles, bytes_written=out.stat().st_size)
