"""Finding which files in a recovered image have gaps."""
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sector_map import FILLER, SECTOR

MOUNT = """$ErrorActionPreference = 'Stop'
$was = (Get-DiskImage -ImagePath $env:RECOVER_IMAGE).Attached
if (-not $was) { Mount-DiskImage -ImagePath $env:RECOVER_IMAGE | Out-Null }
"$was $((Get-DiskImage -ImagePath $env:RECOVER_IMAGE | Get-Volume).DriveLetter)" """
DISMOUNT = "Dismount-DiskImage -ImagePath $env:RECOVER_IMAGE | Out-Null"


def powershell(script: str, image_path: str | Path) -> list[str]:
    process = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "RECOVER_IMAGE": str(Path(image_path).resolve())},
        capture_output=True, text=True, errors="replace")
    if process.returncode:
        raise OSError("Windows could not mount the image: "
                      f"{process.stderr.strip()[:300]}")
    return process.stdout.split()


@contextmanager
def mounted(image_path: str | Path) -> Iterator[Path]:
    """The image's root folder. Leaves it mounted if it already was."""
    was_mounted, *letter = powershell(MOUNT, image_path)
    try:
        if not letter:
            raise OSError("Windows mounted the image but found no readable "
                          "file system.")
        yield Path(f"{letter[0]}:\\")
    finally:
        if was_mounted == "False":
            powershell(DISMOUNT, image_path)


def missing_fraction(path: Path) -> float:
    """How much of a file is filler, from 0 (complete) to 1."""
    total = missing = 0
    with open(path, "rb") as f:
        while block := f.read(SECTOR):
            total += 1
            missing += block == FILLER[:len(block)]
    return missing / total if total else 0


def scan(folder: Path) -> list[tuple[Path, float]]:
    """[(path, missing fraction)] for every file under folder."""
    paths = sorted(folder.rglob("*"))
    return [(path, missing_fraction(path)) for path in paths if path.is_file()]
