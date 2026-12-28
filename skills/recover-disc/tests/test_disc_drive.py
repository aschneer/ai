"""The drive code with every Windows call mocked."""
import ctypes
import unittest
from unittest import mock

import fakes  # noqa: F401  (sets the import path)
import disc_drive
from disc_drive import (CHECK_MEDIA, GET_LENGTH, READ_10, READ_DISC_INFO,
                        READ_TRACK_INFO, SEND_COMMAND, TIMED_OUT, CommandRefused,
                        DiscDrive, DiscGone, ScsiPassThrough, Track)
from sector_map import SECTOR


def disc_info(status: int, last_track: int) -> bytes:
    reply = bytearray(34)
    reply[2], reply[6], reply[11] = status, last_track & 0xFF, last_track >> 8
    return bytes(reply)


def track_info(start: int, free: int, size: int) -> bytes:
    reply = bytearray(36)
    for offset, value in ((8, start), (16, free), (24, size)):
        reply[offset:offset + 4] = value.to_bytes(4, "big")
    return bytes(reply)


class FakeWindows:
    """Answers DeviceIoControl as Windows does, filling the caller's buffers."""

    def __init__(self, sectors: int) -> None:
        self.sectors = sectors
        self.media = [True]  # answers to give, the last one for good
        self.error = 0
        self.sense_keys = []  # problems to report, one per command
        self.missing = 0  # bytes left out of each read
        self.commands = []  # (command, timeout)
        self.replies = {}  # what to answer to commands other than reads

    def control(self, *arguments) -> int:
        _handle, code, sent, _size, out, out_size, _returned, _overlapped = arguments
        if code == SEND_COMMAND:
            return self.command(sent._obj)
        has_media = self.media.pop(0) if len(self.media) > 1 else self.media[0]
        if code == GET_LENGTH and has_media and out_size == 8:
            out._obj.value = self.sectors * SECTOR
        return int(has_media and code in (GET_LENGTH, CHECK_MEDIA))

    def command(self, request: disc_drive.ScsiRequest) -> int:
        header = request.header
        self.commands.append((bytes(header.command[:header.command_length]),
                              header.timeout))
        if self.error:
            return 0
        if self.sense_keys and (key := self.sense_keys.pop(0)):
            header.scsi_status, request.sense[2] = 2, key
        elif header.command[0] == READ_10:
            ctypes.memset(header.data, ord("d"), header.data_length)
            header.data_length -= self.missing
        elif reply := self.replies.get(self.commands[-1][0][:6]):
            ctypes.memmove(header.data, reply, len(reply))
            header.data_length = len(reply)
        return 1


