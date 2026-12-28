"""The drive code with every Windows call mocked."""
import unittest
from unittest import mock

import fakes  # noqa: F401  (sets the import path)
import disc_drive
from disc_drive import CHECK_MEDIA, GET_LENGTH, DiscDrive, DiscGone
from sector_map import SECTOR


class FakeWindows:
    """Answers DeviceIoControl as Windows does, filling the caller's buffer."""

    def __init__(self, sectors: int, media: bool = True) -> None:
        self.sectors, self.media = sectors, media

    def control(self, *arguments) -> int:
        _handle, code, _in, _in_size, out, out_size, _returned, _overlapped = arguments
        if code == GET_LENGTH:
            if not self.media or out is None or out_size != 8:
                return 0
            out._obj.value = self.sectors * SECTOR
        return int(self.media) if code == CHECK_MEDIA else 1


class Drive(unittest.TestCase):
    def setUp(self) -> None:
        self.windows = FakeWindows(sectors=1000)
        windll = mock.Mock()
        windll.kernel32.DeviceIoControl.side_effect = self.windows.control
        self.os = mock.Mock(O_RDONLY=0, O_BINARY=0x8000, SEEK_SET=0)
        self.os.open = mock.Mock(return_value=7)
        self.os.lseek = mock.Mock()
        self.os.read = mock.Mock(side_effect=lambda fd, size: b"d" * size)
        msvcrt = mock.Mock(get_osfhandle=lambda fd: fd)
        for patch in (
            mock.patch.object(disc_drive.ctypes, "windll", windll, create=True),
            mock.patch.object(disc_drive, "os", self.os),
            mock.patch.dict("sys.modules", msvcrt=msvcrt),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_gets_the_disc_size(self) -> None:
        self.assertEqual(DiscDrive("F:").sectors, 1000)

    def test_accepts_any_way_of_writing_the_drive(self) -> None:
        for name in ("f", "F:", "F:\\"):
            DiscDrive(name)
            self.assertEqual(self.os.open.call_args.args[0], r"\\.\F:")

    def test_empty_drive(self) -> None:
        self.windows.media = False
        with self.assertRaises(DiscGone):
            DiscDrive("F")

    def test_missing_drive(self) -> None:
        self.os.open.side_effect = FileNotFoundError(2, "not found")
        with self.assertRaises(DiscGone):
            DiscDrive("Q")

    def test_ready_follows_the_disc(self) -> None:
        drive = DiscDrive("F")
        self.assertTrue(drive.ready())
        self.windows.media = False
        self.assertFalse(drive.ready())

    def test_reads_at_the_right_place(self) -> None:
        self.assertEqual(len(DiscDrive("F").read(5, 2)), 2 * SECTOR)
        self.assertEqual(self.os.lseek.call_args.args[1], 5 * SECTOR)

    def test_short_read_is_an_error(self) -> None:
        self.os.read.side_effect = lambda fd, size: b"d" * 10
        with self.assertRaises(OSError):
            DiscDrive("F").read(5, 2)


if __name__ == "__main__":
    unittest.main()
