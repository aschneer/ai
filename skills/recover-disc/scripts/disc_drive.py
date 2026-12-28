"""Raw, read-only access to a disc drive on Windows. The only hardware code.

Reads are sent straight to the drive as SCSI commands, because Windows ends those after
a time we choose. An ordinary read of a bad spot blocks for as long as the drive keeps
trying, which can be minutes.
"""
import ctypes
import mmap
import os
import time
from typing import NamedTuple

from sector_map import SECTOR

GET_LENGTH = 0x7405C  # IOCTL_DISK_GET_LENGTH_INFO
CHECK_MEDIA = 0x2D4800  # IOCTL_STORAGE_CHECK_VERIFY
SEND_COMMAND = 0x4D014  # IOCTL_SCSI_PASS_THROUGH_DIRECT

READ_10, START_STOP_UNIT = 0x28, 0x1B
READ_DISC_INFO, READ_TRACK_INFO = 0x51, 0x52
DISC_INFO_SIZE, TRACK_INFO_SIZE = 34, 36
DISC_STATUSES = ("blank", "not finalized", "finalized", "rewritable")
DATA_IN, DATA_NONE = 1, 2
SENSE_SIZE = 32
UNIT_ATTENTION = 6  # "something changed", such as the reset after a timeout

TIMED_OUT = 121
REFUSED = {1, 5, 50, 87}  # not supported, or not allowed: no sector would ever read

DEFAULT_TIMEOUT = 5
SPIN_UP_SECONDS = 30
READY_ATTEMPTS = 15  # one second apart: a drive can need a while after a timeout


class DiscGone(Exception):
    pass


class CommandRefused(Exception):
    """Windows would not pass the command on. This says nothing about the disc."""


class Track(NamedTuple):
    number: int
    start: int
    recorded: int  # sectors holding data, always at the front of the track


class ScsiPassThrough(ctypes.Structure):
    """Windows' SCSI_PASS_THROUGH_DIRECT."""
    _fields_ = [("length", ctypes.c_uint16), ("scsi_status", ctypes.c_uint8),
                ("path_id", ctypes.c_uint8), ("target_id", ctypes.c_uint8),
                ("lun", ctypes.c_uint8), ("command_length", ctypes.c_uint8),
                ("sense_length", ctypes.c_uint8), ("direction", ctypes.c_uint8),
                ("data_length", ctypes.c_uint32), ("timeout", ctypes.c_uint32),
                ("data", ctypes.c_void_p), ("sense_offset", ctypes.c_uint32),
                ("command", ctypes.c_uint8 * 16)]


class ScsiRequest(ctypes.Structure):
    _fields_ = [("header", ScsiPassThrough), ("sense", ctypes.c_uint8 * SENSE_SIZE)]

    @property
    def sense_key(self) -> int:
        """The kind of problem the drive reported, or 0 for none."""
        return self.sense[2] & 0x0F if self.header.scsi_status else 0


