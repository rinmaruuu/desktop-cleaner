"""Thin layer over the Windows file system."""

import ctypes
import msvcrt
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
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
    text = str(path)
    if text.startswith("\\\\?\\"):
        return text
    # abspath would drop a dot or space at the end of a name, and that is another file.
    text = os.path.normpath(text) if os.path.isabs(text) else os.path.abspath(text)
    if text.startswith("\\\\"):
        return "\\\\?\\UNC\\" + text[2:]
    return "\\\\?\\" + text


def plain(path: Path | str) -> Path:
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + text[8:])
    return Path(text.removeprefix("\\\\?\\"))


def real(path: Path | str) -> Path:
    """Where the path leads after all links."""
    return plain(os.path.realpath(path))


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


class _ProcessEntry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                ("name", wintypes.WCHAR * 260)]


_kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_kernel32.Process32FirstW.argtypes = _kernel32.Process32NextW.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]


def is_running(program: str) -> bool:
    snapshot = _kernel32.CreateToolhelp32Snapshot(2, 0)
    entry = _ProcessEntry(size=ctypes.sizeof(_ProcessEntry))
    try:
        more = _kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.name.casefold() == program.casefold():
                return True
            more = _kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        return False
    finally:
        _kernel32.CloseHandle(snapshot)


_INVALID_HANDLE = ctypes.c_void_p(-1).value
_DELETE = 0x10000
_SHARE_READ = 1
_OPEN_REPARSE_POINT = 0x200000
_WRITE_THROUGH = 8
_DISPOSITION_INFO = 4
_kernel32.MoveFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
_kernel32.ReplaceFileW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                   wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID]
_kernel32.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID,
                                                 wintypes.DWORD]


def rename(source: Path, target: Path) -> None:
    """Never overwrites, and returns only when the new name is on the disk."""
    if not _kernel32.MoveFileExW(long(source), long(target), _WRITE_THROUGH):
        raise ctypes.WinError(ctypes.get_last_error())


def replace_file(target: Path, new: Path, old: Path) -> None:
    """Puts `new` in place of `target` and keeps the previous file as `old`."""
    if not _kernel32.ReplaceFileW(long(target), long(new), long(old), 0, None, None):
        raise ctypes.WinError(ctypes.get_last_error())


@contextmanager
def held_for_removal(path: Path) -> Iterator[tuple]:
    """Opens a file so that nobody can change it. Yields it and a function that removes it."""
    for _ in range(10):
        handle = _kernel32.CreateFileW(long(path), _GENERIC_READ | _DELETE, _SHARE_READ, None,
                                       _OPEN_EXISTING, _OPEN_REPARSE_POINT, None)
        if handle != _INVALID_HANDLE:
            break
        error = ctypes.get_last_error()
        if error != _SHARING_VIOLATION:
            raise ctypes.WinError(error)
        time.sleep(0.05)            # an antivirus or the search index holds it for a moment
    else:
        raise ctypes.WinError(error)

    def remove() -> None:
        flag = ctypes.c_byte(1)
        if not _kernel32.SetFileInformationByHandle(
                handle, _DISPOSITION_INFO, ctypes.byref(flag), 1):
            raise ctypes.WinError(ctypes.get_last_error())

    with os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb") as file:
        yield file, remove


class _StreamData(ctypes.Structure):
    _fields_ = [("size", ctypes.c_int64), ("name", wintypes.WCHAR * 296)]


_kernel32.FindFirstStreamW.argtypes = [wintypes.LPCWSTR, ctypes.c_int,
                                       ctypes.POINTER(_StreamData), wintypes.DWORD]
_kernel32.FindFirstStreamW.restype = wintypes.HANDLE
_kernel32.FindNextStreamW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_StreamData)]
_kernel32.FindClose.argtypes = [wintypes.HANDLE]


def extra_streams(path: Path) -> list[str]:
    """Names such as `:Zone.Identifier` of the data NTFS keeps beside the contents."""
    data, names = _StreamData(), []
    search = _kernel32.FindFirstStreamW(long(path), 0, ctypes.byref(data), 0)
    if search == _INVALID_HANDLE:
        return []
    try:
        while True:
            name = data.name.removesuffix(":$DATA")
            if name != ":":
                names.append(name)
            if not _kernel32.FindNextStreamW(search, ctypes.byref(data)):
                return names
    finally:
        _kernel32.FindClose(search)


_KEPT_ATTRIBUTES = 0x1 | 0x2 | 0x4 | 0x20       # read-only, hidden, system, archive
_kernel32.SetFileAttributesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]


def copy_attributes(source: Path, target: Path) -> None:
    attributes = os.stat(long(source)).st_file_attributes & _KEPT_ATTRIBUTES
    if not _kernel32.SetFileAttributesW(long(target), attributes or 0x80):
        raise ctypes.WinError(ctypes.get_last_error())
