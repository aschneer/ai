---
name: recover-disc
description: Use when files on a data CD or DVD will not copy, copy at zero speed, or give read errors, or when a scratched, old or failing data disc needs to be imaged, including continuing an earlier recovery. Not for healthy video DVDs. Currently supported on Windows only.
---

# Recover Disc

Copies a damaged data disc into an ISO over many short runs. A map beside the ISO records
what happened to every sector, so each run adds to the last and nothing is read twice
without reason. It only ever reads from the disc.

## How it works, and why

**Good data first, gaps later.** One bad spot can hold the drive for minutes, while healthy
areas read at megabytes per second. So the *fast pass* tries every sector once and never
repeats a failure. Only when nothing is untried does the *retry pass* go back to failures,
giving each one turn before any gets another.

**Short runs, many times.** Runs stop after 5 minutes by default. Each one ends with a
result to look at, and a chance to clean the disc, change drives or stop. Stopping costs
nothing: progress is written as it is read.

**Jump away from trouble.** Damage comes in patches, so the neighbours of a bad sector are
probably bad too. Sectors are read in order until a read fails or takes over 10 seconds.
Then the next read starts in the *middle* of the largest unread stretch, far from the
patch. Repeating this closes in on the edges of the damage last.

**A stuck read cannot be cancelled.** The drive keeps trying whatever the program does, and
later reads wait behind it. Avoiding bad spots is therefore the only real way to save time.
If a read is still stuck 30 seconds after the time limit, the run exits. That block already
counts as failed, so the next run goes elsewhere.

**Retry in groups of 16 on a DVD.** A DVD stores sectors in aligned groups of 16 that share
one error correction code, so the drive must decode a whole group to return any of it.
Retrying the 16 one by one would repeat the same slow failure up to 16 times and learn
nothing new. CDs correct each sector separately, so use `--block 1` for those.

**Failed does not mean lost.** Failures can be temporary: spots that hang one day may read at
full speed after the disc is cleaned or reinserted, or on another drive. Try those before
any long run. Drives differ in both directions, so another one may do better, do worse, or
not recognise the disc at all. Any drive can continue the same image.

**Estimate before a long run.** Failed sectors ÷ 16 × the seconds one failure takes (shown
in the log) is roughly the worst case for a retry round. For example, at 160 seconds each,
1,600 failed sectors take about 4.5 hours.

*Example, one damaged DVD on two USB drives:* an Optiarc drive took about 160 seconds to
give up on each bad spot, then read the same spots instantly in a later run. A Sony drive
that worked with other discs never recognised this one.

## Commands

```
python -I "<this skill's folder>/scripts/recover.py" <command>
```

Give full paths for both the script and the ISO, so it works from any folder.

| Command | Does |
|---|---|
| `run DRIVE IMAGE` | The usual one: fast pass, then retries if time is left |
| `fast DRIVE IMAGE` | Untried sectors only |
| `retry DRIVE IMAGE` | Failed sectors only |
| `status IMAGE` | Progress, no disc needed |
| `check IMAGE` | Which files have gaps, and how much is missing. No disc needed |
| `info DRIVE` | Whether there is a disc, and its size |
| `probe DRIVE SECTOR [COUNT]` | Times one read |

`run`, `fast` and `retry` take `--minutes N` (default 5).

## Steps

1. Use the ISO path or folder the user gives. If they name an existing ISO, continue it. If
   they give only a folder, use `<folder>/<disc name>/recovery/<disc name>.iso`. If they give
   neither, use the folder Claude was opened in. If an ISO is already at that path, continue it.
2. Start `run` in the background. Nothing else may use that drive meanwhile, including
   Explorer copies or a second run.
3. Report the `Start` and `End` lines, and any failures. Then choose:

| What you see | What to do |
|---|---|
| Good progress | Run again |
| Little progress, sectors still untried | Run again: it starts somewhere else |
| Nothing untried, some failed | `check`, to see whether the gaps matter |
| Gaps that matter | Clean and reinsert the disc, then `retry`. If that gains nothing, try any other drive with the *same image* |
| Several retry runs with no gain | Estimate the time, then offer a long one, such as `--minutes 600` |
| Exit code 3 | The drive was stuck at the time limit. It may need a few minutes, or an eject, before the next run |
| `No readable disc` or `Cannot open drive` | Ask the user to check the disc and drive |

Long runs are the user's choice: ask before going over 5 minutes.

## Good to know

- The ISO is full size from the start, holding filler where nothing has been read. Judge
  progress by `status`, never by file size.
- Stopping a run early is safe, but its Python process can keep hold of the drive until a
  stuck read ends, which may take minutes. Check that it has gone before starting another run
  or telling the user the drive is free.
- Keep the `.map` file with the ISO. Without it the recovery cannot continue.
- Before adding to an image, sectors read earlier are compared with the disc, so two discs
  are never mixed.

## Changing the code

| File in `scripts/` | Holds |
|---|---|
| `sector_map.py` | Sector states and the choice of where to read next. No disc, no files |
| `sweep.py` | The fast and retry passes |
| `disc_image.py` | The ISO and its map |
| `disc_drive.py` | Windows drive access, the only hardware code |
| `files.py` | Mounting an image and checking its files |
| `recover.py` | The commands |

Run the tests from this skill's folder:

```
python -m unittest discover -s tests
```

They test logic only: the drive, the clock and the Windows calls are all fakes, so no disc or
drive is ever needed. Keep it that way. After changing `disc_drive.py`, also try `info` and a
short `run` into a throwaway image by hand, since a fake cannot prove Windows agrees.
