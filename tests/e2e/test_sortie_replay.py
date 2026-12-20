"""The sortie replay under the sortie map (FR-WEB-35): play/pause, slider, clock, speeds, caption, remembered speed.

Runs on a tiny synthetic map pack (installed by `tests.e2e.mappack_setup`, never real map data) and gives Ace's sortie a
hand-made timeline with positions. The plane is a symbol layer of the map; map.js mirrors its state in `data-replay-*`
attributes of the controls, which is what these tests read."""

import re
import subprocess
import sys
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.conftest import REPO_ROOT
from tests.e2e.conftest import TweakData, _child_env  # pyright: ignore[reportPrivateUsage]
from tests.e2e.world import World
from tests.factories import STARTED_AT

pytestmark = pytest.mark.e2e

SPEED_KEY = "il2ks.replay.speed"
POSITIONS = [(2000.0, 2000.0), (6000.0, 3000.0), (6000.0, 12000.0), (14000.0, 16000.0)]
SECONDS = [0, 60, 600, 3700]  # 1:01:40 at the end: the clock shows hours


def timeline() -> list[dict[str, object]]:
    kinds = ["spawn", "takeoff", "kill", "sortie_end"]
    return [
        {
            "tick": i * 10,
            "at": (STARTED_AT + timedelta(seconds=s)).isoformat(),
            "kind": kind,
            "detail": "landed" if kind == "sortie_end" else "",
            "pos": [x, 100.0, z],
            "counterpart": None,
        }
        for i, (kind, s, (x, z)) in enumerate(zip(kinds, SECONDS, POSITIONS, strict=True))
    ]


