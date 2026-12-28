import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakes import FakeDrive
from disc_drive import CommandRefused, DiscGone
from disc_image import DiscImage, open_image
from sector_map import BAD, FILLER, GOOD, RETRIED, SECTOR, SLOW, UNTRIED, summarize
from sweep import FAST_BLOCK, Run, fast_pass, retry_pass

FOREVER = float("inf")


class SweepCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def image(self, sectors: int) -> DiscImage:
        image = open_image(Path(self.tmp.name) / "disc.iso", sectors)
        self.addCleanup(image.close)
        return image

    def fast(
        self, drive: FakeDrive, image: DiscImage, deadline: float = FOREVER
    ) -> bool:
        return fast_pass(Run(drive, image, deadline, drive.clock, lambda _: None))

    def retry(
        self, drive: FakeDrive, image: DiscImage, deadline: float = FOREVER
    ) -> bool:
        return retry_pass(Run(drive, image, deadline, drive.clock, lambda _: None))


class FastPass(SweepCase):
    def test_healthy_disc_is_read_in_order_and_complete(self) -> None:
        drive, image = FakeDrive(1000), self.image(1000)
        self.assertTrue(self.fast(drive, image))
        self.assertEqual(drive.reads, sorted(drive.reads))
        self.assertEqual(image.read(0, 1000), b"".join(map(drive.content, range(1000))))

    def test_jumps_to_the_middle_after_a_failure(self) -> None:
        drive, image = FakeDrive(6400, bad=[70]), self.image(6400)
        self.fast(drive, image)
        self.assertEqual(drive.reads[:4], [0, 32, 64, 3232])

    def test_jumps_after_a_slow_read_but_keeps_its_data(self) -> None:
        drive, image = FakeDrive(6400, slow=[70]), self.image(6400)
        self.fast(drive, image)
        self.assertEqual(drive.reads[3], 3232)
        self.assertEqual(image.states[70], SLOW)
        self.assertEqual(image.read(70, 1), drive.content(70))

    def test_no_block_is_tried_twice(self) -> None:
        drive, image = FakeDrive(6400, bad=range(1000, 1500)), self.image(6400)
        self.fast(drive, image)
        self.assertEqual(len(drive.reads), len(set(drive.reads)))
        self.assertEqual(summarize(image.states).untried, 0)

    def test_good_data_comes_first(self) -> None:
        """With a big bad patch, most of the disc is in after only a few failures."""
        drive, image = FakeDrive(64000, bad=range(3200, 9600)), self.image(64000)
        self.fast(drive, image, deadline=5 * 60)
        self.assertGreater(summarize(image.states).read, 45000)

    def test_stops_at_the_deadline_and_resumes(self) -> None:
        drive, image = FakeDrive(6400), self.image(6400)
        self.assertFalse(self.fast(drive, image, deadline=0.5))
        self.assertGreater(summarize(image.states).untried, 0)
        self.assertTrue(self.fast(drive, image))
        self.assertEqual(len(drive.reads), 6400 // FAST_BLOCK)

    def test_a_block_counts_as_failed_while_it_is_being_read(self) -> None:
        """So if the run is killed there, the next one goes elsewhere."""
        drive, image = FakeDrive(320), self.image(320)
        seen = []
        read = drive.read
        drive.read = lambda s, n: seen.append(image.states[s]) or read(s, n)
        self.fast(drive, image)
        self.assertEqual(set(seen), {BAD})

    def test_ejected_disc_is_not_recorded_as_damage(self) -> None:
        drive, image = FakeDrive(320), self.image(320)
        drive.present = False
        with self.assertRaises(DiscGone):
            self.fast(drive, image)
        self.assertEqual(bytes(image.states[:]), bytes([UNTRIED]) * 320)


    def test_a_refused_command_is_not_recorded_as_damage(self) -> None:
        drive, image = FakeDrive(320), self.image(320)
        drive.read = mock.Mock(side_effect=CommandRefused)
        with self.assertRaises(CommandRefused):
            self.fast(drive, image)
        self.assertEqual(bytes(image.states[:]), bytes([UNTRIED]) * 320)


class RetryPass(SweepCase):
    def test_a_longer_timeout_reads_what_a_short_one_cut_off(self) -> None:
        drive, image = FakeDrive(320, slow=[70]), self.image(320)
        drive.timeout = 1
        self.fast(drive, image)
        self.assertEqual(image.states[70], BAD)
        drive.timeout = 30
        self.retry(drive, image)
        self.assertEqual(summarize(image.states).read, 320)

    def test_recovers_good_sectors_beside_a_bad_one(self) -> None:
        drive, image = FakeDrive(320, bad=[70]), self.image(320)
        self.fast(drive, image)
        self.assertEqual(summarize(image.states).failed, 32)
        self.retry(drive, image)
        self.assertEqual(summarize(image.states).failed, 16)
        self.assertEqual(image.states[70], RETRIED)
        self.assertEqual(image.read(70, 1), FILLER)

    def test_short_runs_move_on_instead_of_repeating(self) -> None:
        drive, image = FakeDrive(640, bad=range(320, 640)), self.image(640)
        self.fast(drive, image)
        drive.reads.clear()
        for _ in range(4):
            self.retry(drive, image, deadline=drive.clock.now + 300)
        self.assertEqual(len(drive.reads), len(set(drive.reads)))

    def test_a_later_round_fills_gaps_when_the_disc_reads_better(self) -> None:
        drive, image = FakeDrive(320, bad=[70]), self.image(320)
        self.fast(drive, image)
        self.retry(drive, image)
        self.assertTrue(self.retry(FakeDrive(320), image))
        self.assertEqual(image.read(0, 320), b"".join(map(drive.content, range(320))))

    def test_leaves_untried_sectors_to_the_fast_pass(self) -> None:
        drive, image = FakeDrive(320), self.image(320)
        self.retry(drive, image)
        self.assertEqual(drive.reads, [])


if __name__ == "__main__":
    unittest.main()
