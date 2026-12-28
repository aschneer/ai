"""Date and name each MKV by when its title was recorded, read from the disc's ISO.

A title gets one date: that of its title set's first video file, which is when its
first recording was made. The camera's clock reading is kept as it is, and taken as
this computer's local time, so that it matches the DVD menus.
"""
import os
import re
import zlib
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from disc import recorded_dates, title_sets

SEGMENT, INFO, DATE_UTC, CRC32 = 0x18538067, 0x1549A966, 0x4461, 0xBF
DATE_SIZE = 8
MKV_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)


def title_dates(iso: Path) -> list[datetime] | None:
    """One datetime per title, in disc order, or None if that cannot be told."""
    sets = title_sets(iso)
    if len(set(sets)) != len(sets):  # titles sharing a set would share one file date
        return None
    dates = recorded_dates(iso)
    return [dates[f"VTS_{n:02}_1.VOB"] for n in sets]


def _read_vint(f: BinaryIO, keep_marker: bool) -> int:
    """Read one of MKV's variable-length numbers."""
    first = f.read(1)
    if not first or not first[0]:
        raise ValueError("not a readable MKV file")
    length = 9 - first[0].bit_length()
    value = int.from_bytes(first + f.read(length - 1), "big")
    return value if keep_marker else value & ((1 << 7 * length) - 1)


def _children(f: BinaryIO, end: int) -> Iterator[tuple[int, int, int]]:
    """Yield (id, data offset, size) of the elements from here up to end."""
    while f.tell() < end:
        ident, size = _read_vint(f, True), _read_vint(f, False)
        start = f.tell()
        yield ident, start, size
        f.seek(start + size)


def _enter_child(f: BinaryIO, end: int, wanted: int) -> int:
    """Move to the start of the wanted element's data, and return where it ends."""
    for ident, start, size in _children(f, end):
        if ident == wanted:
            return start + size
    raise ValueError(f"no MKV element {wanted:#x}")


def _overwrite_date(f: BinaryIO, info_end: int, date: bytes) -> None:
    """Replace the date in the segment information that starts here."""
    fields = {ident: (start, size) for ident, start, size in _children(f, info_end)}
    start, size = fields.get(DATE_UTC, (0, 0))
    if size != DATE_SIZE:
        raise ValueError("no date field to overwrite")
    f.seek(start)
    f.write(date)
    if CRC32 in fields:
        checksum_start, checksum_size = fields[CRC32]
        covered = checksum_start + checksum_size  # it covers everything after itself
        f.seek(covered)
        checksum = zlib.crc32(f.read(info_end - covered))
        f.seek(checksum_start)
        f.write(checksum.to_bytes(4, "little"))


def set_mkv_date(path: Path, when: datetime) -> None:
    """Overwrite the MKV's date and the file's modified time. Nothing else changes."""
    stamp = when.astimezone(timezone.utc)
    delta = stamp - MKV_EPOCH
    nanoseconds = (delta.days * 86400 + delta.seconds) * 1_000_000_000
    date = nanoseconds.to_bytes(DATE_SIZE, "big", signed=True)
    with open(path, "r+b") as f:
        segment_end = _enter_child(f, path.stat().st_size, SEGMENT)
        info_end = _enter_child(f, segment_end, INFO)
        _overwrite_date(f, info_end, date)
    os.utime(path, (stamp.timestamp(), stamp.timestamp()))


def clip_name(when: datetime) -> str:
    """File name for a recording. 24-hour clock, so sorting by name sorts by time."""
    return f"{when:%Y_%m_%d_%HH%MM%SS}.mkv"


def _match_titles(paths: list[Path], names: list[str]) -> list[Path] | None:
    """The file of each title, in disc order, or None if that is not certain.

    A file is matched by MakeMKV's _tNN suffix, or by a name given here earlier.
    """
    found = {}
    for path in paths:
        suffix = re.search(r"_t(\d+)\.mkv$", path.name)
        if path.name in names:
            found[names.index(path.name)] = path
        elif suffix:
            found[int(suffix[1])] = path
    titles = range(len(names))
    names_clash = len(set(names)) != len(names)
    if names_clash or len(paths) != len(names) or sorted(found) != list(titles):
        return None
    return [found[title] for title in titles]


def stamp_mkvs(folder: Path, iso: Path) -> bool:
    """Date and rename every MKV in folder.

    Return False, changing nothing, if they can't all be matched to titles.
    """
    dates = title_dates(iso)
    names = [clip_name(when) for when in dates or []]
    paths = _match_titles(sorted(folder.glob("*.mkv")), names)
    if dates is None or paths is None:
        print("Dates: NOT SET, the MKV files cannot be matched to titles "
              "with certainty.")
        return False
    for path, when, name in zip(paths, dates, names):
        set_mkv_date(path, when)
        if path.name != name:
            path.rename(path.with_name(name))
        print(f"Dates: {path.name} -> {name}")
    return True
