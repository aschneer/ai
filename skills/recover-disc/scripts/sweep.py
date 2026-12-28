"""The passes over a disc. See "How it works" in SKILL.md for the reasoning."""
import time
from collections.abc import Callable
from dataclasses import dataclass

from disc_drive import CommandRefused, DiscDrive, DiscGone
from disc_image import DiscImage
from sector_map import (BAD, GOOD, SLOW, STATE_AFTER_FAILURE, TROUBLE, UNTRIED,
                        begin_retry_round, block_end, fill, longest_run,
                        starting_sector)

FAST_BLOCK = 32
DVD_BLOCK = 16  # a DVD corrects errors in groups of 16 sectors, which fail together
SLOW_SECONDS = 10


@dataclass
class Run:
    """One time-limited session of reading a disc into its image."""
    drive: DiscDrive
    image: DiscImage
    deadline: float
    clock: Callable[[], float] = time.monotonic
    log: Callable[[str], None] = print


def fast_pass(run: Run) -> bool:
    """Try each untried sector once, the easy data first."""
    return sweep(run, UNTRIED, FAST_BLOCK)


def retry_pass(run: Run, block: int = DVD_BLOCK) -> bool:
    """Give each failed sector one more try, continuing any unfinished round."""
    begin_retry_round(run.image.states)
    return sweep(run, BAD, block)


def sweep(run: Run, wanted: int, block: int) -> bool:
    """Try every sector in the wanted state once. Return False if time ran out."""
    states = run.image.states
    while stretch := longest_run(states, wanted):
        sector, stop = starting_sector(states, stretch, block), stretch[1]
        while sector < stop:
            if run.clock() >= run.deadline:
                return False
            end = block_end(sector, stop, block)
            state, seconds = read_block(run, sector, end)
            if state in TROUBLE:
                outcome = "read slowly" if state == SLOW else "FAILED"
                run.log(f"  sector {sector}: {outcome}, {seconds:.0f}s. Jumping away.")
                break
            sector = end
    return True


def read_block(run: Run, start: int, stop: int) -> tuple[int, float]:
    """Try one block once and record the result. Return (new state, seconds taken)."""
    states = run.image.states
    before = states[start]
    failed = STATE_AFTER_FAILURE[before]
    fill(states, start, stop, failed)  # already right if we are killed mid-read
    began = run.clock()
    try:
        data = run.drive.read(start, stop - start)
    except CommandRefused:
        fill(states, start, stop, before)
        raise
    except OSError:
        seconds = run.clock() - began
        if not run.drive.ready():
            fill(states, start, stop, before)
            raise DiscGone("The disc was removed or the drive disconnected.")
        return failed, seconds
    seconds = run.clock() - began
    state = SLOW if seconds > SLOW_SECONDS else GOOD
    run.image.write(start, data)
    fill(states, start, stop, state)
    return state, seconds
