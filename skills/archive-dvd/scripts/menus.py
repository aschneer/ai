"""Save DVD menu pages as numbered PNG files."""
import hashlib
import os
import shutil
import subprocess
import tempfile
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import NamedTuple

from disc import SECTOR, ReadFile, number, open_disc

MAIN_MENU_POINTER, TITLE_MENU_POINTER = 0xC8, 0xD0

Cell = tuple[int, int]  # first and last sector, relative to the menu video


class MenuSet(NamedTuple):
    label: str
    video: str
    cells: list[Cell]


def menu_cells(ifo: bytes, table_pointer: int) -> Iterator[Cell]:
    start = number(ifo, table_pointer) * SECTOR
    if not start:
        return
    table = ifo[start:]
    for unit in range(number(table, 0, 2)):
        language = table[number(table, 12 + 8 * unit):]
        for i in range(number(language, 0, 2)):
            yield from _chain_cells(language[number(language, 12 + 8 * i):])


def _chain_cells(chain: bytes) -> Iterator[Cell]:
    playback = number(chain, 0xE8, 2)
    for i in range(chain[3]):
        cell = playback + 24 * i
        yield number(chain, cell + 8), number(chain, cell + 20)


def menu_sets(files: Collection[str], read: ReadFile) -> Iterator[MenuSet]:
    """The main menu, then the menu of each title set."""
    sources = [("VIDEO_TS.IFO", "VIDEO_TS.VOB", MAIN_MENU_POINTER, "main")]
    sources += [(f"VTS_{n:02}_0.IFO", f"VTS_{n:02}_0.VOB", TITLE_MENU_POINTER,
                 f"title{n:02}") for n in range(1, 100)]
    for ifo, video, pointer, label in sources:
        if ifo in files and video in files:
            cells = list(dict.fromkeys(menu_cells(read(ifo), pointer)))
            if cells:
                yield MenuSet(label, video, cells)


def find_ffmpeg() -> str:
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    packages = local / "Microsoft" / "WinGet" / "Packages"
    for exe in packages.glob("*FFmpeg*/*/bin/ffmpeg.exe"):
        return str(exe)
    raise SystemExit("ffmpeg not found. Install it with: winget install ffmpeg")


def save_first_frame(ffmpeg: str, clip: Path, png: Path) -> str | None:
    """Write the clip's first frame at its display shape. Return an error or None."""
    process = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(clip), "-map", "0:v:0", "-frames:v", "1",
         "-vf", "scale=trunc(iw*sar/2)*2:ih,setsar=1", str(png)],
        capture_output=True, text=True, errors="replace")
    return None if png.exists() else process.stderr.strip()[:200]


def numbered_name(label: str, page: int, total: int) -> str:
    """Zero-padded so that sorting by name gives page order."""
    return f"{label}_menu_{page:0{max(2, len(str(total)))}}.png"


class MenuExtractor:
    """Saves menu pages into a folder, each distinct image once."""

    def __init__(self, ffmpeg: str, out: Path) -> None:
        self.ffmpeg, self.out = ffmpeg, out
        self.saved = self.failed = 0
        self._seen: set[bytes] = set()

    def save_set(self, menu: MenuSet, read: ReadFile) -> None:
        page = 1
        for first, last in menu.cells:
            clip = read(menu.video, first * SECTOR, (last - first + 1) * SECTOR)
            image, error = self._render(clip)
            if image is None:
                self.failed += 1
                print(f"FAILED {menu.label} cell at sector {first}: {error}")
            elif self._is_new(image):
                target = self.out / numbered_name(menu.label, page, len(menu.cells))
                target.write_bytes(image)
                print(target)
                self.saved += 1
                page += 1

    def _render(self, clip: bytes) -> tuple[bytes | None, str | None]:
        """Return (PNG image, None), or (None, error)."""
        with tempfile.TemporaryDirectory() as folder:
            clip_path, png = Path(folder, "cell.vob"), Path(folder, "frame.png")
            clip_path.write_bytes(clip)
            error = save_first_frame(self.ffmpeg, clip_path, png)
            return (png.read_bytes(), None) if error is None else (None, error)

    def _is_new(self, image: bytes) -> bool:
        digest = hashlib.sha256(image).digest()
        is_new = digest not in self._seen
        self._seen.add(digest)
        return is_new


def extract_menus(source: Path, out: Path) -> tuple[int, int]:
    """Save every distinct menu page into out. Return (saved, failed)."""
    extractor = MenuExtractor(find_ffmpeg(), out)
    out.mkdir(parents=True, exist_ok=True)
    with open_disc(source) as (files, read):
        for menu in menu_sets(files, read):
            extractor.save_set(menu, read)
    return extractor.saved, extractor.failed
