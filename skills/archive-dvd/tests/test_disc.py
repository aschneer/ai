import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from fakes import RECORDED, disc_info, iso_image
from disc import info_files, recorded_dates, title_count

INFO = disc_info([1, 2, 3])


class DiscStructure(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.iso = self.root / "disc.iso"

    def test_counts_titles_in_an_image(self) -> None:
        self.iso.write_bytes(iso_image({"VIDEO_TS.IFO": INFO}))
        self.assertEqual(title_count(self.iso), 3)

    def test_counts_titles_in_a_folder_or_its_parent(self) -> None:
        folder = self.root / "VIDEO_TS"
        folder.mkdir()
        (folder / "video_ts.ifo").write_bytes(INFO)
        self.assertEqual(title_count(folder), 3)
        self.assertEqual(title_count(self.root), 3)

    def test_image_and_folder_give_the_same_info_files(self) -> None:
        """This is how a loaded disc is matched to an ISO made earlier."""
        files = {"VIDEO_TS.IFO": INFO, "VTS_01_0.IFO": b"set", "VTS_01_1.VOB": b"video"}
        self.iso.write_bytes(iso_image(files))
        folder = self.root / "VIDEO_TS"
        folder.mkdir()
        for name, content in files.items():
            (folder / name).write_bytes(content)
        expected = {"VIDEO_TS.IFO": INFO, "VTS_01_0.IFO": b"set"}
        self.assertEqual(info_files(self.iso), expected)
        self.assertEqual(info_files(self.root), expected)

    def test_dates_are_the_recorders_clock_reading(self) -> None:
        later = datetime(2006, 1, 2, 3, 4, 5)
        files = {"VIDEO_TS.IFO": INFO, "VTS_01_1.VOB": b"video"}
        self.iso.write_bytes(iso_image(files, {"VTS_01_1.VOB": later}))
        self.assertEqual(recorded_dates(self.iso),
                         {"VIDEO_TS.IFO": RECORDED, "VTS_01_1.VOB": later})

    def test_refuses_a_file_that_is_not_an_image(self) -> None:
        self.iso.write_bytes(bytes(20 * 2048))
        with self.assertRaisesRegex(SystemExit, "Not an ISO 9660"):
            title_count(self.iso)

    def test_refuses_an_image_that_is_not_a_video_dvd(self) -> None:
        self.iso.write_bytes(iso_image({}, folder=b"PHOTOS"))
        with self.assertRaisesRegex(SystemExit, "No VIDEO_TS"):
            title_count(self.iso)


if __name__ == "__main__":
    unittest.main()
