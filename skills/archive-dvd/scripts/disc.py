"""Read DVD-Video structure from an ISO image, a drive or a folder."""
import os
import struct
from datetime import datetime

SECTOR = 2048


def number(data, offset, size=4):
    return int.from_bytes(data[offset:offset + size], "big")


def _iso_entries(f, lba, size):
    f.seek(lba * SECTOR)
    data = f.read(size)
    i = 0
    while i < len(data):
        length = data[i]
        if length == 0:
            i = (i // SECTOR + 1) * SECTOR
            continue
        r = data[i:i + length]
        name = r[33:33 + r[32]].decode("latin-1").split(";")[0].upper()
        yield name, struct.unpack("<I", r[2:6])[0], struct.unpack("<I", r[10:14])[0], r[18:24]
        i += length


def _video_ts(f):
    """The directory entries of the image's VIDEO_TS folder."""
    f.seek(16 * SECTOR)
    volume = f.read(SECTOR)
    if volume[1:6] != b"CD001":
        raise SystemExit("Not an ISO 9660 image.")
    root = volume[156:190]
    for name, lba, size, _ in _iso_entries(f, struct.unpack("<I", root[2:6])[0],
                                        struct.unpack("<I", root[10:14])[0]):
        if name == "VIDEO_TS":
            return list(_iso_entries(f, lba, size))
    raise SystemExit("No VIDEO_TS folder: this is not a DVD-Video image.")


def _iso_files(f):
    """Map name -> (byte offset, size) for the files in the image's VIDEO_TS folder."""
    return {n: (lba * SECTOR, size) for n, lba, size, _ in _video_ts(f)}


def recorded_dates(iso):
    """Map name -> the date and time on the recorder's clock when it wrote each file."""
    with open(iso, "rb") as f:
        return {n: datetime(1900 + d[0], *d[1:]) for n, _, _, d in _video_ts(f)
                if len(n) > 2}  # skips the entries for the folder itself and its parent


def open_disc(source):
    """Return (file names, read(name, offset, length)) for an image or folder."""
    if os.path.isdir(source):
        sub = os.path.join(source, "VIDEO_TS")
        folder = sub if os.path.isdir(sub) else source
        files = {n.upper(): os.path.join(folder, n) for n in os.listdir(folder)}

        def read(name, offset=0, length=-1):
            with open(files[name], "rb") as f:
                f.seek(offset)
                return f.read(length)
    else:
        image = open(source, "rb")
        files = _iso_files(image)

        def read(name, offset=0, length=-1):
            start, size = files[name]
            image.seek(start + offset)
            return image.read(size - offset if length < 0 else length)
    return files, read


def info_files(source):
    """The .IFO contents, which identify a particular disc."""
    files, read = open_disc(source)
    return {n: read(n) for n in files if n.endswith(".IFO")}


def title_count(source):
    _, read = open_disc(source)
    ifo = read("VIDEO_TS.IFO")
    return number(ifo, number(ifo, 0xC4) * SECTOR, 2)
