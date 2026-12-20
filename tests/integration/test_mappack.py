"""Map pack install -> active_pack() -> the file view, plus `il2ks map status|remove` (FR-OPS-8, TD-29, doc 18)."""

import gzip
import json
import logging
import os
from collections.abc import Iterable
from pathlib import Path
from typing import cast

import pytest
from django.db import connection
from django.http import FileResponse
from django.http.response import HttpResponseBase
from django.test import Client
from django.test.utils import CaptureQueriesContext
from pytest_django.fixtures import Settings

from il2ks.cli import main
from il2ks.db.site import current_data_version
from il2ks.ops import mappack
from il2ks.web import mappack as web_mappack
from il2ks.web.mappack import active_pack
from tests.mappack_fixture import build_pack_zip, feature_collection, tiny_webp

pytestmark = pytest.mark.django_db


@pytest.fixture
def data_dir(tmp_path: Path, settings: Settings) -> Path:
    settings.DATA_DIR = tmp_path / "data"
    settings.DEBUG = False
    web_mappack._cache = None  # pyright: ignore[reportPrivateUsage]
    return tmp_path / "data"


@pytest.fixture
def installed(tmp_path: Path, data_dir: Path) -> Path:
    mappack.install(build_pack_zip(tmp_path / "pack.zip"), data_dir)
    return data_dir


def body(response: HttpResponseBase) -> bytes:
    assert isinstance(response, FileResponse)
    return b"".join(cast("Iterable[bytes]", response.streaming_content))


def test_active_pack_none_when_nothing_installed(data_dir: Path) -> None:
    assert active_pack() is None


def test_active_pack_reads_the_installed_pack(installed: Path) -> None:
    pack = active_pack()

    assert pack is not None
    assert (pack.slug, pack.base_url, pack.credit) == ("testland-1.0", "/map-data/testland-1.0/", "combatbox")
    assert pack.calibration.to_lonlat(15000, 5000) == (125.0, 38.0)
    assert active_pack() is pack  # cached


def test_active_pack_follows_a_reinstall(tmp_path: Path, installed: Path) -> None:
    mappack.install(build_pack_zip(tmp_path / "b.zip", version="2.0"), installed)
    pack = active_pack()
    assert pack is not None
    assert pack.version == "2.0"


def test_broken_active_json_gives_none_and_one_warning(installed: Path, caplog: pytest.LogCaptureFixture) -> None:
    (installed / "map" / "active.json").write_text("{not json")
    with caplog.at_level(logging.WARNING, logger="il2ks.mappack"):
        assert active_pack() is None
        assert active_pack() is None
    assert len([r for r in caplog.records if r.name == "il2ks.mappack"]) == 1


def test_broken_manifest_gives_none(installed: Path) -> None:
    assert active_pack() is not None
    (installed / "map" / "testland-1.0" / "manifest.json").write_text("{}")
    assert active_pack() is None


def test_missing_pack_folder_gives_none(installed: Path) -> None:
    assert active_pack() is not None
    (installed / "map" / "active.json").write_text(json.dumps({"name": "gone", "version": "9"}))
    assert active_pack() is None


def test_serves_a_vector_gzipped_without_queries(client: Client, installed: Path) -> None:
    with CaptureQueriesContext(connection) as queries:
        response = client.get("/map-data/testland-1.0/vectors/coastline.geojson", HTTP_ACCEPT_ENCODING="gzip, br")

    assert not queries.captured_queries
    assert response.status_code == 200
    assert response["Content-Type"] == "application/geo+json"
    assert response["Content-Encoding"] == "gzip"
    assert "Accept-Encoding" in response["Vary"]
    assert response["Cache-Control"] == "public, max-age=31536000, immutable"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert not response.has_header("ETag")  # the page ETag middleware left it alone
    assert json.loads(gzip.decompress(body(response))) == feature_collection(0)


def test_serves_plain_vector_without_gzip_accept(client: Client, installed: Path) -> None:
    response = client.get("/map-data/testland-1.0/vectors/coastline.geojson")

    assert response.status_code == 200
    assert not response.has_header("Content-Encoding")
    assert json.loads(body(response)) == feature_collection(0)


def test_gzip_with_q0_is_not_taken(client: Client, installed: Path) -> None:
    response = client.get("/map-data/testland-1.0/vectors/coastline.geojson", HTTP_ACCEPT_ENCODING="gzip;q=0")
    assert not response.has_header("Content-Encoding")


