"""Read DVD-Video structure from an ISO image, a drive or a folder."""
import struct
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, NamedTuple

SECTOR = 2048
VOLUME_SECTOR = 16  # where ISO 9660 puts the volume descriptor
TITLE_TABLE_POINTER = 0xC4  # in VIDEO_TS.IFO

ReadFile = Callable[..., bytes]  # read(name, offset=0, length=-1)


class IsoEntry(NamedTuple):
    name: str
    sector: int
    size: int
    date: bytes  # years since 1900, month, day, hour, minute, second


def number(data: bytes, offset: int, size: int = 4) -> int:
    return int.from_bytes(data[offset:offset + size], "big")


def _parse_entry(record: bytes) -> IsoEntry:
    sector, size = struct.unpack("<2xI4xI", record[:14])
    name = record[33:33 + record[32]].decode("latin-1").split(";")[0].upper()
    return IsoEntry(name, sector, size, record[18:24])


def _iso_entries(f: BinaryIO, folder: IsoEntry) -> Iterator[IsoEntry]:
    f.seek(folder.sector * SECTOR)
    data = f.read(folder.size)
    i = 0
    while i < len(data):
        length = data[i]
        if length == 0:  # entries never cross a sector, so the rest of it is padding
            i = (i // SECTOR + 1) * SECTOR
            continue
        yield _parse_entry(data[i:i + length])
        i += length


def _video_ts(f: BinaryIO) -> list[IsoEntry]:
    """The directory entries of the image's VIDEO_TS folder."""
    f.seek(VOLUME_SECTOR * SECTOR)
    volume = f.read(SECTOR)
    if volume[1:6] != b"CD001":
        raise SystemExit("Not an ISO 9660 image.")
    for entry in _iso_entries(f, _parse_entry(volume[156:190])):
        if entry.name == "VIDEO_TS":
            return list(_iso_entries(f, entry))
    raise SystemExit("No VIDEO_TS folder: this is not a DVD-Video image.")


def recorded_dates(iso: Path) -> dict[str, datetime]:
    """Map name -> the recorder's clock reading when it wrote each file."""
    with open(iso, "rb") as f:
        return {e.name: datetime(1900 + e.date[0], *e.date[1:]) for e in _video_ts(f)
                if len(e.name) > 2}  # skips the folder itself and its parent


def _open_folder(source: Path) -> tuple[Collection[str], ReadFile]:
    subfolder = source / "VIDEO_TS"
    folder = subfolder if subfolder.is_dir() else source
    paths = {path.name.upper(): path for path in folder.iterdir()}

    def read(name: str, offset: int = 0, length: int = -1) -> bytes:
        with open(paths[name], "rb") as f:
            f.seek(offset)
            return f.read(length)

    return paths, read


def _open_image(image: BinaryIO) -> tuple[Collection[str], ReadFile]:
    entries = {entry.name: entry for entry in _video_ts(image)}

    def read(name: str, offset: int = 0, length: int = -1) -> bytes:
        entry = entries[name]
        image.seek(entry.sector * SECTOR + offset)
        return image.read(entry.size - offset if length < 0 else length)

    return entries, read


@contextmanager
def open_disc(source: Path) -> Iterator[tuple[Collection[str], ReadFile]]:
    """Give (file names, read(name, offset, length)) for an image or folder."""
    if source.is_dir():
        yield _open_folder(source)
        return
    with open(source, "rb") as image:
        yield _open_image(image)


def info_files(source: Path) -> dict[str, bytes]:
    """The .IFO contents, which identify a particular disc."""
    with open_disc(source) as (files, read):
        return {name: read(name) for name in files if name.endswith(".IFO")}


def title_sets(source: Path) -> list[int]:
    """The number of the title set holding each title, in disc order."""
    with open_disc(source) as (_, read):
        ifo = read("VIDEO_TS.IFO")
    table = number(ifo, TITLE_TABLE_POINTER) * SECTOR
    return [ifo[table + 8 + 12 * i + 6] for i in range(number(ifo, table, 2))]


def title_count(source: Path) -> int:
    return len(title_sets(source))
