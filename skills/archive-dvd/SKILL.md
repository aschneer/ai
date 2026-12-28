---
name: archive-dvd
description: Use when a home-video DVD is loaded or mentioned and should be copied, ripped, archived or backed up - making an ISO, extracting MKV clips, or saving DVD menu images, including from an existing ISO or VIDEO_TS folder. Currently supported on Windows only.
---

# Archive DVD

**Currently supported on Windows only.** The scripts do not work as written on Linux: they
cannot find MakeMKV or a loaded disc there. On a system other than Windows, say so before
running anything. **WSL is the exception:** run them with Windows Python (`python.exe`) and give
folders as Windows paths (`C:\...`).

Each disc gets its own folder in the root, named exactly as the disc is. The root is the
folder the user gives, passed as `--root`, or else the folder Claude was opened in:

```
<root>/<disc name>/makemkv/
    <disc name>.iso
    *.mkv              every title, minimum length 0, named by recording time
    dvd_menus/*.png    one image per menu page, made from the ISO
```

Leave anything else in a disc folder (case photos, screenshots, other experiments) as it is.

**Numbering always uses leading zeros** (`01`, `02`, ... `10`), in file names, folder names
and any script change, so that sorting by name gives the right order.

## Commands

```
python -I "<this skill's folder>/scripts/dvd.py" <command> --root "<root>"
```

Give full paths for the script and the root, so it works from any folder. `--root` is required,
except for the commands below that take paths.

**Check the disc first**, with `recover.py pace <DRIVE>` from the `recover-disc` skill. If every
read is good, archive it. If not, use `recover-disc` instead.

| Command | Does |
|---|---|
| `all` | ISO, MKVs and menu images: the usual request |
| `info` | Shows the loaded disc and its folder |
| `iso` | Image only |
| `mkv` | Titles only, from this disc's ISO if there is one |
| `mkv <DISC FOLDER>` | Titles from the ISO in a disc folder, no disc needed |
| `menus` | Menu images from this disc's ISO |
| `dates <DISC FOLDER>` | Recording dates and names onto existing MKVs, from the ISO, no disc needed |
| `menus <SOURCE> <OUT>` | Menu images from any ISO or `VIDEO_TS` folder, no disc needed |

`all`, `iso` and `mkv` take several minutes, so run them in the background. The disc can come
out once the log shows `MKV: extracting ... from iso:`. Rerunning skips finished steps.

**MKVs are extracted from the ISO.** A complete ISO holds the same data as the disc, and
reading the disc a second time is slower and can fail. `mkv` reads the disc only when there is
no ISO: use that only if an ISO cannot be made, even with `recover-disc`.

Never raise `--minlength` above 0: MakeMKV's default of 120 seconds silently drops short clips.

Each MKV is dated (inside the file and as its modified time) with when its title's first recording was made, and named for it
(`2005_09_13_16H10M44S.mkv`, 24-hour clock). `all` does this; `mkv` does it if the ISO is already there.
On a DVD made on a computer, such as with iMovie, the date is when the DVD was made, not when it
was filmed. Tell the user if the menus or the video suggest that.

## Check before reporting

Open every menu image.

| What you see | What to do |
|---|---|
| Page numbers such as 1/3 | All pages must be there |
| Thumbnails on the menus | One MKV title can hold several recordings: say so if the counts differ |
| Black or half-faded image | Animated menu: take a later frame |
| FAILED, INCOMPLETE, MISSING | Report it. Unfinished files are in a `partial` folder |
| INCOMPLETE, but MakeMKV said a title "is equal to" another "and was skipped" | If the skipped titles account for the whole difference, nothing is missing: the disc lists the same video twice. Move the MKVs out of `partial`. Date and name them with `recorded_dates` (`disc.py`), `set_mkv_date` and `clip_name` (`dates.py`). Then run `menus` |
| ISO creation FAILED with a read error | Use the `recover-disc` skill. Move the recovered ISO to `makemkv/<disc name>.iso`, then run `mkv <DISC FOLDER>` and `menus <ISO> <DISC FOLDER>/makemkv/dvd_menus`. If gaps remain, report them |
| No disc found, `Incorrect function`, or a disc with no files | It may be recorded but never finalized: use the `recover-disc` skill, "Discs that look empty" |
| Different disc with the same name | Ask what to call it, then use `--name` |

Report the folder, the MKV count against the disc's title count, and the menu page count.

Requires MakeMKV and ffmpeg (`winget install ffmpeg`).

## Changing the code

Run the tests from this skill's folder:

```
python -m unittest discover -s tests
```

The discs, MakeMKV and ffmpeg are all fakes, so also try `info` with a real disc after
changing `makemkv.py`.
