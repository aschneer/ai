"""The commands, with the drive faked."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakes import FakeDrive
import recover
from disc_drive import Track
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
        def open_drive(_letter: str, timeout: int = 5) -> FakeDrive:
            drive.timeout = timeout
            return drive

        with (mock.patch.object(recover, "DiscDrive", open_drive),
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

    def test_timeout_is_5_seconds_unless_given(self) -> None:
        for options, expected in (([], 5), (["--timeout", "2"], 2)):
            for command in ("run", "fast", "retry"):
                with self.subTest(command=command, options=options):
                    drive = FakeDrive(320)
                    self.run_command(drive, command, "F:", str(self.image), *options)
                    self.assertEqual(drive.timeout, expected)

    def test_timeouts_windows_cannot_use_are_rejected(self) -> None:
        for text in ("0", "-1", "0.5"):
            with (self.subTest(text), contextlib.redirect_stderr(io.StringIO()),
                  self.assertRaises(SystemExit)):
                recover.parse_args(["fast", "F:", "x.iso", "--timeout", text])

    def test_suggested_timeout_is_twice_the_typical_time_rounded_up(self) -> None:
        for times, expected in (([0.01], 1), ([0.6, 0.5, 4.9], 2), ([1.2], 3)):
            with self.subTest(times):
                self.assertEqual(recover.suggest_timeout(times), expected)

    def test_pace_ignores_bad_spots_and_stays_on_the_disc(self) -> None:
        drive = FakeDrive(6400, bad=range(32))
        self.assertIn("9 of 10 test reads", self.run_command(drive, "pace", "F:"))
        self.assertEqual((min(drive.reads), max(drive.reads)), (0, 6400 - 32))

    def test_pace_stops_when_nothing_reads(self) -> None:
        with self.assertRaisesRegex(SystemExit, "None of 10"):
            self.run_command(FakeDrive(320, bad=range(320)), "pace", "F:")

    def test_info_shows_the_size(self) -> None:
        drive = mock.Mock(letter="F", sectors=1000)
        self.assertEqual(self.run_command(drive, "info", "F:"),
                         f"F: 1000 sectors, {1000 * SECTOR / 1e6:,.0f} MB\n")

    def copy_tracks(self, drive: FakeDrive) -> str:
        return self.run_command(drive, "tracks", "F:", str(Path(self.tmp.name) / "out"))

    def track_file(self, number: int) -> Path:
        return Path(self.tmp.name) / "out" / f"track_{number:02}.bin"

    def test_tracks_only_lists_them_without_a_folder(self) -> None:
        drive = FakeDrive(1)
        drive.recorded = [Track(1, 0, 0), Track(2, 100, 40)]
        shown = self.run_command(drive, "tracks", "F:")
        self.assertIn("Disc: not finalized", shown)
        self.assertIn("Track 2: 40 sectors recorded, from 100", shown)
        self.assertEqual(drive.reads, [])

    def test_tracks_copies_exactly_the_recorded_sectors(self) -> None:
        drive = FakeDrive(1)
        drive.recorded = [Track(1, 0, 0), Track(2, 100, 40)]
        self.assertIn("track_02.bin: 0 sectors failed", self.copy_tracks(drive))
        self.assertFalse(self.track_file(1).exists())
        self.assertEqual(self.track_file(2).read_bytes(),
                         b"".join(map(FakeDrive.content, range(100, 140))))

    def test_tracks_leaves_zeros_where_reads_fail(self) -> None:
        drive = FakeDrive(1, bad=[120])
        drive.recorded = [Track(1, 100, 40)]
        self.assertIn("track_01.bin: 16 sectors failed", self.copy_tracks(drive))
        copied = self.track_file(1).read_bytes()
        self.assertEqual(copied[16 * SECTOR:32 * SECTOR], bytes(16 * SECTOR))
        self.assertEqual(copied[32 * SECTOR:33 * SECTOR], FakeDrive.content(132))

    def test_tracks_stops_when_the_disc_is_gone(self) -> None:
        drive = FakeDrive(1)
        drive.recorded = [Track(1, 100, 40)]
        drive.present = False
        with self.assertRaisesRegex(SystemExit, "no longer in the drive"):
            self.copy_tracks(drive)

    def test_tracks_never_overwrites_an_earlier_copy(self) -> None:
        drive = FakeDrive(1)
        drive.recorded = [Track(1, 100, 40)]
        self.copy_tracks(drive)
        with self.assertRaisesRegex(SystemExit, "STOPPED"):
            self.copy_tracks(drive)

    def test_problems_stop_with_a_message(self) -> None:
        with self.assertRaisesRegex(SystemExit, "STOPPED: No map"):
            self.run_command(None, "status", str(self.image))


if __name__ == "__main__":
    unittest.main()
