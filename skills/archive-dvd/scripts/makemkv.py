"""Drive MakeMKV's command-line tool."""
import csv
import os
import shutil
import subprocess


def find_exe():
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        exe = os.path.join(base or "", "MakeMKV", "makemkvcon64.exe")
        if os.path.isfile(exe):
            return exe
    found = shutil.which("makemkvcon64")
    if not found:
        raise SystemExit("MakeMKV is not installed.")
    return found


def run(*args):
    """Run makemkvcon, echo its messages, and return (exit code, output lines)."""
    lines = []
    with subprocess.Popen([find_exe(), "-r", *args], stdout=subprocess.PIPE,
                          text=True, encoding="utf-8", errors="replace") as process:
        for line in process.stdout:
            lines.append(line.rstrip("\n"))
            if line.startswith("MSG:"):
                print("  " + next(csv.reader([line[4:]]))[3], flush=True)
    return process.returncode, lines


def loaded_discs():
    """Return [(drive number, disc name, device)] for drives holding a DVD-Video."""
    out = subprocess.run([find_exe(), "-r", "info", "disc:9999"], capture_output=True,
                         text=True, encoding="utf-8", errors="replace").stdout
    discs = []
    for line in out.splitlines():
        if line.startswith("DRV:"):
            fields = next(csv.reader([line[4:]]))
            index, name, device = int(fields[0]), fields[5], fields[6]
            if device and os.path.isdir(device + "\\VIDEO_TS"):
                discs.append((index, name, device))
    return discs


def backup_iso(drive, target):
    """Image the disc. The target must end in .iso. Return True on success."""
    code, lines = run("backup", "--decrypt", f"disc:{drive}", str(target))
    return (code == 0 and os.path.isfile(target)
            and any(line.startswith("MSG:5070,") for line in lines))


def extract_titles(drive, folder):
    """Save every title of the disc as MKV. Return True if MakeMKV reported no error."""
    # Minimum length 0: the default of 120 seconds silently drops short clips.
    code, _ = run("--minlength=0", "mkv", f"disc:{drive}", "all", str(folder))
    return code == 0
