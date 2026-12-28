import tempfile
import unittest
from pathlib import Path

import fakes  # noqa: F401  (sets the import path)
from files import missing_fraction, scan
from sector_map import FILLER, SECTOR


class Files(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_missing_fraction(self) -> None:
        path = self.root / "a.avi"
        path.write_bytes(b"d" * SECTOR * 3 + FILLER)
        self.assertEqual(missing_fraction(path), 0.25)

    def test_missing_final_part_sector(self) -> None:
        path = self.root / "a.avi"
        path.write_bytes(b"d" * SECTOR + FILLER[:100])
        self.assertEqual(missing_fraction(path), 0.5)

    def test_empty_file_is_complete(self) -> None:
        (self.root / "empty").touch()
        self.assertEqual(missing_fraction(self.root / "empty"), 0)

    def test_scan_covers_subfolders(self) -> None:
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b").write_bytes(FILLER)
        self.assertEqual(scan(self.root), [(self.root / "sub" / "b", 1.0)])


if __name__ == "__main__":
    unittest.main()
