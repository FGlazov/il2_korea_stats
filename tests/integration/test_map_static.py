"""The map's vendored files reach the browser by their concrete (hashed, in production) static URLs (doc 18, TD-29).

MapLibre asks for glyphs through a `{fontstack}/{range}.pbf` template, which cannot name a hashed file; so the template
passes each concrete file's `{% static %}` URL as a data attribute and map.js rewrites the glyph requests to them.
"""

import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.template.loader import render_to_string
from pytest_django.fixtures import Settings

ATTRS = ["data-map-lib-js", "data-map-lib-css", "data-map-glyphs-regular", "data-map-glyphs-bold"]


@pytest.fixture
def collected(settings: Settings, tmp_path: Path) -> Path:
    root = tmp_path / "staticfiles"
    settings.STATIC_ROOT = str(root)
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "il2ks.serving.storage.LenientManifestStorage"},
    }
    call_command("collectstatic", interactive=False, verbosity=0)
    return root


def _render(mode: str) -> str:
    return render_to_string(
        "il2ks/components/map.html",
        {
            "map_pack": SimpleNamespace(base_url="/map-data/korea-2026.12.20/"),
            "map_mode": mode,
            "map_overlay_url": "/missions/1/map.geojson",
            "map_label": "Front",
        },
    )


@pytest.mark.parametrize("mode", ["front", "sortie", "hotspots"])
def test_every_vendored_map_file_has_a_hashed_url_that_exists(collected: Path, settings: Settings, mode: str) -> None:
    html = _render(mode)
    for attr in ATTRS:
        match = re.search(rf'{attr}="([^"]+)"', html)
        assert match, attr
        url = match.group(1)
        assert url.startswith(settings.STATIC_URL)
        assert re.search(r"\.[0-9a-f]{12}\.", url), f"{url} is not a hashed name"
        assert (collected / url.removeprefix(settings.STATIC_URL)).is_file(), url


def test_the_credit_and_legend_texts_are_in_the_placeholder_for_every_mode() -> None:
    for mode, key in [("front", "airfield"), ("sortie", "loss"), ("hotspots", "heat")]:
        html = _render(mode)
        assert 'data-k="credit"' in html
        assert "Combat Box team" in html
        assert f'data-k="{key}"' in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_minified_map_script_is_valid_javascript(collected: Path, tmp_path: Path) -> None:
    """Production minifies map.js (rjsmin); a regex literal or a division it misreads would break the maps silently."""
    minified = (collected / "il2ks" / "map.js").read_text(encoding="utf-8")
    script = tmp_path / "map.min.js"
    script.write_text(minified, encoding="utf-8")
    result = subprocess.run(["node", "--check", str(script)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
