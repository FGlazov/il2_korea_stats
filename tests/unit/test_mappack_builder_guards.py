"""`il2ks dev map-pack` guards (review 2026-12-20): a grid it can't read right, and map data inside the repo."""

from pathlib import Path

import pytest

from il2ks.devtools.mappack_build import MapPackBuildError, grid_nodes, refuse_inside_repo

COLS, ROWS = 45, 89  # 10 km lines across 440 km, points every 5 km


def grid(*, flip: bool = False, rows: int = ROWS, cols: int = COLS, west_east: bool = True) -> dict[str, object]:
    features: list[dict[str, object]] = []
    for c in range(1, cols + 1):
        lon = 124.0 + (c - 1) * 0.11 * (1 if west_east else -1)
        line = [[lon, 40.8 - i * 0.045] for i in range(rows)]
        if flip:
            line.reverse()
        features.append({"properties": {"type": "grid_ns", "col": c}, "geometry": {"coordinates": line}})
    return {"features": features}


def test_a_well_formed_grid_gives_its_node_table() -> None:
    nodes = grid_nodes(grid())
    assert (len(nodes), len(nodes[0])) == (COLS, ROWS)
    assert nodes[0][0] == [124.0, 40.8]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (grid(flip=True), "north to south"),
        (grid(rows=45), "lines of"),
        (grid(cols=44), "lines of"),
        (grid(west_east=False), "west to east"),
    ],
)
def test_a_grid_the_calibration_would_misread_is_refused(data: dict[str, object], message: str) -> None:
    with pytest.raises(MapPackBuildError, match=message):
        grid_nodes(data)


def test_map_data_inside_the_repo_is_refused_except_under_the_data_dir(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    with pytest.raises(MapPackBuildError, match="inside the repo"):
        refuse_inside_repo(repo / "korea-map.zip", repo)
    refuse_inside_repo(repo / ".il2ks-data" / "korea-map.zip", repo)
    refuse_inside_repo(tmp_path / "elsewhere" / "korea-map.zip", repo)
    refuse_inside_repo(repo / "korea-map.zip", None)  # an installed il2ks has no checkout to protect
