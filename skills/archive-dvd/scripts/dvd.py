"""Archive home-video DVDs.

Usage: python -I dvd.py <command> [options]

  info                  show the loaded disc and where it would be saved
  iso                   image the disc
  mkv [FOLDER]          save every title from the disc's ISO, or from the disc if it
                        has none. With a disc folder, no disc is needed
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
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python -I leaves the script's folder off the path

import makemkv  # noqa: E402
from dates import stamp_mkvs  # noqa: E402
from disc import info_files, title_count  # noqa: E402
from menus import extract_menus, find_ffmpeg  # noqa: E402

COMMANDS = ["info", "iso", "mkv", "menus", "dates", "all"]


@dataclass
class Disc:
    drive: int | None  # None when working from a saved ISO alone
    device: str
    name: str
    folder: Path

    @property
    def source(self) -> Path:
        return makemkv.device_root(self.device)

    @property
    def makemkv_dir(self) -> Path:
        return self.folder / "makemkv"

    @property
    def iso(self) -> Path:
        return self.makemkv_dir / f"{self.name}.iso"

    @property
    def video(self) -> Path:
        """Where to read the video: the ISO if there is one, as discs can fail."""
        return self.iso if self.iso.exists() else self.source

    @property
    def menu_dir(self) -> Path:
        return self.makemkv_dir / "dvd_menus"


def check_name(name: str) -> str:
    if not name or name in (".", "..") or any(c in '<>:"/\\|?*' for c in name):
        raise SystemExit(f"Disc name {name!r} cannot be a folder name. Pass --name.")
    return name


def choose_disc(
    found: list[makemkv.LoadedDisc], wanted: int | None
) -> makemkv.LoadedDisc:
    matches = [disc for disc in found if wanted is None or disc.drive == wanted]
    if not matches:
        raise SystemExit("No DVD-Video disc found. Load one and wait for the drive.")
    if len(matches) > 1:
        raise SystemExit(f"More than one disc loaded {matches}. Choose with --drive.")
    return matches[0]


def current_disc(args: argparse.Namespace) -> Disc:
    loaded = choose_disc(makemkv.loaded_discs(), args.drive)
    name = check_name((args.name or loaded.name).strip())
    disc = Disc(loaded.drive, loaded.device, name, args.root.resolve() / name)
    if disc.iso.exists() and info_files(disc.iso) != info_files(disc.source):
        raise SystemExit(f"{disc.iso} is from a DIFFERENT disc with the same name. "
                         "Rerun with --name.")
    return disc


def fresh_folder(path: Path) -> Path:
    """An empty folder for unfinished output, so finished files are always complete."""
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)
    return path


def make_iso(disc: Disc) -> None:
    if disc.iso.exists():
        print("ISO: already there, matches this disc.")
        return
    print("ISO: creating...", flush=True)
    partial = fresh_folder(disc.makemkv_dir / "partial")
    unfinished = partial / disc.iso.name
    if not makemkv.backup_iso(disc.drive, unfinished):
        raise SystemExit(f"ISO creation FAILED. Unfinished output is in {partial}")
    unfinished.rename(disc.iso)
    partial.rmdir()


def extract_mkvs(disc: Disc, titles: int) -> None:
    source = f"iso:{disc.iso}" if disc.iso.exists() else f"disc:{disc.drive}"
    print(f"MKV: extracting {titles} titles from {source}...", flush=True)
    partial = fresh_folder(disc.makemkv_dir / "partial")
    succeeded = makemkv.extract_titles(source, partial)
    made = list(partial.iterdir())
    if not succeeded or len(made) < titles:
        raise SystemExit(f"MKV extraction INCOMPLETE: {len(made)} of {titles}, "
                         f"in {partial}")
    for path in made:
        path.rename(disc.makemkv_dir / path.name)
    partial.rmdir()


def make_mkvs(disc: Disc) -> None:
    titles = title_count(disc.video)
    if any(disc.makemkv_dir.glob("*.mkv")):
        print("MKV: files already there, not extracting again.")
    else:
        extract_mkvs(disc, titles)
    count = len(list(disc.makemkv_dir.glob("*.mkv")))
    if count < titles:
        raise SystemExit(f"MKV: {count} files for {titles} titles. SOME ARE MISSING.")
    print(f"MKV: {count} files for {titles} titles on the disc.")


def make_menus(source: Path, out: Path) -> None:
    if out.is_dir() and any(out.iterdir()):
        print(f"Menus: {out} is not empty, leaving it as it is.")
        return
    print("Menus: extracting...", flush=True)
    partial = fresh_folder(out.parent / "partial_menus")
    saved, failed = extract_menus(source, partial)
    if failed or not saved:
        raise SystemExit(f"Menus FAILED: {saved} saved, {failed} failed, in {partial}")
    if out.exists():
        out.rmdir()
    partial.rename(out)
    print(f"Menus: {saved} images in {out}")


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("paths", nargs="*", type=Path,
                        help="menus: SOURCE OUT; dates and mkv: FOLDER")
    parser.add_argument("--root", type=Path,
                        help="where disc folders go; required unless paths are given")
    parser.add_argument("--drive", type=int)
    parser.add_argument("--name", help="only for a disc with no usable name")
    args = parser.parse_args(argv)
    wanted = {"menus": (0, 2), "mkv": (0, 1), "dates": (1,)}.get(args.command, (0,))
    if len(args.paths) not in wanted:
        parser.error("'menus' takes SOURCE OUT or nothing, 'mkv' takes FOLDER or "
                     "nothing, 'dates' takes FOLDER")
    if not args.paths and args.root is None:
        parser.error("--root is required")
    return args


def saved_disc(folder: Path) -> Disc:
    folder = folder.resolve()
    disc = Disc(None, "", folder.name, folder)
    if not disc.iso.exists():
        raise SystemExit(f"No ISO at {disc.iso}.")
    return disc


def date_folder(folder: Path) -> None:
    disc = saved_disc(folder)
    if not stamp_mkvs(disc.makemkv_dir, disc.iso):
        raise SystemExit(1)


def make_dated_mkvs(disc: Disc) -> None:
    make_mkvs(disc)
    if disc.iso.exists():
        stamp_mkvs(disc.makemkv_dir, disc.iso)
    else:
        print("Dates: NOT SET, they are read from the ISO. Run 'iso', then 'mkv'.")


def make_disc_menus(disc: Disc) -> None:
    if not disc.iso.exists():
        raise SystemExit("No ISO yet. Run 'iso' first.")
    make_menus(disc.iso, disc.menu_dir)


def archive(args: argparse.Namespace) -> None:
    """Run the commands that work on the loaded disc."""
    if args.command == "all":  # fail now, not after minutes of copying
        makemkv.find_exe()
        find_ffmpeg()
    disc = current_disc(args)
    print(f"Disc {disc.name} in {disc.device} -> {disc.folder}", flush=True)
    if args.command in ("iso", "all"):
        make_iso(disc)
    if args.command in ("mkv", "all"):
        make_dated_mkvs(disc)
    if args.command in ("menus", "all"):
        make_disc_menus(disc)


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    if args.command == "dates":
        date_folder(args.paths[0])
    elif args.command == "mkv" and args.paths:
        make_dated_mkvs(saved_disc(args.paths[0]))
    elif args.paths:
        make_menus(*args.paths)
    else:
        archive(args)


if __name__ == "__main__":
    main()
