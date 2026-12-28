"""Tiny made-up discs and MKV files, so no test needs a disc, MakeMKV or ffmpeg."""
import struct
import sys
import zlib
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from disc import SECTOR

RECORDED = datetime(2005, 9, 13, 16, 10, 44)
ROOT_SECTOR, FOLDER_SECTOR, FIRST_FILE_SECTOR = 17, 18, 20


def pad(content: bytes) -> bytes:
    return content + bytes(-len(content) % SECTOR)


def directory_entry(name: bytes, sector: int, size: int, when: datetime) -> bytes:
    length = 33 + len(name) + (len(name) + 1) % 2
    stamp = bytes([when.year - 1900, *when.timetuple()[1:6], 0])
    entry = bytes([length, 0]) + struct.pack("<I", sector) + struct.pack(">I", sector)
    entry += struct.pack("<I", size) + struct.pack(">I", size) + stamp
    return (entry + bytes(7) + bytes([len(name)]) + name).ljust(length, b"\0")


def iso_image(
    files: dict[str, bytes],
    dates: dict[str, datetime] | None = None,
    folder: bytes = b"VIDEO_TS",
) -> bytes:
    """An ISO 9660 image holding the files in one folder."""
    entries = [directory_entry(name, FOLDER_SECTOR, SECTOR, RECORDED)
               for name in (b"\0", b"\1")]
    contents, sector = b"", FIRST_FILE_SECTOR
    for name, content in files.items():
        when = (dates or {}).get(name, RECORDED)
        iso_name = f"{name};1".encode()
        entries.append(directory_entry(iso_name, sector, len(content), when))
        contents += pad(content)
        sector += len(pad(content)) // SECTOR
    root = directory_entry(folder, FOLDER_SECTOR, SECTOR, RECORDED)
    volume = (b"\1CD001".ljust(156, b"\0")
              + directory_entry(b"\0", ROOT_SECTOR, SECTOR, RECORDED))
    head = bytes(16 * SECTOR) + pad(volume) + pad(root) + pad(b"".join(entries))
    return head.ljust(FIRST_FILE_SECTOR * SECTOR, b"\0") + contents


def disc_info(title_sets: list[int], menu: bytes = b"") -> bytes:
    """VIDEO_TS.IFO: which title set each title is in, and the main menu's table."""
    header = bytearray(SECTOR)
    header[0xC4:0xC8] = (1).to_bytes(4, "big")
    header[0xC8:0xCC] = (2 if menu else 0).to_bytes(4, "big")
    titles = b"".join(bytes([0] * 6 + [n] + [0] * 5) for n in title_sets)
    return bytes(header) + pad(struct.pack(">H6x", len(title_sets)) + titles) + menu


def title_set_info(menu: bytes) -> bytes:
    """VTS_nn_0.IFO, holding only its menu table."""
    header = bytearray(SECTOR)
    header[0xD0:0xD4] = (1).to_bytes(4, "big")
    return bytes(header) + menu


def menu_table(cells: list[tuple[int, int]]) -> bytes:
    """A menu in one language, with one chain of (first, last) sector cells."""
    chain = bytearray(0xEA)
    chain[3] = len(cells)
    chain[0xE8:0xEA] = len(chain).to_bytes(2, "big")
    for first, last in cells:
        chain += struct.pack(">8xI8xI", first, last)
    language = struct.pack(">H10xI", 1, 16) + bytes(chain)
    return struct.pack(">H10xI", 1, 16) + language


def element(ident: int, content: bytes) -> bytes:
    """One MKV element, with its size written in 8 bytes."""
    size = (len(content) | 1 << 56).to_bytes(8, "big")
    return ident.to_bytes((ident.bit_length() + 7) // 8, "big") + size + content


def mkv_file(date: bytes | None = bytes(8), checksum: bool = True) -> bytes:
    info = element(0x7BA9, b"Title")
    if date is not None:
        info = element(0x4461, date) + info
    if checksum:
        info = element(0xBF, zlib.crc32(info).to_bytes(4, "little")) + info
    segment = element(0xEC, bytes(20)) + element(0x1549A966, info)
    segment += element(0x1F43B675, b"video" * 100)
    return element(0x1A45DFA3, b"header") + element(0x18538067, segment)
