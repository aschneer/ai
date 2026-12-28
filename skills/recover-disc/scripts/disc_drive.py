"""Raw, read-only access to a disc drive on Windows. The only hardware code."""
import ctypes
import os

from sector_map import SECTOR

GET_LENGTH = 0x7405C  # IOCTL_DISK_GET_LENGTH_INFO
CHECK_MEDIA = 0x2D4800  # IOCTL_STORAGE_CHECK_VERIFY
ALLOW_WHOLE_DISC = 0x90083  # FSCTL_ALLOW_EXTENDED_DASD_IO


class DiscGone(Exception):
    pass


class DiscDrive:
    def __init__(self, letter: str) -> None:
        self.letter = letter[0].upper()
        try:
            self._fd = os.open(rf"\\.\{self.letter}:", os.O_RDONLY | os.O_BINARY)
        except OSError as error:
            raise DiscGone(f"Cannot open drive {self.letter}: ({error.strerror})")
        self._control(ALLOW_WHOLE_DISC)
        size = ctypes.c_ulonglong()
        if not self._control(GET_LENGTH, size):
            raise DiscGone(f"No readable disc in drive {self.letter}:")
        self.sectors = size.value // SECTOR

    def _control(self, code: int, output: ctypes.c_ulonglong | None = None) -> bool:
        import msvcrt  # exists only on Windows, and the tests run anywhere

        returned = ctypes.c_ulong()
        return bool(ctypes.windll.kernel32.DeviceIoControl(
            ctypes.c_void_p(msvcrt.get_osfhandle(self._fd)), code, None, 0,
            None if output is None else ctypes.byref(output),
            0 if output is None else ctypes.sizeof(output),
            ctypes.byref(returned), None))

    def ready(self) -> bool:
        """Is the disc still there? Tells an ejected disc from a damaged one."""
        return self._control(CHECK_MEDIA)

    def read(self, sector: int, count: int) -> bytes:
        """Read sectors, or raise OSError. A bad spot can block this for minutes."""
        os.lseek(self._fd, sector * SECTOR, os.SEEK_SET)
        data = os.read(self._fd, count * SECTOR)
        if len(data) != count * SECTOR:
            raise OSError("short read")
        return data
