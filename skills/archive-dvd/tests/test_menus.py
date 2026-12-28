import contextlib
import io
import shutil
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from fakes import disc_info, iso_image, menu_table, title_set_info
import menus
from disc import SECTOR
from menus import extract_menus, numbered_name


def video(*sectors: bytes) -> bytes:
    return b"".join(letter * SECTOR for letter in sectors)


def copy_clip(_ffmpeg: str, clip: Path, png: Path) -> None:
    """Stands in for ffmpeg: the image is the clip itself."""
    shutil.copyfile(clip, png)


class ExtractMenus(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "out"
        self.enterContext(
            mock.patch.object(menus, "find_ffmpeg", return_value="ffmpeg"))

    def extract(
        self, files: dict[str, bytes], save_frame: Callable = copy_clip
    ) -> tuple[int, int]:
        iso = Path(self.tmp.name) / "disc.iso"
        iso.write_bytes(iso_image(files))
        with (mock.patch.object(menus, "save_first_frame", save_frame),
              contextlib.redirect_stdout(io.StringIO())):
            return extract_menus(iso, self.out)

    def images(self) -> dict[str, bytes]:
        return {p.name: p.read_bytes() for p in self.out.iterdir()}

    def test_saves_main_and_title_menus_in_page_order(self) -> None:
        files = {"VIDEO_TS.IFO": disc_info([1], menu_table([(0, 0), (1, 2)])),
                 "VIDEO_TS.VOB": video(b"a", b"b", b"c"),
                 "VTS_01_0.IFO": title_set_info(menu_table([(1, 1)])),
                 "VTS_01_0.VOB": video(b"d", b"e")}
        self.assertEqual(self.extract(files), (3, 0))
        self.assertEqual(self.images(), {"main_menu_01.png": video(b"a"),
                                         "main_menu_02.png": video(b"b", b"c"),
                                         "title01_menu_01.png": video(b"e")})

    def test_identical_pages_are_saved_once(self) -> None:
        files = {"VIDEO_TS.IFO": disc_info([1], menu_table([(0, 0), (1, 1), (2, 2)])),
                 "VIDEO_TS.VOB": video(b"a", b"a", b"b")}
        self.assertEqual(self.extract(files), (2, 0))
        self.assertEqual(self.images(), {"main_menu_01.png": video(b"a"),
                                         "main_menu_02.png": video(b"b")})

    def test_a_failed_page_is_counted_and_the_rest_are_saved(self) -> None:
        def fail_on_a(ffmpeg: str, clip: Path, png: Path) -> str | None:
            if clip.read_bytes().startswith(b"a"):
                return "broken"
            return copy_clip(ffmpeg, clip, png)

        files = {"VIDEO_TS.IFO": disc_info([1], menu_table([(0, 0), (1, 1)])),
                 "VIDEO_TS.VOB": video(b"a", b"b")}
        self.assertEqual(self.extract(files, fail_on_a), (1, 1))
        self.assertEqual(self.images(), {"main_menu_01.png": video(b"b")})

    def test_a_disc_without_menus_saves_nothing(self) -> None:
        self.assertEqual(self.extract({"VIDEO_TS.IFO": disc_info([1])}), (0, 0))

    def test_page_numbers_always_have_leading_zeros(self) -> None:
        self.assertEqual(numbered_name("main", 2, 5), "main_menu_02.png")
        self.assertEqual(numbered_name("main", 2, 100), "main_menu_002.png")


class SaveFirstFrame(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.png = Path(self.tmp.name) / "frame.png"

    def test_reports_what_ffmpeg_said_when_there_is_no_image(self) -> None:
        done = mock.Mock(stderr="no video\n")
        with mock.patch.object(menus.subprocess, "run", return_value=done):
            self.assertEqual(menus.save_first_frame("ffmpeg", Path("clip"), self.png),
                             "no video")

    def test_no_error_when_the_image_was_written(self) -> None:
        self.png.touch()
        with mock.patch.object(menus.subprocess, "run"):
            self.assertIsNone(menus.save_first_frame("ffmpeg", Path("clip"), self.png))

    def test_missing_ffmpeg_says_how_to_install_it(self) -> None:
        with (mock.patch.object(menus.shutil, "which", return_value=None),
              mock.patch.dict(menus.os.environ, {"LOCALAPPDATA": self.tmp.name}),
              self.assertRaisesRegex(SystemExit, "winget install ffmpeg")):
            menus.find_ffmpeg()


if __name__ == "__main__":
    unittest.main()
