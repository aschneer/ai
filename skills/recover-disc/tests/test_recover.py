"""The commands, with the drive faked."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakes import FakeDrive
import recover
from disc_image import load_states
from sector_map import SECTOR, summarize


class Commands(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.image = Path(self.tmp.name) / "disc.iso"
        self.enterContext(mock.patch.object(recover, "quit_when_stuck"))

    def run_command(self, drive: FakeDrive, *argv: str) -> str:
        shown = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with (mock.patch.object(recover, "DiscDrive", return_value=drive),
              contextlib.redirect_stdout(shown)):
            recover.main(argv)
        shown.seek(0)
        return shown.read()

    def test_run_retries_what_the_fast_pass_could_not_read(self) -> None:
        self.run_command(FakeDrive(320, bad=[70]), "run", "F:", str(self.image))
        self.assertEqual(summarize(load_states(self.image)).failed, 16)

    def test_fast_does_not_retry(self) -> None:
        self.run_command(FakeDrive(320, bad=[70]), "fast", "F:", str(self.image))
        self.assertEqual(summarize(load_states(self.image)).failed, 32)

    def test_retry_leaves_untried_sectors(self) -> None:
        self.run_command(FakeDrive(320), "retry", "F:", str(self.image))
        self.assertEqual(summarize(load_states(self.image)).untried, 320)

    def test_retry_is_skipped_when_time_runs_out(self) -> None:
        drive = FakeDrive(320)
        shown = self.run_command(drive, "run", "F:", str(self.image), "--minutes", "0")
        self.assertIn("Time limit reached.", shown)
        self.assertEqual(drive.reads, [])

    def test_status_needs_no_disc(self) -> None:
        self.run_command(FakeDrive(320), "run", "F:", str(self.image))
        self.assertIn("100.00% read", self.run_command(None, "status", str(self.image)))

    def test_check_lists_files_with_gaps(self) -> None:
        self.run_command(FakeDrive(320), "retry", "F:", str(self.image))
        with mock.patch.object(recover, "mounted") as mounted:
            mounted.return_value.__enter__.return_value = Path(self.tmp.name)
            shown = self.run_command(None, "check", str(self.image))
        self.assertIn("missing  disc.iso", shown)
        self.assertIn("1 of 2 files complete.", shown)

    def test_probe_reports_a_bad_sector(self) -> None:
        drive = FakeDrive(320, bad=[70])
        self.assertIn("sector 70: FAILED", self.run_command(drive, "probe", "F:", "70"))

    def test_info_shows_the_size(self) -> None:
        drive = mock.Mock(letter="F", sectors=1000)
        self.assertEqual(self.run_command(drive, "info", "F:"),
                         f"F: 1000 sectors, {1000 * SECTOR / 1e6:,.0f} MB\n")

    def test_problems_stop_with_a_message(self) -> None:
        with self.assertRaisesRegex(SystemExit, "STOPPED: No map"):
            self.run_command(None, "status", str(self.image))


if __name__ == "__main__":
    unittest.main()
