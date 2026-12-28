"""A disc and a clock that behave badly on demand, so no test needs hardware."""
import sys
from collections.abc import Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from disc_drive import Track
from sector_map import SECTOR


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeDrive:
    """Sector n holds the number n. Bad reads take 160 s, like a real drive.

    A timeout cuts off any read that would take longer.
    """

    def __init__(
        self, sectors: int, bad: Iterable[int] = (), slow: Iterable[int] = ()
    ) -> None:
        self.sectors, self.bad, self.slow = sectors, set(bad), set(slow)
        self.clock = FakeClock()
        self.present = True
        self.timeout = 1000
        self.reads = []
        self.recorded = []  # tracks to report

    @staticmethod
    def content(sector: int) -> bytes:
        return sector.to_bytes(8, "big") * (SECTOR // 8)

    def spin_up(self) -> None:
        pass

    def ready(self) -> bool:
        return self.present

    def disc_status(self) -> str:
        return "not finalized"

    def tracks(self) -> list[Track]:
        return self.recorded

    def read(self, sector: int, count: int) -> bytes:
        self.reads.append(sector)
        wanted = range(sector, sector + count)
        if not self.present:
            raise OSError("no disc")
        is_bad = bool(self.bad.intersection(wanted))
        seconds = 160 if is_bad else 20 if self.slow.intersection(wanted) else 0.01
        self.clock.now += min(seconds, self.timeout)
        if is_bad or seconds > self.timeout:
            raise OSError("unreadable")
        return b"".join(map(self.content, wanted))