@pytest.fixture
def replay_page(
    page: Page, base_url: str, world: World, tweak_data: TweakData, _e2e_data_dir: tuple[Path, object]
) -> Iterator[Page]:
    tweak_data("PlayerSortie", world.ace_sortie_pk, {"timeline": timeline(), "spawned_at": STARTED_AT.isoformat()})
    data_dir = _e2e_data_dir[0]

    def run(action: str) -> None:
        done = subprocess.run(
            [sys.executable, "-m", "tests.e2e.mappack_setup", action],
            cwd=REPO_ROOT,
            env=_child_env(data_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        assert done.returncode == 0, f"{action} of the map pack failed:\n{done.stdout}\n{done.stderr}"

    run("install")
    try:
        page.goto(f"/sorties/{world.ace_sortie_pk}/")
        yield page
    finally:
        run("remove")


def controls(page: Page) -> Locator:
    return page.get_by_role("region", name="Replay of the sortie")


def attr(box: Locator, name: str) -> str:
    return box.get_attribute(name) or ""


def seconds_of(box: Locator) -> int:
    return int(attr(box, "data-replay-t"))


def test_nothing_moves_until_play_then_the_plane_follows_the_events(replay_page: Page) -> None:
    page = replay_page
    box = controls(page)
    expect(box).to_be_visible()
    expect(box.get_by_text("The plane moves in a straight line between events.")).to_be_visible()
    play = box.get_by_role("button", name="Play")
    expect(box.get_by_text("0:00", exact=True)).to_be_visible()
    start = (attr(box, "data-replay-lon"), attr(box, "data-replay-lat"))
    page.wait_for_timeout(600)
    assert seconds_of(box) == 0, "the plane moved before play was pressed"
    expect(box.locator(".map-replay__caption")).to_contain_text("Spawned")

    play.click()
    expect(box.get_by_role("button", name="Pause")).to_be_visible()
    expect(box).to_have_attribute("data-replay-t", re.compile(r"^[1-9]\d*$"))  # 100x: seconds pass fast
    assert (attr(box, "data-replay-lon"), attr(box, "data-replay-lat")) != start
    expect(box.locator(".map-replay__caption")).to_contain_text(re.compile(r"\d:\d\d \u00b7 "))

    expect(box.get_by_role("button", name="Play")).to_be_visible(timeout=60_000)  # it stops at the end
    assert seconds_of(box) == SECONDS[-1]
    expect(box.locator(".map-replay__clock")).to_have_text("1:01:40")
    expect(box.locator(".map-replay__caption")).to_contain_text("1:01:40")
    box.get_by_role("button", name="Play").click()  # again from the beginning
    expect(box).to_have_attribute("data-replay-playing", "true")
    assert seconds_of(box) < SECONDS[-1]


def test_the_slider_scrubs_to_a_point_on_a_straight_segment(replay_page: Page) -> None:
    box = controls(replay_page)
    slider = box.get_by_role("slider", name="Position in the sortie")
    expect(slider).to_be_visible()
    slider.fill("330")  # halfway between the takeoff (60 s) and the kill (600 s)
    expect(box).to_have_attribute("data-replay-t", "330")
    expect(box.locator(".map-replay__clock")).to_have_text("5:30")
    lon, lat = float(attr(box, "data-replay-lon")), float(attr(box, "data-replay-lat"))
    # the segment is straight and the plane is halfway: its position is the mean of the two events' positions
    slider.fill("60")
    lon0, lat0 = float(attr(box, "data-replay-lon")), float(attr(box, "data-replay-lat"))
    slider.fill("600")
    lon1, lat1 = float(attr(box, "data-replay-lon")), float(attr(box, "data-replay-lat"))
    assert lon == pytest.approx((lon0 + lon1) / 2, abs=2e-6)
    assert lat == pytest.approx((lat0 + lat1) / 2, abs=2e-6)
    assert 0 <= int(attr(box, "data-replay-bearing")) % 360 < 360
    assert not box.get_by_role("button", name="Pause").is_visible(), "scrubbing alone must not start the replay"


def test_scrubbing_while_playing_keeps_playing(replay_page: Page) -> None:
    box = controls(replay_page)
    box.get_by_role("button", name="Play").click()
    box.get_by_role("slider", name="Position in the sortie").fill("100")
    expect(box).to_have_attribute("data-replay-playing", "true")
    expect(box).to_have_attribute("data-replay-t", re.compile(r"^(1\d\d|[2-9]\d\d)"))


def test_speeds_presets_custom_and_the_remembered_choice(replay_page: Page) -> None:
    page = replay_page
    box = controls(page)
    expect(box.get_by_role("button", name="100\u00d7")).to_have_attribute("aria-pressed", "true")  # the default
    box.get_by_role("button", name="500\u00d7").click()
    expect(box.get_by_role("button", name="500\u00d7")).to_have_attribute("aria-pressed", "true")
    expect(box.get_by_role("button", name="100\u00d7")).to_have_attribute("aria-pressed", "false")
    assert page.evaluate(f"localStorage.getItem('{SPEED_KEY}')") == "500"
    box.get_by_role("button", name="30\u00d7").click()
    box.get_by_role("button", name="Play").click()
    page.wait_for_timeout(1000)
    slow = seconds_of(box)
    assert 0 < slow < 120, f"30x for about a second is about 30 s, got {slow}"
    box.get_by_role("button", name="Pause").click()

    custom = box.get_by_role("spinbutton", name="Custom speed, 1 to 2000 times")
    custom.fill("1500")
    custom.press("Tab")
    assert page.evaluate(f"localStorage.getItem('{SPEED_KEY}')") == "1500"
    for name in ("30\u00d7", "100\u00d7", "500\u00d7"):
        expect(box.get_by_role("button", name=name)).to_have_attribute("aria-pressed", "false")
    custom.fill("99999")
    custom.press("Tab")
    expect(custom).to_have_value("2000")  # clamped
    custom.fill("1500")
    custom.press("Tab")

    page.goto(page.url)  # a visit later (a reload keeps the scroll position: the map would wait below the fold)
    box = controls(page)
    expect(box).to_be_visible()
    expect(box.get_by_role("spinbutton", name="Custom speed, 1 to 2000 times")).to_have_value("1500")
    page.evaluate(f"localStorage.setItem('{SPEED_KEY}', '500')")
    page.goto(page.url)
    expect(controls(page).get_by_role("button", name="500\u00d7")).to_have_attribute("aria-pressed", "true")


def test_the_replay_works_by_keyboard(replay_page: Page) -> None:
    box = controls(replay_page)
    play = box.get_by_role("button", name="Play")
    play.focus()
    replay_page.keyboard.press("Enter")
    expect(box).to_have_attribute("data-replay-playing", "true")
    replay_page.keyboard.press("Space")
    expect(box).to_have_attribute("data-replay-playing", "false")
    replay_page.keyboard.press("Tab")
    expect(box.get_by_role("slider")).to_be_focused()
    # Wherever the pause left it: between Enter and Space a slow runner plays some seconds of the sortie
    # (CI 2026-12-20: 16 s at 100x, so the arrow went to 17, not 1).
    paused_at = int(box.get_attribute("data-replay-t") or "0")
    replay_page.keyboard.press("ArrowRight")
    expect(box).to_have_attribute("data-replay-t", str(paused_at + 1))


def test_the_page_stays_without_a_map_without_a_pack(page: Page, world: World) -> None:
    page.goto(f"/sorties/{world.ace_sortie_pk}/")
    expect(page.get_by_role("region", name="Replay of the sortie")).to_have_count(0)
