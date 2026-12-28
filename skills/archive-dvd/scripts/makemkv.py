"""Drive MakeMKV's command-line tool."""
import csv
import os
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple

BACKUP_DONE = "MSG:5070,"
NO_SUCH_DISC = "disc:9999"  # makes MakeMKV list the drives without opening a disc


class LoadedDisc(NamedTuple):
    drive: int
    name: str
    device: str  # such as "E:"


def device_root(device: str) -> Path:
    """The disc's top folder. Without the backslash, E: means a current folder on it."""
    return Path(f"{device}\\")


def find_exe() -> str:
    for variable in ("ProgramFiles(x86)", "ProgramFiles"):
        exe = Path(os.environ.get(variable, ""), "MakeMKV", "makemkvcon64.exe")
        if exe.is_file():
            return str(exe)
    found = shutil.which("makemkvcon64")
    if not found:
        raise SystemExit("MakeMKV is not installed.")
    return found


def run(*args: str) -> tuple[int, list[str]]:
    """Run makemkvcon, echo its messages, and return (exit code, output lines)."""
    lines = []
    with subprocess.Popen([find_exe(), "-r", *args], stdout=subprocess.PIPE,
                          text=True, encoding="utf-8", errors="replace") as process:
        for line in process.stdout:
            lines.append(line.rstrip("\n"))
            if line.startswith("MSG:"):
                print("  " + next(csv.reader([line[4:]]))[3], flush=True)
    return process.returncode, lines


def loaded_discs() -> list[LoadedDisc]:
    """The drives holding a DVD-Video."""
    listing = subprocess.run([find_exe(), "-r", "info", NO_SUCH_DISC],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace").stdout
    discs = []
    for line in listing.splitlines():
        if not line.startswith("DRV:"):
            continue
        fields = next(csv.reader([line[4:]]))
        disc = LoadedDisc(int(fields[0]), fields[5], fields[6])
        if disc.device and (device_root(disc.device) / "VIDEO_TS").is_dir():
            discs.append(disc)
    return discs


def backup_iso(drive: int, target: Path) -> bool:
    """Image the disc. The target must end in .iso. Return True on success."""
    code, lines = run("backup", "--decrypt", f"disc:{drive}", str(target))
    was_confirmed = any(line.startswith(BACKUP_DONE) for line in lines)
    return code == 0 and target.is_file() and was_confirmed


def extract_titles(source: str, folder: Path) -> bool:
    """Save every title as MKV. Return True if MakeMKV reported no error.

    The source is "iso:PATH" or "disc:DRIVE".
    """
    # Minimum length 0: the default of 120 seconds silently drops short clips.
    code, _ = run("--minlength=0", "mkv", source, "all", str(folder))
    return code == 0
