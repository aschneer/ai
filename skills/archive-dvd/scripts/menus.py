"""Save DVD menu pages as numbered PNG files."""
import glob
import hashlib
import os
import shutil
import subprocess
import tempfile

from disc import SECTOR, number, open_disc


def menu_cells(ifo, table_pointer):
    """Yield (first, last) sector of every menu cell, relative to the menu video."""
    start = number(ifo, table_pointer) * SECTOR
    if not start:
        return
    table = ifo[start:]
    for unit in range(number(table, 0, 2)):
        language = table[number(table, 12 + 8 * unit):]
        for i in range(number(language, 0, 2)):
            chain = language[number(language, 12 + 8 * i):]
            playback = number(chain, 0xE8, 2)
            for c in range(chain[3]):
                cell = playback + 24 * c
                yield number(chain, cell + 8), number(chain, cell + 20)


def menu_sets(files, read):
    """Yield (label, menu video name, cells) for the main menu and each title set."""
    sets = [("VIDEO_TS.IFO", "VIDEO_TS.VOB", 0xC8, "main")]
    sets += [(f"VTS_{n:02}_0.IFO", f"VTS_{n:02}_0.VOB", 0xD0, f"title{n:02}")
             for n in range(1, 100)]
    for ifo, video, pointer, label in sets:
        if ifo in files and video in files:
            cells = list(dict.fromkeys(menu_cells(read(ifo), pointer)))
            if cells:
                yield label, video, cells


def find_ffmpeg():
    pattern = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet",
                           "Packages", "*FFmpeg*", "*", "bin", "ffmpeg.exe")
    found = shutil.which("ffmpeg") or next(iter(glob.glob(pattern)), None)
    if not found:
        raise SystemExit("ffmpeg not found. Install it with: winget install ffmpeg")
    return found


def save_first_frame(ffmpeg, clip, png):
    """Write the clip's first frame at its display shape. Return an error or None."""
    result = subprocess.run(
        [ffmpeg, "-v", "error", "-i", clip, "-map", "0:v:0", "-frames:v", "1",
         "-vf", "scale=trunc(iw*sar/2)*2:ih,setsar=1", png],
        capture_output=True, text=True, errors="replace")
    return None if os.path.exists(png) else result.stderr.strip()[:200]


def file_digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).digest()


def numbered_name(label, page, total):
    """Zero-padded so that sorting by name gives page order."""
    return f"{label}_menu_{page:0{max(2, len(str(total)))}}.png"


def extract_menus(source, out):
    """Save every distinct menu page into out. Return (saved, failed)."""
    ffmpeg = find_ffmpeg()
    files, read = open_disc(source)
    os.makedirs(out, exist_ok=True)
    seen, saved, failed = set(), 0, 0
    with tempfile.TemporaryDirectory() as tmp:
        clip, frame = os.path.join(tmp, "cell.vob"), os.path.join(tmp, "frame.png")
        for label, video, cells in menu_sets(files, read):
            page = 0
            for first, last in cells:
                with open(clip, "wb") as f:
                    f.write(read(video, first * SECTOR, (last - first + 1) * SECTOR))
                if os.path.exists(frame):
                    os.remove(frame)
                error = save_first_frame(ffmpeg, clip, frame)
                if error is not None:
                    failed += 1
                    print(f"FAILED {label} cell at sector {first}: {error}")
                    continue
                digest = file_digest(frame)
                if digest in seen:
                    continue
                seen.add(digest)
                page += 1
                saved += 1
                target = os.path.join(out, numbered_name(label, page, len(cells)))
                shutil.copyfile(frame, target)
                print(target)
    return saved, failed