def test_serves_a_tile(client: Client, installed: Path) -> None:
    response = client.get("/map-data/testland-1.0/tiles/hillshade/0/0/0.webp", HTTP_ACCEPT_ENCODING="gzip")

    assert response.status_code == 200
    assert response["Content-Type"] == "image/webp"
    assert not response.has_header("Content-Encoding")
    assert body(response) == tiny_webp()


def test_serves_manifest_and_readme(client: Client, installed: Path) -> None:
    assert client.get("/map-data/testland-1.0/manifest.json")["Content-Type"] == "application/json"
    assert client.get("/map-data/testland-1.0/README.txt")["Content-Type"].startswith("text/plain")


def test_head_has_headers_and_no_body(client: Client, installed: Path) -> None:
    response = client.head("/map-data/testland-1.0/tiles/hillshade/0/0/0.webp")

    assert response.status_code == 200
    assert response["Content-Length"] == str(len(tiny_webp()))
    assert response["Cache-Control"] == "public, max-age=31536000, immutable"
    assert response.content == b""


@pytest.mark.parametrize(
    "url",
    [
        "/map-data/other-1.0/manifest.json",  # another slug
        "/map-data/testland-0.9/manifest.json",
        "/map-data/testland-1.0/../active.json",
        "/map-data/testland-1.0/vectors/../../active.json",
        "/map-data/testland-1.0/%2e%2e/active.json",
        "/map-data/testland-1.0/vectors/",  # a folder
        "/map-data/testland-1.0/vectors",
        "/map-data/testland-1.0/vectors/nothing.geojson",
        "/map-data/testland-1.0/vectors/coastline.geojson.gz",  # the gzip copy is not a public name
        "/map-data/testland-1.0/tiles/hillshade/0/0/0.exe",
        "/map-data/testland-1.0/vectors%5C..%5Cmanifest.json",
    ],
)
def test_404_cases(client: Client, installed: Path, url: str) -> None:
    assert client.get(url).status_code == 404


def test_post_is_not_allowed(client: Client, installed: Path) -> None:
    assert client.post("/map-data/testland-1.0/manifest.json").status_code == 405


def test_404_when_no_pack(client: Client, data_dir: Path) -> None:
    assert client.get("/map-data/testland-1.0/manifest.json").status_code == 404


def test_symlink_out_of_the_pack_is_404(client: Client, installed: Path, tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    link = installed / "map" / "testland-1.0" / "leak.txt"
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip("symlinks need a privilege here")
    assert client.get("/map-data/testland-1.0/leak.txt").status_code == 404


# --- the command ----------------------------------------------------------------------------------------


@pytest.fixture
def cli_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, data_dir: Path) -> Path:
    for name in list(os.environ):
        if name.startswith("IL2KS_") and name != "IL2KS_TEST_DB":
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IL2KS_DATA_DIR", str(data_dir))
    return tmp_path


def test_cli_install_status_remove(cli_env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    assert main(["map", "status"]) == 0
    assert "No map pack installed" in capsys.readouterr().out

    zip_path = build_pack_zip(cli_env / "pack.zip")
    before = current_data_version()
    assert main(["map", "install", str(zip_path)]) == 0
    out = capsys.readouterr().out
    assert "Installed map pack testland 1.0" in out
    assert current_data_version() == before + 1  # page ETags change (TD-28)
    assert active_pack() is not None

    assert main(["map", "status"]) == 0
    out = capsys.readouterr().out
    assert "testland 1.0" in out
    assert "3 vector layers, 1 tiles" in out

    assert main(["map", "remove"]) == 0
    assert "removed" in capsys.readouterr().out
    assert active_pack() is None
    assert main(["map", "remove"]) == 0
    assert "nothing to remove" in capsys.readouterr().out


def test_cli_install_rejects_a_bad_zip(cli_env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    zip_path = build_pack_zip(cli_env / "bad.zip", extra={"../evil.txt": b"x"})
    assert main(["map", "install", str(zip_path)]) == 2
    assert "unsafe path" in capsys.readouterr().err


def test_cli_status_with_broken_install(cli_env: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (cli_env / "data" / "map").mkdir(parents=True)
    (cli_env / "data" / "map" / "active.json").write_text("garbage")
    assert main(["map", "status"]) == 1
    assert "broken" in capsys.readouterr().err
