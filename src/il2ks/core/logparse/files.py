"""Group log files into missions and read their lines (FR-ING-1, FR-ING-13).

Two inputs:
- raw DServer parts: `missionReport(<local start time>)[N].txt`, N = 0, 1, 2, ... (production);
- concatenated archives: one `.txt` or `.txt.zip` holding the whole mission, named after part `[0]`
  (history import, samples).
The mission UID is the timestamp inside the parentheses (doc 06).

A plain `missionReport(...)[0].txt` can be either a raw part 0 or a whole-mission archive; the names are identical.
The caller says which with `group_mission_files(..., txt_as=...)`: production reads parts (the default), history
import reads archives.
"""

import codecs
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import IO, Literal

from il2ks.core.logparse.events import LogEvent
from il2ks.core.logparse.parser import ParseStats, parse_lines

type MissionLogKind = Literal["parts", "archive"]
type SpanBound = date | datetime
"""One end of a span of missions: a date is the whole day, a datetime counts to the minute."""

LOG_ENCODING = "utf-8"
"""Logs are ASCII in practice (doc 12). Read as UTF-8 and replace undecodable bytes, so a stray byte never stops a
mission; it can at most turn one value into a replacement character."""

_READ_SIZE = 1 << 20

_NAME_RE = re.compile(
    r"missionReport\((\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})\)\[(\d+)\]\.txt(\.zip)?",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class MissionLog:
    """The files of one mission, in reading order."""

    mission_uid: str  # "2026-09-19_22-34-13"
    kind: MissionLogKind
    files: tuple[Path, ...]  # parts sorted by N, or exactly one archive


def mission_uid_from_name(name: str) -> str | None:
    """`missionReport(2026-09-19_22-34-13)[3].txt` -> `2026-09-19_22-34-13`; None if the name doesn't match."""
    m = _NAME_RE.fullmatch(name)
    return None if m is None else m.group(1)


def part_number(name: str) -> int:
    """`missionReport(2026-09-19_22-34-13)[3].txt` -> 3; -1 for a name that doesn't match (sorts first)."""
    m = _NAME_RE.fullmatch(name)
    return -1 if m is None else int(m.group(2))


def _span_key(bound: SpanBound) -> str:
    """The start of a mission UID that a span's end compares with: `2026-09-19`, or `2026-09-19_22-34` with a time."""
    return bound.strftime("%Y-%m-%d_%H-%M") if isinstance(bound, datetime) else bound.isoformat()


def mission_in_span(mission_uid: str, since: SpanBound | None, until: SpanBound | None) -> bool:
    """Did the mission start within `since..until` (both inclusive, either may be None)?

    The time is the one in the mission UID (`YYYY-MM-DD_HH-MM-SS`), i.e. the server's local time, which is how admins
    think about "missions since 1 April". It is not `Mission.started_at` (UTC): near midnight the two can differ by a
    day. ISO dates compare correctly as text, so no parsing is needed."""
    if since is not None:
        key = _span_key(since)
        if mission_uid[: len(key)] < key:
            return False
    if until is not None:
        key = _span_key(until)
        if mission_uid[: len(key)] > key:
            return False
    return True


def span_is_reversed(since: SpanBound | None, until: SpanBound | None) -> bool:
    """Can no mission be in the span? Compared at the coarser end: a date is a whole day, so it holds any time of it."""
    if since is None or until is None:
        return False
    first, last = _span_key(since), _span_key(until)
    length = min(len(first), len(last))
    return first[:length] > last[:length]


def group_mission_files(paths: Iterable[Path], *, txt_as: MissionLogKind = "parts") -> list[MissionLog]:
    """Group files into missions, sorted by mission UID. Parts of one mission are sorted numerically by N.

    If both raw parts and an archive exist for the same UID, the raw parts win (they're newer than any archive).

    `txt_as` says what a plain `[0].txt` is: `"parts"` (raw DServer part 0, the default) or `"archive"` (a whole
    mission). A `[N].txt` with N >= 1 is always a part, and makes its mission's `[0].txt` a part too. `.txt.zip` is
    always an archive. With two archives for one UID (a `.txt` and a `.txt.zip`), the plain `.txt` is read (same
    content, no decompression). Names that don't match the pattern are ignored. The same path given twice counts once;
    two different paths with the same UID and N keep the first in path order."""
    parts: defaultdict[str, dict[int, Path]] = defaultdict(dict)
    plain_archives: dict[str, Path] = {}
    zip_archives: dict[str, Path] = {}
    zero_txt: dict[str, Path] = {}
    for path in sorted(set(paths)):
        m = _NAME_RE.fullmatch(path.name)
        if m is None:
            continue
        uid, index = m.group(1), int(m.group(2))
        if m.group(3) is not None:
            zip_archives.setdefault(uid, path)
        elif index == 0:
            zero_txt.setdefault(uid, path)
        else:
            parts[uid].setdefault(index, path)
    for uid, path in zero_txt.items():
        if txt_as == "parts" or uid in parts:
            parts[uid].setdefault(0, path)
        else:
            plain_archives[uid] = path
    logs: list[MissionLog] = []
    for uid in sorted(parts.keys() | plain_archives.keys() | zip_archives.keys()):
        if uid in parts:
            by_index = parts[uid]
            logs.append(MissionLog(uid, "parts", tuple(by_index[i] for i in sorted(by_index))))
        else:
            logs.append(MissionLog(uid, "archive", (plain_archives.get(uid) or zip_archives[uid],)))
    return logs


def _zip_member(archive: zipfile.ZipFile, path: Path) -> zipfile.ZipInfo:
    members = [i for i in archive.infolist() if not i.is_dir() and i.filename.lower().endswith(".txt")]
    if len(members) != 1:
        raise ValueError(f"{path}: expected exactly one .txt inside, found {len(members)}")
    return members[0]


def _decode_lines(raw: IO[bytes]) -> Iterator[str]:
    """The lines of a byte stream, decoded as `LOG_ENCODING` (undecodable bytes replaced), without line endings.
    `\n`, `\r\n` and `\r` all end a line (what `io.TextIOWrapper(newline=None)` does) and no other character does
    (so not `str.splitlines`). Works on megabyte chunks with C-level string methods: a Python generator layer per
    line costs more than the parser's regex."""
    decoder = codecs.getincrementaldecoder(LOG_ENCODING)(errors="replace")
    pending = ""  # the unfinished last line of the previous chunk
    while True:
        chunk = raw.read(_READ_SIZE)
        text = pending + decoder.decode(chunk, final=not chunk)
        held = ""
        if chunk and text.endswith("\r"):
            text, held = text[:-1], "\r"  # maybe the first half of a `\r\n` that the chunk boundary split
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        pending = lines.pop() + held
        yield from lines
        if not chunk:
            if pending:
                yield pending
            return


def _read_file_lines(path: Path) -> Iterator[str]:
    if path.name.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as archive, archive.open(_zip_member(archive, path)) as raw:
            yield from _decode_lines(raw)
    else:
        with path.open("rb") as raw:
            yield from _decode_lines(raw)


PART_HEADER = " AType:15 "
"""Every part the server writes starts with `T:<n> AType:15 VER:18` (doc 12); `<n>` grows with the part number."""

_HEADER_SEARCH_END = 24  # "T:" + a tick of up to 12 digits + PART_HEADER: never searched past this


def part_header_tick(line: str) -> int | None:
    """The tick of a part header line (`T:12654 AType:15 VER:18`), else `None`. Line endings may be attached."""
    at = line.find(PART_HEADER, 0, _HEADER_SEARCH_END)
    if at < 3 or not line.startswith("T:"):
        return None
    digits = line[2:at]
    return int(digits) if digits.isdigit() else None


def in_part_order(lines: Iterable[str]) -> Iterator[str]:
    """The lines with the mission's parts in the order the server wrote them, by their header ticks (stable).

    An archive can hold parts out of order (Yalu mission 215, 2026-12-18: an archive rebuilt for late parts had them
    at its end), and a line read before the event that created its object is lost (sortie 5744's takeoff). No part can
    be passed on before the whole mission is read, since a lower part can still come last; so one pass collects the
    lines into one list and notes the part headers (a bounded `str.find` per line). In order, as every sample mission
    but one is, that list is yielded as it is; only a scrambled mission is sorted, by slices of the list.

    A header tick that comes twice is no scramble but the same mission twice (a feeder that appended it again): it is
    left as it is, so the replay still meets every sortie twice and the ingest refuses the log ("same sortie twice")."""
    buffered: list[str] = []
    headers: list[tuple[int, int]] = []  # (header tick, index of the header line in `buffered`)
    seen: set[int] = set()
    ordered = True
    repeated = False
    previous = -1
    for line in lines:
        if line.find(PART_HEADER, 0, _HEADER_SEARCH_END) != -1:
            tick = part_header_tick(line)
            if tick is not None:
                ordered = ordered and tick >= previous
                repeated = repeated or tick in seen
                seen.add(tick)
                previous = tick
                headers.append((tick, len(buffered)))
        buffered.append(line)
    if ordered or repeated:
        yield from buffered
        return
    yield from buffered[: headers[0][1]]  # lines before the first header stay first
    bounds = [*(start for _, start in headers), len(buffered)]
    parts = sorted(range(len(headers)), key=lambda i: headers[i][0])
    for i in parts:
        yield from buffered[bounds[i] : bounds[i + 1]]


def read_mission_lines(log: MissionLog) -> Iterator[str]:
    """Yield the mission's lines in part order (`in_part_order`), without line endings. Reads `.txt.zip` archives
    without extracting them.

    A UTF-8 byte order mark at the start of a file is dropped. Raises `ValueError` for a zip that doesn't hold
    exactly one `.txt`."""
    return in_part_order(_read_lines_as_stored(log))


def _read_lines_as_stored(log: MissionLog) -> Iterator[str]:
    for path in log.files:
        lines = _read_file_lines(path)
        for first in lines:
            yield first.removeprefix("﻿")
            break
        yield from lines


def parse_mission(log: MissionLog, stats: ParseStats) -> Iterator[LogEvent]:
    """`parse_lines(read_mission_lines(log), stats)`."""
    return parse_lines(read_mission_lines(log), stats)
