"""Recover a damaged data disc in short runs. Only ever reads from the disc.

Reading (each run stops at --minutes and continues where the last one left off):
  run      fast, then retry if time is left
  fast     try untried sectors once, the easy data first
  retry    give failed sectors one more try each

Looking:
  info     is there a disc, and how big is it?
  probe    time a single read
  status   progress of an image, no disc needed
  check    which files in an image have gaps, no disc needed
"""
import argparse
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # for python -I

from disc_drive import DiscDrive, DiscGone
from disc_image import ImageError, confirm_same_disc, load_states, open_image
from files import mounted, scan
from sector_map import SECTOR, summarize
from sweep import DVD_BLOCK, fast_pass, retry_pass

STUCK = 3  # exit code when a read outlasted the time limit
GRACE_SECONDS = 30


def describe(states):
    s = summarize(states)
    megabytes = s.read * SECTOR / 1e6
    return (f"{s.read / s.total:.2%} read ({megabytes:,.0f} MB) | "
            f"{s.failed:,} sectors failed | {s.untried / s.total:.2%} untried")


def quit_when_stuck(seconds, image_path):
    """A read stuck in the drive cannot be cancelled, only abandoned by exiting."""
    def leave():
        print("Time is up and the drive is still stuck on a read. Stopping.")
        try:
            print(describe(load_states(image_path)), flush=True)
        finally:
            os._exit(STUCK)
    timer = threading.Timer(seconds, leave)
    timer.daemon = True
    timer.start()


def report_progress(image, stopped, every=30):
    while not stopped.wait(every):
        print(describe(image.states), flush=True)


def read_disc(args):
    seconds = args.minutes * 60
    deadline = time.monotonic() + seconds
    quit_when_stuck(seconds + GRACE_SECONDS, args.image)
    print(f"Opening {args.drive}")
    drive = DiscDrive(args.drive)
    with open_image(args.image, drive.sectors) as image:
        confirm_same_disc(image, drive)
        print(f"Start: {describe(image.states)}")
        stopped = threading.Event()
        reporter = threading.Thread(target=report_progress, args=(image, stopped))
        reporter.start()
        try:
            finished = True
            if args.command in ("fast", "run"):
                finished = fast_pass(drive, image, deadline)
            if finished and args.command in ("retry", "run"):
                finished = retry_pass(drive, image, deadline, args.block)
            print("Pass finished." if finished else "Time limit reached.")
        finally:
            stopped.set()
            reporter.join()
            print(f"End:   {describe(image.states)}")


def show_info(args):
    drive = DiscDrive(args.drive)
    print(f"{drive.letter}: {drive.sectors} sectors, {drive.sectors * SECTOR / 1e6:,.0f} MB")


def probe(args):
    quit_when_stuck(args.minutes * 60, None)
    drive = DiscDrive(args.drive)
    began = time.monotonic()
    try:
        drive.read(args.sector, args.count)
        result = "read"
    except OSError as error:
        result = f"FAILED ({error})"
    print(f"sector {args.sector}: {result} in {time.monotonic() - began:.1f}s")


def show_status(args):
    print(describe(load_states(args.image)))


def check(args):
    with mounted(args.image) as root:
        results = scan(root)
        damaged = [(path, missing) for path, missing in results if missing]
        for path, missing in damaged:
            print(f"{missing:8.3%} missing  {path.relative_to(root)}")
    print(f"{len(results) - len(damaged)} of {len(results)} files complete.")


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name, action, *positionals):
        sub = commands.add_parser(name)
        sub.set_defaults(action=action)
        for positional in positionals:
            sub.add_argument(positional)
        return sub

    for name in ("run", "fast", "retry"):
        sub = command(name, read_disc, "drive", "image")
        sub.add_argument("--minutes", type=float, default=5)
        sub.add_argument("--block", type=int, default=DVD_BLOCK,
                         help="sectors per retry: 16 for a DVD, 1 for a CD")
    command("info", show_info, "drive")
    sub = command("probe", probe, "drive")
    sub.add_argument("sector", type=int)
    sub.add_argument("count", type=int, nargs="?", default=1)
    sub.add_argument("--minutes", type=float, default=5)
    command("status", show_status, "image")
    command("check", check, "image")
    return parser.parse_args(argv)


def main(argv=None):
    sys.stdout.reconfigure(line_buffering=True)  # so a background log is up to date
    args = parse_args(argv)
    try:
        args.action(args)
    except (DiscGone, ImageError, OSError) as error:
        raise SystemExit(f"STOPPED: {error}")


if __name__ == "__main__":
    main()
