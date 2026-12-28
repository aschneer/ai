"""The record of what happened to each sector, and the choice of where to read next.

One byte per sector. These functions touch no disc and no files.
"""
import mmap
import re
from typing import NamedTuple

SECTOR = 2048
# What the image holds where nothing was read.
FILLER = b"UNREAD-SECTOR!!\n" * (SECTOR // 16)

UNTRIED, GOOD, BAD, SLOW, RETRIED = range(5)
READ = (GOOD, SLOW)
FAILED = (BAD, RETRIED)  # RETRIED has also failed in the current retry round
TROUBLE = FAILED + (SLOW,)
STATE_AFTER_FAILURE = {UNTRIED: BAD, BAD: RETRIED}

States = bytearray | mmap.mmap  # one state per sector


class Summary(NamedTuple):
    total: int
    read: int
    failed: int
    untried: int


def fill(states: States, start: int, stop: int, state: int) -> None:
    states[start:stop] = bytes([state]) * (stop - start)


def longest_run(states: States, wanted: int) -> tuple[int, int] | None:
    """(start, stop) of the longest run in the wanted state, or None."""
    runs = re.finditer(re.escape(bytes([wanted])) + b"+", bytes(states[:]))
    return max((r.span() for r in runs), key=lambda r: r[1] - r[0], default=None)


def starting_sector(states: States, run: tuple[int, int], block: int) -> int:
    """Where to start in a run: its edge, or its middle if trouble is beside that."""
    start, stop = run
    if start == 0 or states[start - 1] not in TROUBLE:
        return start
    middle = (start + stop) // 2
    return max(start, middle - middle % block)


def block_end(sector: int, stop: int, block: int) -> int:
    """End of the aligned block holding this sector, without passing stop."""
    return min(stop, sector - sector % block + block)


def begin_retry_round(states: States) -> None:
    """Once every failed sector has had its turn, make them all eligible again."""
    if longest_run(states, BAD) is None:
        states[:] = bytes(states[:]).replace(bytes([RETRIED]), bytes([BAD]))


def summarize(states: States | bytes) -> Summary:
    snapshot = bytes(states[:])
    return Summary(total=len(snapshot),
                   read=sum(map(snapshot.count, READ)),
                   failed=sum(map(snapshot.count, FAILED)),
                   untried=snapshot.count(UNTRIED))
