"""Archive home-video DVDs.

Usage: python -I dvd.py <command> [options]

  info                  show the loaded disc and where it would be saved
  iso                   image the disc
  mkv                   save every title from the disc (not from the ISO)
  menus [SOURCE OUT]    save menu images, from the disc's ISO by default
  dates FOLDER          date and name a disc folder's MKVs from its ISO, no disc needed
  all                   iso, then mkv, then menus

Options: --root FOLDER (required unless paths are given), --drive N, --name NAME

Layout:  <root>/<disc name>/makemkv/<disc name>.iso and *.mkv
         <root>/<disc name>/makemkv/dvd_menus/*.png
Finished steps are skipped on a rerun. Nothing existing is overwritten.
"""
import argparse
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python -I leaves the script's folder off the path

import makemkv  # noqa: E402
from dates import stamp_mkvs  # noqa: E402
from disc import info_files, title_count  # noqa: E402
from menus import extract_menus, find_ffmpeg  # noqa: E402


@dataclass
class Disc:
    drive: int
    device: str
    name: str
    folder: Path

    @property
    def makemkv_dir(self):
        return self.folder / "makemkv"

    @property
    def iso(self):
        return self.makemkv_dir / f"{self.name}.iso"

    @property
    def menu_dir(self):
        return self.makemkv_dir / "dvd_menus"


def check_name(name):
    if not name or name in (".", "..") or any(c in '<>:"/\\|?*' for c in name):
        raise SystemExit(f"Disc name {name!r} cannot be a folder name. Pass --name.")
    return name


def choose_disc(found, wanted):
    matches = [d for d in found if wanted is None or d[0] == wanted]
    if not matches:
        raise SystemExit("No DVD-Video disc found. Load one and wait for the drive.")
    if len(matches) > 1:
        raise SystemExit(f"More than one disc loaded {matches}. Choose with --drive.")
    return matches[0]


def current_disc(args):
    drive, label, device = choose_disc(makemkv.loaded_discs(), args.drive)
    name = check_name((args.name or label).strip())
    disc = Disc(drive, device, name, args.root.resolve() / name)
    if disc.iso.exists() and info_files(str(disc.iso)) != info_files(device + "\\"):
        raise SystemExit(f"{disc.iso} is from a DIFFERENT disc with the same name. "
                         "Rerun with --name.")
    return disc


def fresh_folder(path):
    """An empty folder for unfinished output, so finished files are always complete."""
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    return path


def make_iso(disc):
    if disc.iso.exists():
        print("ISO: already there, matches this disc.")
        return
    print("ISO: creating...", flush=True)
    partial = fresh_folder(disc.makemkv_dir / "partial")
    temp = partial / disc.iso.name
    if not makemkv.backup_iso(disc.drive, temp):
        raise SystemExit(f"ISO creation FAILED. Unfinished output is in {partial}")
    temp.rename(disc.iso)
    partial.rmdir()


def make_mkvs(disc):
    titles = title_count(disc.device + "\\")
    existing = list(disc.makemkv_dir.glob("*.mkv"))
    if existing:
        print("MKV: files already there, not extracting again.")
    else:
        print(f"MKV: extracting {titles} titles from the disc...", flush=True)
        partial = fresh_folder(disc.makemkv_dir / "partial")
        ok = makemkv.extract_titles(disc.drive, partial)
        made = list(partial.iterdir())
        if not ok or len(made) < titles:
            raise SystemExit(f"MKV extraction INCOMPLETE: {len(made)} of {titles}, "
                             f"in {partial}")
        for f in made:
            f.rename(disc.makemkv_dir / f.name)
        partial.rmdir()
        existing = made
    if len(existing) < titles:
        raise SystemExit(f"MKV: {len(existing)} files for {titles} titles. "
                         "SOME ARE MISSING.")
    print(f"MKV: {len(existing)} files for {titles} titles on the disc.")


def make_menus(source, out):
    out = Path(out)
    if out.is_dir() and any(out.iterdir()):
        print(f"Menus: {out} is not empty, leaving it as it is.")
        return
    print("Menus: extracting...", flush=True)
    partial = fresh_folder(out.parent / "partial_menus")
    saved, failed = extract_menus(str(source), str(partial))
    if failed or not saved:
        raise SystemExit(f"Menus FAILED: {saved} saved, {failed} failed, in {partial}")
    if out.exists():
        out.rmdir()
    partial.rename(out)
    print(f"Menus: {saved} images in {out}")


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["info", "iso", "mkv", "menus", "dates", "all"])
    parser.add_argument("paths", nargs="*", help="menus: SOURCE OUT; dates: FOLDER")
    parser.add_argument("--root", type=Path,
                        help="where disc folders go; required unless paths are given")
    parser.add_argument("--drive", type=int)
    parser.add_argument("--name", help="only for a disc with no usable name")
    args = parser.parse_args(argv)
    wanted = {"menus": (0, 2), "dates": (1,)}.get(args.command, (0,))
    if len(args.paths) not in wanted:
        parser.error("'menus' takes SOURCE OUT or nothing, 'dates' takes FOLDER")
    if not args.paths and args.root is None:
        parser.error("--root is required")
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.command == "dates":
        folder = Path(args.paths[0]).resolve()
        makemkv_dir = folder / "makemkv"
        iso = makemkv_dir / f"{folder.name}.iso"
        if not iso.exists():
            raise SystemExit(f"No ISO at {iso}.")
        if not stamp_mkvs(makemkv_dir, iso):
            raise SystemExit(1)
        return
    if args.paths:
        make_menus(*args.paths)
        return
    if args.command == "all":  # fail now, not after minutes of copying
        makemkv.find_exe()
        find_ffmpeg()
    disc = current_disc(args)
    print(f"Disc {disc.name} in {disc.device} -> {disc.folder}", flush=True)
    if args.command in ("iso", "all"):
        make_iso(disc)
    if args.command in ("mkv", "all"):
        make_mkvs(disc)
        if disc.iso.exists():
            stamp_mkvs(disc.makemkv_dir, disc.iso)
        else:
            print("Dates: NOT SET, they are read from the ISO. Run 'iso', then 'mkv'.")
    if args.command in ("menus", "all"):
        if not disc.iso.exists():
            raise SystemExit("No ISO yet. Run 'iso' first.")
        make_menus(disc.iso, disc.menu_dir)


if __name__ == "__main__":
    main()
