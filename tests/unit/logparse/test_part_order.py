"""A mission's parts are read in the order the server wrote them, whatever order a file holds them in (doc 12).

Found on stats.yalu.info mission 215 (2026-12-18), sortie 5744: the archive held parts 1-9 after later parts, because
rebuilding an archive for late parts (FR-ING-18) appended them at its end. The takeoff line came 67 lines before the
spawn of its aircraft, so it was dropped: the MiG "never took off", its pilot's disconnect under fire was no death and
the F-80 that shot it up got no kill. Every part starts with its `T:<n> AType:15 VER:18` header line, and the header
ticks grow with the part number, so they put the parts back in order."""

import zipfile
from pathlib import Path

from il2ks.core.catalog.loader import load_default_catalog
from il2ks.core.logparse.files import MissionLog, in_part_order, read_mission_lines
from il2ks.core.logparse.parser import ParseStats, parse_lines
from il2ks.core.replay.state import run


def _part(header: int, *lines: str) -> list[str]:
    return [f"T:{header} AType:15 VER:18", *lines]


def test_parts_in_order_are_left_as_they_are() -> None:
    """Lines inside a part may tick backwards from its header (the header is written when the part is): untouched."""
    lines = [*_part(150, "T:0 AType:0", "T:10 AType:9"), *_part(1799, "T:1700 AType:6", "T:1650 AType:5")]
    assert list(in_part_order(lines)) == lines


def test_parts_out_of_order_are_put_back_by_their_header_tick() -> None:
    zero, one, two, three = _part(150, "a"), _part(1799, "b"), _part(2385, "c"), _part(12654, "d")
    scrambled = [*zero, *three, *one, *two]
    assert list(in_part_order(scrambled)) == [*zero, *one, *two, *three]


def test_lines_before_the_first_header_stay_first() -> None:
    lines = ["T:0 AType:0", *_part(900, "b"), *_part(300, "a")]
    assert list(in_part_order(lines)) == ["T:0 AType:0", *_part(300, "a"), *_part(900, "b")]


def test_a_mission_written_twice_is_left_as_it_is() -> None:
    """A repeated header tick means the same mission twice (a feeder appended it again), not a scramble: sorting would
    interleave the two copies and hide the doubled sorties from the check that refuses such a log
    (test_live_sorties, "same sortie twice"). Found by the full check of the part-order fix."""
    mission = [*_part(150, "T:0 AType:0", "T:10 AType:10"), *_part(1799, "T:1700 AType:5")]
    doubled = [*mission, *mission]
    assert list(in_part_order(doubled)) == doubled


def test_an_archive_with_scrambled_parts_is_read_in_part_order(tmp_path: Path) -> None:
    path = tmp_path / "missionReport(2026-12-18_17-27-01)[0].txt.zip"
    text = "\r\n".join([*_part(150, "a"), *_part(12654, "d"), *_part(1799, "b")]) + "\r\n"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("missionReport(2026-12-18_17-27-01)[0].txt", text)
    lines = list(read_mission_lines(MissionLog("2026-12-18_17-27-01", "archive", (path,))))
    assert lines == [*_part(150, "a"), *_part(1799, "b"), *_part(12654, "d")]


SPAWN = (
    "T:4975 AType:10 PLID:8193 PID:9217 BUL:200 SH:0 BOMB:0 RCT:0 (203704.3281,337.6785,312956.4688) "
    "IDS:00000000-0000-0000-0000-000000000001 LOGIN:00000000-0000-0000-0000-000000000002 NAME:Pilot1 "
    "TYPE:MiG-15bis COUNTRY:501 FORM:0 FIELD:1154048 INAIR:2 PARENT:-1 ISPL:1 ISTSTART:1 PAYLOAD:1 FUEL:1.0000 "
    "SKIN:mig15bis/mig15bis_blank_10#1.dds WM:1"
)


def test_a_takeoff_stored_before_its_spawn_still_counts() -> None:
    """Sortie 5744's shape: the part with the takeoff (header T:12654) sits before the part with the spawn (T:5111)."""
    start = _part(
        150,
        "T:0 AType:0 GDate:1950.8.14 GTime:6:0:0 MFile:Multiplayer/Dogfight\\test.msnbin MID: GType:2 "
        "CNTRS:0:0,101:1,201:2,501:1,601:2 SETTS:0000000000000000000000000 MODS:0 PRESET:0 AQMID:0 ROUNDS:1 POINTS:0",
        "T:10 AType:9 AID:1154048 COUNTRY:501 POS(203704.2812, 336.5522, 312956.4688) IDS()",
    )
    takeoff = _part(
        12654,
        "T:11240 AType:30 ID:8193 POS(203448.3594,346.7397,311846.6562)",
        "T:11320 AType:5 PID:8193 POS(203437.1094, 358.4379, 311727.9062)",
    )
    spawn = _part(
        5111,
        "T:4975 AType:12 ID:8193 TYPE:MiG-15bis COUNTRY:501 NAME:noname PID:-1 "
        "POS(203704.3281,337.7038,312956.4688) MID:-1",
        SPAWN,
        "T:4990 AType:31 ID:8193 POS(203704.3125,337.6094,312956.4688)",
    )
    end = _part(
        90000,
        "T:88340 AType:4 PLID:8193 PID:9217 BUL:200 SH:0 BOMB:0 RCT:0 (158324.5312,2507.3965,254421.6250)",
        "T:88344 AType:16 BOTID:9217 POS(158324.5312,2507.3965,254421.6250)",
    )
    lines = [*start, *takeoff, *spawn, *end]
    (sortie,) = run(parse_lines(in_part_order(lines), ParseStats()), load_default_catalog()).sorties
    assert sortie.outcome != "not_taken_off"
    assert sortie.flight_time_s > 1500  # from the takeoff at T:11320 to the end at T:88340
