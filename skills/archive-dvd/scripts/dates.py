"""Date and name each MKV by when its title was recorded, read from the disc's ISO.

A title gets one date: that of its title set's first video file, which is when its first
recording was made. The camera's clock reading is kept as it is, and taken as this
computer's local time, so that it matches the DVD menus.
"""
import os
import re
import zlib
from datetime import datetime, timezone

from disc import SECTOR, number, open_disc, recorded_dates

SEGMENT, INFO, DATE_UTC, CRC32 = 0x18538067, 0x1549A966, 0x4461, 0xBF
MKV_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)


def title_dates(iso):
    """One datetime per title, in disc order, or None if that cannot be told."""
    _, read = open_disc(iso)
    ifo = read("VIDEO_TS.IFO")
    table = number(ifo, 0xC4) * SECTOR
    sets = [ifo[table + 8 + 12 * i + 6] for i in range(number(ifo, table, 2))]
    if len(set(sets)) != len(sets):  # titles sharing a set would share one file date
        return None
    dates = recorded_dates(iso)
    return [dates[f"VTS_{n:02}_1.VOB"] for n in sets]


def _vint(f, keep_marker):
    first = f.read(1)
    if not first or not first[0]:
        raise ValueError("not a readable MKV file")
    length = 9 - first[0].bit_length()
    value = int.from_bytes(first + f.read(length - 1), "big")
    return value if keep_marker else value & ((1 << 7 * length) - 1)


def _children(f, end):
    """Yield (id, data offset, size) of the elements from here up to end."""
    while f.tell() < end:
        ident, size = _vint(f, True), _vint(f, False)
        start = f.tell()
        yield ident, start, size
        f.seek(start + size)


def set_mkv_date(path, when):
    """Overwrite the MKV's date and the file's modified time. Nothing else changes."""
    stamp = when.astimezone(timezone.utc)
    delta = stamp - MKV_EPOCH
    nanoseconds = (delta.days * 86400 + delta.seconds) * 1_000_000_000
    with open(path, "r+b") as f:
        for ident, start, size in _children(f, os.path.getsize(path)):
            if ident != SEGMENT:
                continue
            for child, info_start, info_size in _children(f, start + size):
                if child != INFO:
                    continue
                found = {i: (s, n) for i, s, n in _children(f, info_start + info_size)}
                if found.get(DATE_UTC, (0, 0))[1] != 8:
                    raise ValueError("no date field to overwrite")
                f.seek(found[DATE_UTC][0])
                f.write(nanoseconds.to_bytes(8, "big", signed=True))
                if CRC32 in found:  # the checksum covers everything after itself
                    after = sum(found[CRC32])
                    f.seek(after)
                    crc = zlib.crc32(f.read(info_start + info_size - after))
                    f.seek(found[CRC32][0])
                    f.write(crc.to_bytes(4, "little"))
                break
            else:
                raise ValueError("no segment information")
            break
        else:
            raise ValueError("no segment")
    os.utime(path, (stamp.timestamp(), stamp.timestamp()))


def clip_name(when):
    """File name for a recording. 24-hour clock, so sorting by name sorts by time."""
    return f"{when:%Y_%m_%d_%HH%MM%SS}.mkv"


def stamp_mkvs(folder, iso):
    """Date and rename every MKV in folder.

    A file is matched to its title by MakeMKV's _tNN suffix, or by a name given here
    earlier. Return False, changing nothing, if they can't all be matched.
    """
    dates = title_dates(str(iso))
    names = [clip_name(when) for when in dates or []]
    paths = sorted(folder.glob("*.mkv"))
    found = {}
    for path in paths:
        match = re.search(r"_t(\d+)\.mkv$", path.name)
        if path.name in names:
            found[names.index(path.name)] = path
        elif match:
            found[int(match[1])] = path
    if (dates is None or len(set(names)) != len(names) or len(paths) != len(dates)
            or sorted(found) != list(range(len(dates)))):
        print("Dates: NOT SET, the MKV files cannot be matched to titles with certainty.")
        return False
    for index, when in enumerate(dates):
        path = found[index]
        set_mkv_date(path, when)
        if path.name != names[index]:
            path.rename(path.with_name(names[index]))
        print(f"Dates: {path.name} -> {names[index]}")
    return True
