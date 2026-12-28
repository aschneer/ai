import contextlib
import io
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fakes import RECORDED, disc_info, iso_image, mkv_file
from dates import clip_name, set_mkv_date, stamp_mkvs, title_dates

LATER = RECORDED + timedelta(days=1)
MKV_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)


def mkv_date(when: datetime) -> bytes:
    """The date as an MKV stores it: nanoseconds since 2001, UTC."""
    seconds = (when.astimezone(timezone.utc) - MKV_EPOCH) // timedelta(seconds=1)
    return (seconds * 10**9).to_bytes(8, "big", signed=True)


class DatesCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)


class SetMkvDate(DatesCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self.root / "clip.mkv"

    def test_changes_only_the_date_and_its_checksum(self) -> None:
        for checksum in (True, False):
            with self.subTest(checksum=checksum):
                self.path.write_bytes(mkv_file(checksum=checksum))
                set_mkv_date(self.path, RECORDED)
                self.assertEqual(self.path.read_bytes(),
                                 mkv_file(mkv_date(RECORDED), checksum))

    def test_handles_a_date_before_the_mkv_epoch(self) -> None:
        when = datetime(1999, 12, 31, 23, 59, 59)
        self.path.write_bytes(mkv_file())
        set_mkv_date(self.path, when)
        self.assertEqual(self.path.read_bytes(), mkv_file(mkv_date(when)))

    def test_sets_the_modified_time(self) -> None:
        self.path.write_bytes(mkv_file())
        set_mkv_date(self.path, RECORDED)
        self.assertEqual(self.path.stat().st_mtime, RECORDED.timestamp())

    def test_leaves_a_file_it_cannot_date_untouched(self) -> None:
        for content in (mkv_file(date=None), mkv_file(date=bytes(4)), bytes(100)):
            with self.subTest(content=content[:8]):
                self.path.write_bytes(content)
                with self.assertRaises(ValueError):
                    set_mkv_date(self.path, RECORDED)
                self.assertEqual(self.path.read_bytes(), content)


class StampMkvs(DatesCase):
    def make_iso(
        self, title_sets: tuple[int, ...] = (1, 2), second_date: datetime = LATER
    ) -> Path:
        files = {"VIDEO_TS.IFO": disc_info(list(title_sets)),
                 "VTS_01_1.VOB": b"one", "VTS_02_1.VOB": b"two"}
        iso = self.root / "disc.iso"
        iso.write_bytes(iso_image(files, {"VTS_02_1.VOB": second_date}))
        return iso

    def make_mkvs(self, *names: str) -> None:
        for name in names:
            (self.root / name).write_bytes(mkv_file())

    def mkv_names(self) -> list[str]:
        return sorted(p.name for p in self.root.glob("*.mkv"))

    def stamp(self, iso: Path) -> bool:
        with contextlib.redirect_stdout(io.StringIO()):
            return stamp_mkvs(self.root, iso)

    def assert_refused(self, iso: Path) -> None:
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        self.assertFalse(self.stamp(iso))
        self.assertEqual({p: p.read_bytes() for p in self.root.iterdir()}, before)

    def test_names_sort_by_time_on_a_24_hour_clock(self) -> None:
        self.assertEqual(clip_name(RECORDED), "2005_09_13_16H10M44S.mkv")

    def test_titles_take_the_date_of_their_own_title_set(self) -> None:
        iso = self.make_iso(title_sets=(2, 1))
        self.assertEqual(title_dates(iso), [LATER, RECORDED])

    def test_dates_and_names_every_file(self) -> None:
        self.make_mkvs("A_t00.mkv", "B_t01.mkv")
        self.assertTrue(self.stamp(self.make_iso()))
        for when in (RECORDED, LATER):
            self.assertEqual((self.root / clip_name(when)).read_bytes(),
                             mkv_file(mkv_date(when)))
        self.assertEqual(self.mkv_names(), [clip_name(RECORDED), clip_name(LATER)])

    def test_finishes_a_folder_that_was_partly_renamed(self) -> None:
        self.make_mkvs(clip_name(RECORDED), "B_t01.mkv")
        self.assertTrue(self.stamp(self.make_iso()))
        self.assertEqual(self.mkv_names(), [clip_name(RECORDED), clip_name(LATER)])

    def test_refuses_when_files_and_titles_do_not_match(self) -> None:
        cases = {"missing": ["A_t00.mkv"],
                 "unknown name": ["A_t00.mkv", "holiday.mkv"],
                 "same title twice": ["A_t00.mkv", "B_t00.mkv"],
                 "one too many": ["A_t00.mkv", "B_t01.mkv", "holiday.mkv"],
                 "number out of range": ["A_t00.mkv", "B_t02.mkv"]}
        for reason, names in cases.items():
            with self.subTest(reason):
                for old in self.root.glob("*.mkv"):
                    old.unlink()
                self.make_mkvs(*names)
                self.assert_refused(self.make_iso())

    def test_refuses_titles_that_share_a_title_set(self) -> None:
        self.make_mkvs("A_t00.mkv", "B_t01.mkv")
        self.assert_refused(self.make_iso(title_sets=(1, 1)))

    def test_refuses_two_titles_that_would_get_the_same_name(self) -> None:
        self.make_mkvs("A_t00.mkv", "B_t01.mkv")
        self.assert_refused(self.make_iso(second_date=RECORDED))


if __name__ == "__main__":
    unittest.main()
