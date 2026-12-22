"""Thin layer over the Windows file system."""

import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path

_FOLDERID_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"


class _GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                ("d4", ctypes.c_ubyte * 8)]


def desktop_folder() -> Path:
    guid, buffer = _GUID(), ctypes.c_wchar_p()
    ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(_FOLDERID_DESKTOP), ctypes.byref(guid))
    result = ctypes.windll.shell32.SHGetKnownFolderPath(
        ctypes.byref(guid), 0, None, ctypes.byref(buffer))
    if result != 0:
        raise OSError(f"Windows did not return the Desktop folder (error {result})")
    path = Path(buffer.value)
    ctypes.windll.ole32.CoTaskMemFree(buffer)
    return path


def long(path: Path | str) -> str:
    """The form that works beyond 260 characters."""
    text = os.path.abspath(path)
    if text.startswith("\\\\?\\"):
        return text
    if text.startswith("\\\\"):
        return "\\\\?\\UNC\\" + text[2:]
    return "\\\\?\\" + text


def plain(path: Path | str) -> Path:
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + text[8:])
    return Path(text.removeprefix("\\\\?\\"))


def is_inside(path: Path, folder: Path) -> bool:
    parent, child = (os.path.normcase(os.path.abspath(p)) for p in (folder, path))
    return child == parent or child.startswith(parent.rstrip("\\") + "\\")


_OFFLINE = 0x1000
_RECALL_ON_OPEN = 0x40000
_RECALL_ON_DATA_ACCESS = 0x400000


def _attributes(entry: os.DirEntry) -> int:
    return entry.stat(follow_symlinks=False).st_file_attributes


def is_cloud_only(entry: os.DirEntry) -> bool:
    """Reading such a file would download it."""
    return bool(_attributes(entry) & (_OFFLINE | _RECALL_ON_OPEN | _RECALL_ON_DATA_ACCESS))


def is_link(entry: os.DirEntry) -> bool:
    # OneDrive marks ordinary downloaded files as reparse points too, so ask for real links.
    return entry.is_symlink() or entry.is_junction()


_GENERIC_READ = 0x80000000
_OPEN_EXISTING = 3
_SHARING_VIOLATION = 32
_LOCK_VIOLATION = 33
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def is_open_elsewhere(path: Path | str) -> bool:
    """Asks for exclusive read access: Windows refuses while anyone else has the file open."""
    # Antivirus and thumbnail readers hold a file only for a moment, so try again before giving up.
    for wait in (0, 0.05, 0.2):
        time.sleep(wait)
        handle = _kernel32.CreateFileW(long(path), _GENERIC_READ, 0, None, _OPEN_EXISTING, 0, None)
        if handle != wintypes.HANDLE(-1).value:
            _kernel32.CloseHandle(handle)
            return False
        if ctypes.get_last_error() not in (_SHARING_VIOLATION, _LOCK_VIOLATION):
            return False
    return True