class Drive(unittest.TestCase):
    def setUp(self) -> None:
        self.windows = FakeWindows(sectors=1000)
        kernel32 = mock.Mock()
        kernel32.DeviceIoControl.side_effect = self.windows.control
        self.os = mock.Mock(O_RDWR=2, O_BINARY=0x8000)
        self.os.open = mock.Mock(return_value=7)
        msvcrt = mock.Mock(get_osfhandle=lambda fd: fd)
        for patch in (
            mock.patch.object(disc_drive.ctypes, "WinDLL", create=True,
                              return_value=kernel32),
            mock.patch.object(disc_drive.ctypes, "get_last_error", create=True,
                              side_effect=lambda: self.windows.error),
            mock.patch.object(disc_drive, "os", self.os),
            mock.patch.object(disc_drive.time, "sleep"),
            mock.patch.dict("sys.modules", msvcrt=msvcrt),
        ):
            self.enterContext(patch)

    def test_gets_the_disc_size(self) -> None:
        self.assertEqual(DiscDrive("F:").sectors, 1000)

    def test_accepts_any_way_of_writing_the_drive(self) -> None:
        for name in ("f", "F:", "F:\\"):
            DiscDrive(name)
            self.assertEqual(self.os.open.call_args.args[0], r"\\.\F:")

    def test_empty_drive(self) -> None:
        self.windows.media = [False]
        with self.assertRaises(DiscGone):
            DiscDrive("F")

    def test_missing_drive(self) -> None:
        self.os.open.side_effect = FileNotFoundError(2, "not found")
        with self.assertRaises(DiscGone):
            DiscDrive("Q")

    def test_ready_follows_the_disc(self) -> None:
        drive = DiscDrive("F")
        self.assertTrue(drive.ready())
        self.windows.media = [False]
        self.assertFalse(drive.ready())

    def test_ready_waits_for_a_drive_that_is_recovering(self) -> None:
        drive = DiscDrive("F")
        self.windows.media = [False, False, True]
        self.assertTrue(drive.ready())

    @unittest.skipUnless(ctypes.sizeof(ctypes.c_void_p) == 8, "64-bit layout")
    def test_request_has_the_layout_windows_expects(self) -> None:
        self.assertEqual(ctypes.sizeof(ScsiPassThrough), 56)
        self.assertEqual(ScsiPassThrough.data.offset, 24)

    def test_reads_the_right_sectors_with_the_timeout(self) -> None:
        self.assertEqual(DiscDrive("F", 3).read(0x1234, 2), b"d" * 2 * SECTOR)
        command = bytes([READ_10, 0, 0, 0, 0x12, 0x34, 0, 0, 2, 0])
        self.assertEqual(self.windows.commands, [(command, 3)])

    def test_a_read_that_is_cut_off_is_an_error(self) -> None:
        self.windows.error = TIMED_OUT
        with self.assertRaisesRegex(OSError, "cut off after 5s"):
            DiscDrive("F").read(5, 2)

    def test_an_unreadable_sector_is_an_error(self) -> None:
        self.windows.sense_keys = [3]
        with self.assertRaisesRegex(OSError, "unreadable, sense key 3"):
            DiscDrive("F").read(5, 2)

    def test_a_reset_notice_does_not_count_as_a_failed_read(self) -> None:
        self.windows.sense_keys = [6]
        self.assertEqual(DiscDrive("F").read(5, 1), b"d" * SECTOR)

    def test_a_refused_command_is_not_a_read_error(self) -> None:
        self.windows.error = 87
        with self.assertRaises(CommandRefused):
            DiscDrive("F").read(5, 2)

    def test_short_read_is_an_error(self) -> None:
        self.windows.missing = 10
        with self.assertRaisesRegex(OSError, "short read"):
            DiscDrive("F").read(5, 2)

    def test_tells_whether_the_disc_was_finalized(self) -> None:
        for code, expected in enumerate(("blank", "not finalized", "finalized")):
            with self.subTest(expected):
                self.windows.replies = {
                    bytes([READ_DISC_INFO, 0, 0, 0, 0, 0]): disc_info(code | 4, 1)}
                self.assertEqual(DiscDrive("F").disc_status(), expected)

    def test_lists_tracks_with_only_their_recorded_sectors(self) -> None:
        self.windows.replies = {
            bytes([READ_DISC_INFO, 0, 0, 0, 0, 0]): disc_info(1, 3),
            bytes([READ_TRACK_INFO, 1, 0, 0, 0, 1]): track_info(0, 12272, 12272),
            bytes([READ_TRACK_INFO, 1, 0, 0, 0, 2]): track_info(12288, 0, 176),
            bytes([READ_TRACK_INFO, 1, 0, 0, 0, 3]): track_info(12480, 900, 1000)}
        self.assertEqual(DiscDrive("F").tracks(), [
            Track(1, 0, 0), Track(2, 12288, 176), Track(3, 12480, 100)])

    def test_counts_more_tracks_than_fit_in_a_byte(self) -> None:
        self.windows.replies = {
            bytes([READ_DISC_INFO, 0, 0, 0, 0, 0]): disc_info(1, 300)}
        self.assertEqual(len(DiscDrive("F").tracks()), 300)

    def test_spinning_up_waits_longer_and_ignores_failure(self) -> None:
        self.windows.error = TIMED_OUT
        DiscDrive("F", 1).spin_up()
        self.assertEqual(self.windows.commands[0][1], disc_drive.SPIN_UP_SECONDS)


if __name__ == "__main__":
    unittest.main()
