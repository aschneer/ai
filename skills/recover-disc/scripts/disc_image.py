"""The image being recovered, and the map beside it that lets later runs continue.

Both are written straight through to Windows, so a run that is killed loses nothing.
"""
import mmap
import os
from pathlib import Path
from typing import Self

from disc_drive import DiscDrive
from sector_map import FILLER, READ, SECTOR


class ImageError(Exception):
    pass


def map_path(image_path: str | Path) -> Path:
    return Path(f"{image_path}.map")


class DiscImage:
    def __init__(self, path: Path) -> None:
        self._image = open(path, "r+b", buffering=0)
        self._map = open(map_path(path), "r+b")
        self.states = mmap.mmap(self._map.fileno(), 0)

    def read(self, sector: int, count: int) -> bytes:
        self._image.seek(sector * SECTOR)
        return self._image.read(count * SECTOR)

    def write(self, sector: int, data: bytes) -> None:
        self._image.seek(sector * SECTOR)
        self._image.write(data)

    def close(self) -> None:
        os.fsync(self._image.fileno())
        self.states.flush()
        self.states.close()
        self._map.close()
        self._image.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def create_image(path: Path, sectors: int) -> None:
    """Make a full-size image of filler, and a map with every sector untried."""
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = Path(f"{path}.partial")
    with open(unfinished, "wb") as f:
        for start in range(0, sectors, 512):
            f.write(FILLER * min(512, sectors - start))
    with open(map_path(path), "xb") as f:
        f.write(bytes(sectors))
    unfinished.rename(path)


def open_image(path: str | Path, sectors: int) -> DiscImage:
    """Continue the image at path, or create it. Never overwrites another image."""
    path = Path(path)
    if path.exists() != map_path(path).exists():
        raise ImageError(f"{path} and its .map file must both exist, or neither.")
    if not path.exists():
        create_image(path, sectors)
    if map_path(path).stat().st_size != sectors:
        raise ImageError("This disc is a different size from the image. Wrong disc?")
    return DiscImage(path)


def load_states(path: str | Path) -> bytes:
    """The map alone, for looking at progress without a disc."""
    if not map_path(path).exists():
        raise ImageError(f"No map beside {path}.")
    return map_path(path).read_bytes()


def confirm_same_disc(
    image: DiscImage, drive: DiscDrive, enough: int = 3, attempts: int = 8
) -> None:
    """Compare sectors read earlier with the disc, so two discs are never mixed."""
    known = [i for i, state in enumerate(image.states[:]) if state in READ]
    matches = 0
    for sector in known[::max(1, len(known) // attempts)]:
        try:
            data = drive.read(sector, 1)
        except OSError:
            continue
        if data != image.read(sector, 1):
            raise ImageError("The disc does not match the image. Wrong disc?")
        matches += 1
        if matches == enough:
            break
    if known and not matches:
        raise ImageError("Could not reread any sector to confirm this is the "
                         "same disc.")
