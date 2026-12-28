---
name: recover-disc
description: Use when files on a data CD or DVD will not copy, copy at zero speed, or give read errors, or when a scratched, old or failing data disc needs to be imaged, including continuing an earlier recovery. Also use when a recorded disc, including a home-video DVD, shows up as empty, blank or without files. Not for healthy video DVDs. Currently supported on Windows only.
---

# Recover Disc

Copies a damaged data disc into an ISO over many short runs. A map beside the ISO records
what happened to every sector, so each run adds to the last and nothing is read twice
without reason. It only ever reads from the disc.

## How it works, and why

**Good data first, gaps later.** Left alone, a drive can spend minutes on one bad spot, while
healthy areas read at megabytes per second. So the *fast pass* tries every sector once and
never repeats a failure. Only when nothing is untried does the *retry pass* go back to
failures, giving each one turn before any gets another.

**Short timeouts first, longer ones later.** Every read is cut off after `--timeout` seconds.
The first pass uses a timeout just long enough for any good sector, so it collects all the
easy data and wastes almost nothing on damage. Each later round allows more time, so the
sectors that need little extra come back before any time goes to the hopeless ones. A sector
cut off too early is not lost: it is marked failed, and gets a longer turn in a later round.

**Short runs, many times.** Runs stop after 5 minutes by default. Each one ends with a
result to look at, and a chance to clean the disc, change drives or stop. Stopping costs
nothing: progress is written as it is read.

**Jump away from trouble.** Damage comes in patches, so the neighbours of a bad sector are
probably bad too. Sectors are read in order until a read fails or takes over 10 seconds.
Then the next read starts in the *middle* of the largest unread stretch, far from the
patch. Repeating this closes in on the edges of the damage last.

**The timeout is Windows', not the drive's.** Reads are sent directly to the drive as SCSI
commands, which Windows ends on time, in whole seconds. An ordinary read cannot be cancelled.
If a drive hangs anyway, the run exits about 30 seconds after its last read was due to end.
That block already counts as failed, so the next run goes elsewhere.

**Retry in groups of 16 on a DVD.** A DVD stores sectors in aligned groups of 16 that share
one error correction code, so the drive must decode a whole group to return any of it.
Retrying the 16 one by one would repeat the same slow failure up to 16 times and learn
nothing new. CDs correct each sector separately, so use `--block 1` for those.

**Failed does not mean lost.** Failures can be temporary: spots that hang one day may read at
full speed after the disc is cleaned or reinserted, or on another drive. Try those before
any long run. Drives differ in both directions, so another one may do better, do worse, or
not recognise the disc at all. Any drive can continue the same image.

**Estimate before a long run.** Failed sectors ÷ 16 × the timeout is roughly the worst case for
a retry round. For example, 1,600 failed sectors take about 8 minutes at 5 seconds, 17 at 10
and 50 at 30.

*Example, one damaged DVD on two USB drives:* on an Optiarc drive, ordinary Windows reads took
about 160 seconds to fail at each bad spot, then read the same spots instantly in a later run.
A Sony drive that worked with other discs never recognised this one, though too little USB power
may have been the reason.

*Example, timeouts:* on another DVD, good reads after a long jump took 0.5 to 0.7 seconds. Bad
spots that had held the drive for 163 seconds were cut off at 5, and the next good read was
normal. With a 25-second timeout, the drive gave up by itself after 7: the 163 seconds were
probably Windows trying again and again. There, no timeout above 10 could help.

## Commands

```
python -I "<this skill's folder>/scripts/recover.py" <command>
```

Give full paths for both the script and the ISO, so it works from any folder.

**From WSL**, run it with Windows Python (`python.exe`) and give the ISO as a Windows path
(`C:\...`). Linux Python cannot reach the drive.

| Command | Does |
|---|---|
| `pace DRIVE` | Times good reads across the disc and suggests the first timeout |
| `fast DRIVE IMAGE` | Untried sectors only |
| `retry DRIVE IMAGE` | Failed sectors only |
| `run DRIVE IMAGE` | `fast`, then `retry` at the *same* timeout. Only for light damage |
| `status IMAGE` | Progress, no disc needed |
| `check IMAGE` | Which files have gaps, and how much is missing. No disc needed |
| `info DRIVE` | Whether there is a disc, and its size |
| `probe DRIVE SECTOR [COUNT]` | Times one read |
| `tracks DRIVE [FOLDER]` | Whether the disc was finalized, and its tracks. With a folder, copies each recorded track to `track_NN.bin` there |

`run`, `fast` and `retry` take `--minutes N` (default 5), the length of the whole run. They,
`probe`, `pace` and `tracks` take `--timeout N` (default 5), the whole seconds allowed for one read.

## Steps

1. Use the ISO path or folder the user gives. If they name an existing ISO, continue it. If
   they give only a folder, use `<folder>/<disc name>/recovery/<disc name>.iso`. If they give
   neither, use the folder Claude was opened in. If an ISO is already at that path, continue it.
2. Follow the timeout ladder below. Start each run in the background. Nothing else may use that
   drive meanwhile, including Explorer copies or a second run.
   After any change of disc, drive or cable, make the first run `--minutes 1`. Go longer only if
   it gains data.
3. After each run, report the `Start` and `End` lines, the timeout, and any failures. Then
   choose:

