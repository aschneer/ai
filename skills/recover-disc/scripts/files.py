"""Finding which files in a recovered image have gaps."""
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

from sector_map import FILLER, SECTOR

MOUNT = """$ErrorActionPreference = 'Stop'
$was = (Get-DiskImage -ImagePath $env:RECOVER_IMAGE).Attached
if (-not $was) { Mount-DiskImage -ImagePath $env:RECOVER_IMAGE | Out-Null }
"$was $((Get-DiskImage -ImagePath $env:RECOVER_IMAGE | Get-Volume).DriveLetter)" """
DISMOUNT = "Dismount-DiskImage -ImagePath $env:RECOVER_IMAGE | Out-Null"


def powershell(script, image_path):
    done = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "RECOVER_IMAGE": str(Path(image_path).resolve())},
        capture_output=True, text=True, errors="replace")
    if done.returncode:
        raise OSError(f"Windows could not mount the image: {done.stderr.strip()[:300]}")
    return done.stdout.split()


@contextmanager
def mounted(image_path):
    """The image's root folder. Leaves it mounted if it already was."""
    was_mounted, *letter = powershell(MOUNT, image_path)
    try:
        if not letter:
            raise OSError("Windows mounted the image but found no readable file system.")
        yield Path(f"{letter[0]}:\\")
    finally:
        if was_mounted == "False":
            powershell(DISMOUNT, image_path)


def missing_fraction(path):
    """How much of a file is filler, from 0 (complete) to 1."""
    total = missing = 0
    with open(path, "rb") as f:
        while block := f.read(SECTOR):
            total += 1
            missing += block == FILLER[:len(block)]
    return missing / total if total else 0


def scan(folder):
    """[(path, missing fraction)] for every file under folder."""
    return [(p, missing_fraction(p)) for p in sorted(Path(folder).rglob("*")) if p.is_file()]
