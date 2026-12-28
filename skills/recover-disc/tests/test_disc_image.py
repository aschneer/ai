import tempfile
import unittest
from pathlib import Path

from fakes import FakeDrive
from disc_image import ImageError, confirm_same_disc, map_path, open_image
from sector_map import FILLER, GOOD, SECTOR, UNTRIED


class DiscImage(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "sub" / "disc.iso"

    def test_new_image_is_full_size_and_all_filler(self) -> None:
        open_image(self.path, 700).close()
        self.assertEqual(self.path.read_bytes(), FILLER * 700)
        self.assertEqual(map_path(self.path).read_bytes(), bytes([UNTRIED]) * 700)

    def test_progress_is_on_disk_without_closing(self) -> None:
        """A run that is killed must keep everything it read."""
        with open_image(self.path, 10) as image:
            image.write(3, b"x" * SECTOR)
            image.states[3] = GOOD
            written = self.path.read_bytes()[3 * SECTOR:4 * SECTOR]
            self.assertEqual(written, b"x" * SECTOR)
            self.assertEqual(map_path(self.path).read_bytes()[3], GOOD)

    def test_reopening_keeps_progress(self) -> None:
        with open_image(self.path, 10) as image:
            image.states[3] = GOOD
        with open_image(self.path, 10) as image:
            self.assertEqual(image.states[3], GOOD)

    def test_refuses_a_disc_of_another_size(self) -> None:
        open_image(self.path, 10).close()
        with self.assertRaises(ImageError):
            open_image(self.path, 11)

    def test_never_overwrites_an_iso_it_did_not_make(self) -> None:
        self.path.parent.mkdir()
        self.path.write_bytes(b"someone else's image")
        with self.assertRaises(ImageError):
            open_image(self.path, 10)
        self.assertEqual(self.path.read_bytes(), b"someone else's image")


class SameDisc(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image = open_image(Path(self.tmp.name) / "disc.iso", 100)
        self.addCleanup(self.image.close)

    def fill_from(self, drive: FakeDrive, sectors: range) -> None:
        for s in sectors:
            self.image.write(s, drive.content(s))
            self.image.states[s] = GOOD

    def test_new_image_accepts_any_disc(self) -> None:
        confirm_same_disc(self.image, FakeDrive(100))

    def test_accepts_the_same_disc_with_a_new_bad_sector(self) -> None:
        self.fill_from(FakeDrive(100), range(50))
        confirm_same_disc(self.image, FakeDrive(100, bad=[0]))

    def test_refuses_another_disc(self) -> None:
        self.fill_from(FakeDrive(100), range(50))
        other = FakeDrive(100)
        other.content = lambda sector: b"z" * SECTOR
        with self.assertRaises(ImageError):
            confirm_same_disc(self.image, other)

    def test_refuses_when_nothing_can_be_compared(self) -> None:
        self.fill_from(FakeDrive(100), range(50))
        with self.assertRaises(ImageError):
            confirm_same_disc(self.image, FakeDrive(100, bad=range(100)))


if __name__ == "__main__":
    unittest.main()
