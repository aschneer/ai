"""The passes over a disc. See "How it works" in SKILL.md for the reasoning."""
import time

from disc_drive import DiscGone
from sector_map import (BAD, GOOD, SLOW, STATE_AFTER_FAILURE, TROUBLE, UNTRIED,
                        begin_retry_round, block_end, fill, longest_run, starting_sector)

FAST_BLOCK = 32
DVD_BLOCK = 16  # a DVD corrects errors in groups of 16 sectors, which fail together
SLOW_SECONDS = 10


def read_block(drive, image, start, stop, clock):
    """Try one block once and record the result. Return (new state, seconds taken)."""
    before = image.states[start]
    failed = STATE_AFTER_FAILURE[before]
    fill(image.states, start, stop, failed)  # already right if we are killed mid-read
    began = clock()
    try:
        data = drive.read(start, stop - start)
    except OSError:
        if not drive.ready():
            fill(image.states, start, stop, before)
            raise DiscGone("The disc was removed or the drive disconnected.")
        return failed, clock() - began
    seconds = clock() - began
    state = SLOW if seconds > SLOW_SECONDS else GOOD
    image.write(start, data)
    fill(image.states, start, stop, state)
    return state, seconds


def sweep(drive, image, wanted, block, deadline, clock, log):
    """Try every sector in the wanted state once. Return False if time ran out."""
    while run := longest_run(image.states, wanted):
        sector, stop = starting_sector(image.states, run, block), run[1]
        while sector < stop:
            if clock() >= deadline:
                return False
            end = block_end(sector, stop, block)
            state, seconds = read_block(drive, image, sector, end, clock)
            if state in TROUBLE:
                result = "read slowly" if state == SLOW else "FAILED"
                log(f"  sector {sector}: {result}, {seconds:.0f}s. Jumping away.")
                break
            sector = end
    return True


def fast_pass(drive, image, deadline, clock=time.monotonic, log=print):
    """Try each untried sector once, the easy data first."""
    return sweep(drive, image, UNTRIED, FAST_BLOCK, deadline, clock, log)


def retry_pass(drive, image, deadline, block=DVD_BLOCK, clock=time.monotonic, log=print):
    """Give each failed sector one more try, continuing any unfinished round."""
    begin_retry_round(image.states)
    return sweep(drive, image, BAD, block, deadline, clock, log)
