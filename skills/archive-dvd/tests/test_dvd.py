"""The archiving steps, with MakeMKV and ffmpeg faked."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fakes  # noqa: F401  (sets the import path)
import dvd
from makemkv import LoadedDisc


class ParseArgs(unittest.TestCase):
    def assert_rejected(self, *argv: str) -> None:
        with (self.subTest(argv), contextlib.redirect_stderr(io.StringIO()),
              self.assertRaises(SystemExit)):
            dvd.parse_args(argv)

    def test_disc_commands_need_a_root(self) -> None:
        for command in ("info", "iso", "mkv", "menus", "all"):
            self.assert_rejected(command)
            self.assertEqual(dvd.parse_args([command, "--root", "r"]).root, Path("r"))

    def test_commands_given_paths_need_no_root(self) -> None:
        menus = dvd.parse_args(["menus", "a", "b"])
        self.assertEqual(menus.paths, [Path("a"), Path("b")])
        for command in ("dates", "mkv"):
            self.assertEqual(dvd.parse_args([command, "a"]).paths, [Path("a")])

    def test_wrong_number_of_paths_is_rejected(self) -> None:
        for argv in (["menus", "a"], ["dates"], ["mkv", "a", "b"],
                     ["iso", "a", "--root", "r"]):
            self.assert_rejected(*argv)


class ChooseDisc(unittest.TestCase):
    FOUND = [LoadedDisc(0, "ONE", "D:"), LoadedDisc(1, "TWO", "E:")]

    def test_takes_the_only_disc_or_the_chosen_drive(self) -> None:
        self.assertEqual(dvd.choose_disc(self.FOUND[:1], None), self.FOUND[0])
        self.assertEqual(dvd.choose_disc(self.FOUND, 1), self.FOUND[1])

    def test_never_guesses(self) -> None:
        for found, wanted in (([], None), (self.FOUND, None), (self.FOUND, 2)):
            with self.subTest(wanted=wanted), self.assertRaises(SystemExit):
                dvd.choose_disc(found, wanted)

    def test_names_that_cannot_be_folders_are_refused(self) -> None:
        self.assertEqual(dvd.check_name("TRIP_2005"), "TRIP_2005")
        for name in ("", "..", "a/b", "a\\b", "a:b"):
            with self.subTest(name), self.assertRaises(SystemExit):
                dvd.check_name(name)


class StepCase(unittest.TestCase):
    """A loaded disc called TRIP with two titles."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.folder = self.root / "TRIP" / "makemkv"
        self.iso = self.folder / "TRIP.iso"
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.disc = dvd.Disc(0, "E:", "TRIP", self.root / "TRIP")
        self.title_count = self.patch(dvd, "title_count", return_value=2)

    def patch(self, owner: object, name: str, **behaviour) -> mock.Mock:
        return self.enterContext(mock.patch.object(owner, name, **behaviour))

    def add(self, *names: str) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        for name in names:
            (self.folder / name).write_bytes(b"old")

    def names(self) -> list[str]:
        return sorted(p.name for p in self.folder.iterdir())


class MakeIso(StepCase):
    def test_a_finished_iso_leaves_no_partial_folder(self) -> None:
        def backup(_drive: int, target: Path) -> bool:
            target.write_bytes(b"iso")
            return True

        self.patch(dvd.makemkv, "backup_iso", side_effect=backup)
        dvd.make_iso(self.disc)
        self.assertEqual(self.names(), ["TRIP.iso"])

    def test_an_unfinished_iso_never_looks_finished(self) -> None:
        def backup(_drive: int, target: Path) -> bool:
            target.write_bytes(b"half")
            return False

        self.patch(dvd.makemkv, "backup_iso", side_effect=backup)
        with self.assertRaisesRegex(SystemExit, "FAILED"):
            dvd.make_iso(self.disc)
        self.assertEqual(self.names(), ["partial"])

    def test_an_existing_iso_is_kept(self) -> None:
        self.add("TRIP.iso")
        backup = self.patch(dvd.makemkv, "backup_iso")
        dvd.make_iso(self.disc)
        backup.assert_not_called()


class MakeMkvs(StepCase):
    def extract(self, count: int, ok: bool = True) -> mock.Mock:
        def extract_titles(_source: str, folder: Path) -> bool:
            for index in range(count):
                (folder / f"T_t{index:02}.mkv").touch()
            return ok

        return self.patch(dvd.makemkv, "extract_titles", side_effect=extract_titles)

    def test_all_titles_are_saved(self) -> None:
        self.extract(2)
        dvd.make_mkvs(self.disc)
        self.assertEqual(self.names(), ["T_t00.mkv", "T_t01.mkv"])

    def test_the_iso_is_used_when_there_is_one(self) -> None:
        self.add("TRIP.iso")
        extract = self.extract(2)
        dvd.make_mkvs(self.disc)
        self.assertEqual(extract.call_args.args[0], f"iso:{self.iso}")
        self.title_count.assert_called_once_with(self.iso)

    def test_the_disc_is_used_when_there_is_no_iso(self) -> None:
        extract = self.extract(2)
        dvd.make_mkvs(self.disc)
        self.assertEqual(extract.call_args.args[0], "disc:0")
        self.title_count.assert_called_once_with(self.disc.source)

    def test_missing_titles_or_an_error_stay_in_the_partial_folder(self) -> None:
        for count, ok in ((1, True), (2, False)):
            with self.subTest(count=count, ok=ok):
                self.extract(count, ok)
                with self.assertRaisesRegex(SystemExit, "INCOMPLETE"):
                    dvd.make_mkvs(self.disc)
                self.assertEqual(self.names(), ["partial"])

    def test_existing_files_are_kept(self) -> None:
        self.add("a.mkv", "b.mkv")
        extract = self.extract(2)
        dvd.make_mkvs(self.disc)
        extract.assert_not_called()

    def test_too_few_existing_files_are_reported(self) -> None:
        self.add("a.mkv")
        self.extract(2)
        with self.assertRaisesRegex(SystemExit, "MISSING"):
            dvd.make_mkvs(self.disc)