| What you see | What to do |
|---|---|
| `Time limit reached` | Same command and timeout again: the step is not finished |
| `Pass finished` | `check`, to see whether the gaps matter. If they do, next step of the ladder |
| Nearly every read fails | Stop, and `probe` a sector the image already has, with `--timeout 10`. If that fails too, suspect the drive: see *Drive trouble*. If it reads, the timeout may be too short, or this area is badly damaged |
| Two steps in a row gain nothing | Clean and reinsert the disc, then `retry` at 5 seconds. If that gains nothing, try any other drive with the *same image* |
| Exit code 3 | The drive hung. It may need a few minutes, or an eject, before the next run |
| `info` says 1 sector, or Windows shows no files | See "Discs that look empty" |
| `No readable disc` or `Cannot open drive` | See *Drive trouble* |
| `Windows refused a direct command` | Not damage, and nothing was marked failed. Another program may be using the drive |

### Drive trouble

Suspect the drive before the disc if it drops off Windows, does not recognise a disc, or fails
on sectors it read before. Too little USB power can cause all of these, mostly while a disc
spins up. Ask the user to try, in order:

1. Plug the drive straight into the computer, not a hub. If it has a second USB plug for power,
   connect that too, to a wall charger if possible.
2. Reinsert the disc, and wait for the drive to settle.
3. Try another drive with the *same image*.

### The timeout ladder

| Step | Command | Timeout |
|---|---|---|
| 1 | `pace` | |
| 2 | `fast` until `Pass finished` | What `pace` suggests, usually 1 or 2 |
| 3 | `retry` until `Pass finished` | 5 |
| 4 | `retry` until `Pass finished` | 10 |
| 5 | `retry` until `Pass finished` | 30 |
| 6 | `retry` until `Pass finished` | 180, which lets most drives give up by themselves |

- **Do not raise the timeout while sectors are untried**, unless nearly every read fails. All
  the easy data comes first.
- **Finish a round before raising the timeout**, so every failed sector gets its turn at the
  cheap one. If a round is cut short, sectors already tried in it wait for the next round.
- Stop climbing as soon as `check` shows no gaps that matter.
- **If failures end well before the timeout, the drive has given up by itself.** The log shows
  the seconds each one took. More time cannot help, so skip the longer steps: clean the disc or
  change drives instead.
- Continuing an earlier recovery: use `status`. If anything is untried, start at step 1. If
  not, and the last timeout is unknown, start at step 3.
- After cleaning the disc or changing drives, start again at step 3, since failed spots may now
  read quickly.
- Before step 5 or 6, estimate the time and tell the user.

Long runs are the user's choice: ask before going over 5 minutes.

## Discs that look empty

A disc that seems blank may be **unfinalized**: recorded, but never closed by the recorder.
The recorder leaves room at the start for the menu and file index, and fills it only when
finalizing. Without the index, Windows and MakeMKV see no files, but the recordings further
out are intact.

Signs: no file system or label, a size of 1 sector, reads at sector 0 failing at once with
sense key 5, MakeMKV saying `Failed to open disc`, or a burned area that starts away from
the inner ring. None is proof, so run `tracks DRIVE` before calling a disc blank or bad.

| `tracks` says | Meaning |
|---|---|
| `blank` | Nothing was recorded |
| `not finalized`, with recorded sectors | The data is there: copy it |
| `finalized` | A different problem: use the steps above |

1. Run `tracks DRIVE FOLDER` in the background, with `<disc name>/recovery` as the folder. Ask
   what to call the disc, as it has no name. Existing files are never overwritten.
2. Report the failed sectors. They are left as zeros, and there is no retry pass: for
   another try, clean the disc and copy to a new folder.
3. On a video DVD, each recording is a small track starting `DVDVIDEO-VTS` (its index), then
   a large one starting `00 00 01 BA` (the video). Turn each large one into an MKV in
   `<disc name>/makemkv`, without re-encoding:
   `ffmpeg -fflags +genpts -i track_03.bin -map 0:v -map 0:a -c copy title_01.mkv`
4. Check each MKV's length and look at some frames. `non monotonically increasing dts`
   warnings in a decode check are harmless.
5. Keep the `.bin` files: they are the original data. There are no menus or recording dates
   to extract, so ask the user for the date.

*Example:* a camcorder DVD-R showed 1 sector. Its first 12,272 sectors were reserved and
empty, and two recordings after them (617 MB) copied with no failures.

## Video DVDs

Judge a video DVD by what is missing, not by the percentage: the gaps may be only credits or
menus. `VTS_nn_0.IFO` gives the length and sectors of each clip (cell), and the map shows which
are complete. Tell the user early what is already watchable, and offer to extract it:

- Copy a clip's sectors from the ISO into `ffmpeg -fflags +genpts -f mpeg -i - -c copy`, which
  does not re-encode. Decode the result in full to check it.
- For a partial clip, leave out the unread sectors and put `partial` in its name.

## Good to know

- The ISO is full size from the start, holding filler where nothing has been read. Judge
  progress by `status`, never by file size.
- Stopping a run early is safe, but its Python process can keep hold of the drive until its
  current read ends. Check that it has gone before starting another run or
  telling the user the drive is free.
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
short `fast` into a throwaway image by hand, since a fake cannot prove Windows agrees.