class DiscDrive:
    def __init__(self, letter: str, timeout: int = DEFAULT_TIMEOUT) -> None:
        """Open a drive. Reads are cut off after timeout, in whole seconds."""
        self.letter = letter[0].upper()
        self.timeout = timeout
        self._windows = ctypes.WinDLL("kernel32", use_last_error=True)
        try:
            # Windows wants write access for direct commands, even ones that only read.
            self._fd = os.open(rf"\\.\{self.letter}:", os.O_RDWR | os.O_BINARY)
        except OSError as error:
            raise DiscGone(f"Cannot open drive {self.letter}: ({error.strerror})")
        size = ctypes.c_ulonglong()
        if not self._control(GET_LENGTH, output=size):
            raise DiscGone(f"No readable disc in drive {self.letter}:")
        self.sectors = size.value // SECTOR

    def _control(
        self,
        code: int,
        sent: ctypes.Structure | None = None,
        output: ctypes.Structure | ctypes.c_ulonglong | None = None,
    ) -> bool:
        import msvcrt  # exists only on Windows, and the tests run anywhere

        returned = ctypes.c_ulong()
        return bool(self._windows.DeviceIoControl(
            ctypes.c_void_p(msvcrt.get_osfhandle(self._fd)), code,
            None if sent is None else ctypes.byref(sent),
            0 if sent is None else ctypes.sizeof(sent),
            None if output is None else ctypes.byref(output),
            0 if output is None else ctypes.sizeof(output),
            ctypes.byref(returned), None))

    def _send(
        self, command: bytes, timeout: int, buffer: ctypes.Array | None = None
    ) -> ScsiRequest:
        """Send one SCSI command. Raise OSError if the drive did not answer in time."""
        request = ScsiRequest()
        header = request.header
        header.length = ctypes.sizeof(ScsiPassThrough)
        header.command_length = len(command)
        header.command[:len(command)] = command
        header.sense_length = SENSE_SIZE
        header.sense_offset = ScsiRequest.sense.offset
        header.timeout = timeout
        header.direction = DATA_NONE if buffer is None else DATA_IN
        if buffer is not None:
            header.data = ctypes.addressof(buffer)
            header.data_length = ctypes.sizeof(buffer)
        if not self._control(SEND_COMMAND, request, request):
            error = ctypes.get_last_error()
            if error in REFUSED:
                raise CommandRefused(f"Windows refused a direct command to drive "
                                     f"{self.letter}: (error {error})")
            raise OSError(f"cut off after {timeout}s" if error == TIMED_OUT
                          else f"Windows error {error}")
        return request

    def spin_up(self) -> None:
        """Get the disc turning, so a short timeout does not fail the first read."""
        try:
            self._send(bytes([START_STOP_UNIT, 0, 0, 0, 1, 0]), SPIN_UP_SECONDS)
        except OSError:
            pass  # a real problem will show in the reads

    def ready(self) -> bool:
        """Is the disc still there? Tells an ejected disc from a damaged one."""
        for _ in range(READY_ATTEMPTS):
            if self._control(CHECK_MEDIA):
                return True
            time.sleep(1)
        return False

    def _receive(self, command: bytes, size: int) -> bytes:
        """Send a command and return the drive's answer, of at most size bytes."""
        memory = mmap.mmap(-1, size)  # starts on a page, as some adapters require
        buffer = (ctypes.c_char * size).from_buffer(memory)
        request = self._send(command, self.timeout, buffer)
        if request.sense_key == UNIT_ATTENTION:  # reported once, instead of reading
            request = self._send(command, self.timeout, buffer)
        if request.header.scsi_status:
            raise OSError(f"unreadable, sense key {request.sense_key}")
        return buffer.raw[:request.header.data_length]

    def read(self, sector: int, count: int) -> bytes:
        """Read sectors, or raise OSError if they are unreadable or take too long."""
        size = count * SECTOR
        data = self._receive(bytes([READ_10, 0, *sector.to_bytes(4, "big"), 0,
                                    *count.to_bytes(2, "big"), 0]), size)
        if len(data) != size:
            raise OSError("short read")
        return data

    def _disc_info(self) -> bytes:
        return self._receive(bytes([READ_DISC_INFO, 0, 0, 0, 0, 0, 0,
                                    0, DISC_INFO_SIZE, 0]), DISC_INFO_SIZE)

    def disc_status(self) -> str:
        return DISC_STATUSES[self._disc_info()[2] & 3]

    def _track(self, number: int) -> Track:
        info = self._receive(bytes([READ_TRACK_INFO, 1, *number.to_bytes(4, "big"), 0,
                                    0, TRACK_INFO_SIZE, 0]), TRACK_INFO_SIZE)
        start, free, size = (int.from_bytes(info[i:i + 4], "big") for i in (8, 16, 24))
        return Track(number, start, size - free)

    def tracks(self) -> list[Track]:
        """Every track, even on a disc whose reported size leaves them out."""
        info = self._disc_info()
        last = info[11] << 8 | info[6]
        return [self._track(number) for number in range(1, last + 1)]