class MakeMenus(StepCase):
    def setUp(self) -> None:
        super().setUp()
        self.add()
        self.out = self.folder / "dvd_menus"

    def extract(self, saved: int, failed: int) -> mock.Mock:
        def extract_menus(_source: Path, out: Path) -> tuple[int, int]:
            for index in range(saved):
                (out / f"{index}.png").touch()
            return saved, failed

        return self.patch(dvd, "extract_menus", side_effect=extract_menus)

    def test_images_are_saved(self) -> None:
        self.extract(2, 0)
        dvd.make_menus(self.iso, self.out)
        self.assertEqual(self.names(), ["dvd_menus"])
        self.assertEqual(len(list(self.out.iterdir())), 2)

    def test_any_failure_leaves_the_output_folder_unmade(self) -> None:
        for saved, failed in ((1, 1), (0, 0)):
            with self.subTest(saved=saved, failed=failed):
                self.extract(saved, failed)
                with self.assertRaisesRegex(SystemExit, "FAILED"):
                    dvd.make_menus(self.iso, self.out)
                self.assertFalse(self.out.exists())

    def test_existing_images_are_kept(self) -> None:
        self.out.mkdir()
        (self.out / "mine.png").touch()
        extract = self.extract(1, 0)
        dvd.make_menus(self.iso, self.out)
        extract.assert_not_called()


class Main(StepCase):
    def setUp(self) -> None:
        super().setUp()
        loaded = LoadedDisc(0, "TRIP", "E:")
        self.patch(dvd.makemkv, "loaded_discs", return_value=[loaded])
        self.patch(dvd.makemkv, "find_exe")
        self.patch(dvd, "find_ffmpeg")
        self.info_files = self.patch(dvd, "info_files", return_value={})
        self.steps = mock.Mock()
        for name in ("make_iso", "make_mkvs", "make_menus", "stamp_mkvs"):
            self.steps.attach_mock(self.patch(dvd, name, return_value=True), name)

    def run_command(self, *argv: str) -> list[str]:
        dvd.main([*argv, "--root", str(self.root)])
        return [call[0] for call in self.steps.mock_calls]

    def test_all_runs_every_step_in_order(self) -> None:
        self.add("TRIP.iso")
        self.assertEqual(self.run_command("all"),
                         ["make_iso", "make_mkvs", "stamp_mkvs", "make_menus"])

    def test_info_changes_nothing(self) -> None:
        self.assertEqual(self.run_command("info"), [])
        self.assertFalse(self.folder.exists())

    def test_mkv_without_an_iso_skips_the_dates(self) -> None:
        self.assertEqual(self.run_command("mkv"), ["make_mkvs"])

    def test_menus_without_an_iso_stops(self) -> None:
        with self.assertRaisesRegex(SystemExit, "No ISO yet"):
            self.run_command("menus")

    def test_menus_from_paths_needs_no_disc(self) -> None:
        self.assertEqual(self.run_command("menus", "a", "b"), ["make_menus"])
        dvd.makemkv.loaded_discs.assert_not_called()

    def test_refuses_another_disc_with_the_same_name(self) -> None:
        self.add("TRIP.iso")
        self.info_files.side_effect = [{"VIDEO_TS.IFO": b"a"}, {"VIDEO_TS.IFO": b"b"}]
        with self.assertRaisesRegex(SystemExit, "DIFFERENT disc"):
            self.run_command("all")
        self.assertEqual(self.steps.mock_calls, [])

    def test_mkv_from_a_disc_folder_needs_no_disc(self) -> None:
        self.add("TRIP.iso")
        self.assertEqual(self.run_command("mkv", str(self.root / "TRIP")),
                         ["make_mkvs", "stamp_mkvs"])
        dvd.makemkv.loaded_discs.assert_not_called()

    def test_mkv_from_a_disc_folder_needs_an_iso(self) -> None:
        with self.assertRaisesRegex(SystemExit, "No ISO at"):
            self.run_command("mkv", str(self.root / "TRIP"))

    def test_dates_works_from_the_disc_folder(self) -> None:
        self.add("TRIP.iso")
        self.assertEqual(self.run_command("dates", str(self.root / "TRIP")),
                         ["stamp_mkvs"])
        self.steps.stamp_mkvs.assert_called_once_with(self.folder, self.iso)

    def test_dates_fails_without_an_iso_or_a_sure_match(self) -> None:
        with self.assertRaisesRegex(SystemExit, "No ISO at"):
            self.run_command("dates", str(self.root / "TRIP"))
        self.add("TRIP.iso")
        self.steps.stamp_mkvs.return_value = False
        with self.assertRaises(SystemExit):
            self.run_command("dates", str(self.root / "TRIP"))


if __name__ == "__main__":
    unittest.main()
