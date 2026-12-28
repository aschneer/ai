"""The MakeMKV commands, with the program itself mocked."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes  # noqa: F401  (sets the import path)
import makemkv

BACKUP_DONE = 'MSG:5070,0,0,"Backup done","Backup done"'


class FindExe(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folders = {"ProgramFiles": self.tmp.name, "ProgramFiles(x86)": self.tmp.name}
        self.enterContext(mock.patch.dict(makemkv.os.environ, folders))
        self.enterContext(mock.patch.object(makemkv.shutil, "which", return_value=None))

    def test_finds_the_usual_install_folder(self) -> None:
        exe = Path(self.tmp.name) / "MakeMKV" / "makemkvcon64.exe"
        exe.parent.mkdir()
        exe.touch()
        self.assertEqual(Path(makemkv.find_exe()), exe)

    def test_stops_when_not_installed(self) -> None:
        with self.assertRaisesRegex(SystemExit, "not installed"):
            makemkv.find_exe()


class LoadedDiscs(unittest.TestCase):
    def test_lists_only_drives_holding_a_video_dvd(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "E" / "VIDEO_TS").mkdir(parents=True)
            listing = ('MSG:1,0,0,"x"\nDRV:0,2,999,1,"BD-RE","TRIP","E"\n'
                       'DRV:1,2,999,0,"BD-RE","DATA","F"\nDRV:2,256,999,0,"","",""\n')
            with (mock.patch.object(makemkv, "find_exe", return_value="exe"),
                  mock.patch.object(makemkv, "device_root", Path(folder).joinpath),
                  mock.patch.object(makemkv.subprocess, "run",
                                    return_value=mock.Mock(stdout=listing))):
                self.assertEqual(makemkv.loaded_discs(), [(0, "TRIP", "E")])


class Commands(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.iso = Path(self.tmp.name) / "disc.iso"
        self.enterContext(mock.patch.object(makemkv, "find_exe", return_value="exe"))

    def test_run_echoes_messages_and_returns_every_line(self) -> None:
        process = mock.MagicMock(returncode=0, stdout=["PRGV:1\n", BACKUP_DONE + "\n"])
        process.__enter__.return_value = process
        shown = io.StringIO()
        with (mock.patch.object(makemkv.subprocess, "Popen", return_value=process),
              contextlib.redirect_stdout(shown)):
            self.assertEqual(makemkv.run("info"), (0, ["PRGV:1", BACKUP_DONE]))
        self.assertEqual(shown.getvalue(), "  Backup done\n")

    def test_backup_needs_exit_code_file_and_message(self) -> None:
        cases = [(0, True, [BACKUP_DONE], True), (1, True, [BACKUP_DONE], False),
                 (0, False, [BACKUP_DONE], False), (0, True, [], False)]
        for code, has_file, lines, expected in cases:
            with (self.subTest(code=code, has_file=has_file, lines=lines),
                  mock.patch.object(makemkv, "run", return_value=(code, lines))):
                self.iso.unlink(missing_ok=True)
                if has_file:
                    self.iso.touch()
                self.assertIs(makemkv.backup_iso(0, self.iso), expected)

    def test_short_clips_are_never_dropped(self) -> None:
        with mock.patch.object(makemkv, "run", return_value=(0, [])) as run:
            self.assertTrue(makemkv.extract_titles("disc:1", Path("out")))
        run.assert_called_once_with("--minlength=0", "mkv", "disc:1", "all", "out")

    def test_extraction_reports_failure(self) -> None:
        with mock.patch.object(makemkv, "run", return_value=(1, [])):
            self.assertFalse(makemkv.extract_titles("disc:1", Path("out")))


if __name__ == "__main__":
    unittest.main()
