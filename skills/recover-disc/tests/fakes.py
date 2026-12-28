"""A disc and a clock that behave badly on demand, so no test needs hardware."""
import sys
from collections.abc import Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from sector_map import SECTOR


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class FakeDrive:
    """Sector n holds the number n. Failing reads take 160 s, like a real drive."""

    def __init__(
        self, sectors: int, bad: Iterable[int] = (), slow: Iterable[int] = ()
    ) -> None:
        self.sectors, self.bad, self.slow = sectors, set(bad), set(slow)
        self.clock = FakeClock()
        self.present = True
        self.reads = []

    @staticmethod
    def content(sector: int) -> bytes:
        return sector.to_bytes(8, "big") * (SECTOR // 8)

    def ready(self) -> bool:
        return self.present

    def read(self, sector: int, count: int) -> bytes:
        self.reads.append(sector)
        wanted = range(sector, sector + count)
        if not self.present:
            raise OSError("no disc")
        if self.bad.intersection(wanted):
            self.clock.now += 160
            raise OSError("unreadable")
        self.clock.now += 20 if self.slow.intersection(wanted) else 0.01
        return b"".join(map(self.content, wanted))
