"""Sends the leftovers to the Recycle Bin.

Windows silently deletes whatever does not fit in the bin, and deletes older things from a full
one. So the app asks for the bin's limits first and refuses when in doubt."""

import ctypes
import os
import winreg
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path

from send2trash import send2trash

from desktop_cleaner import ops, winfs
from desktop_cleaner.cleanup import Refusal, pending
from desktop_cleaner.settings import Settings
from desktop_cleaner.undo import reason_of

_SETTINGS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume"
_POLICIES = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
_LONGEST_PATH = 259
_FIXED_DRIVE = 3


@dataclass(frozen=True)
class Bin:
    capacity: int
    used: int
    deletes_at_once: bool = False


@dataclass
class SendSummary:
    sent: list[Path] = field(default_factory=list)
    left: list[tuple[Path, str]] = field(default_factory=list)


def send_leftovers(settings: Settings, data: Path) -> SendSummary:
    if pending(data):
        raise Refusal("The last cleanup was interrupted. Finish or undo it first")
    folder, summary = settings.leftovers, SendSummary()
    if not ops.exists(folder):
        return summary
    if winfs.plain(os.path.realpath(winfs.long(folder.parent))) / folder.name != \
            winfs.plain(os.path.realpath(winfs.long(folder))):
        raise Refusal(f"{folder} is a link to another place")
    sizes = {}
    for name in sorted(os.listdir(winfs.long(folder))):
        try:
            sizes[folder / name] = _size(folder / name)
        except (ops.Refused, OSError) as error:
            summary.left.append((folder / name, reason_of(error)))
    if not sizes:
        return summary
    _check(bin_for(folder), sizes)
    for path in sizes:
        try:
            send2trash(str(path))
        except OSError as error:
            summary.left.append((path, reason_of(error)))
            continue
        if ops.exists(path):
            summary.left.append((path, "Windows did not take it"))
        else:
            summary.sent.append(path)
    return summary


def _check(bin: Bin | None, sizes: dict[Path, int]) -> None:
    by_hand = "Nothing was sent. You can delete the leftovers yourself in Explorer"
    if bin is None:
        raise Refusal(f"Windows does not say whether this drive has a Recycle Bin. {by_hand}")
    if bin.deletes_at_once:
        raise Refusal(f"The Recycle Bin is turned off, so Windows would delete at once. {by_hand}")
    total = sum(sizes.values())
    if total > bin.capacity:
        raise Refusal(f"The leftovers are too big for the Recycle Bin. {by_hand}")
    if total + bin.used > bin.capacity:
        raise Refusal("There is not enough room in the Recycle Bin, so Windows would delete older "
                      "things from it. Empty it first. Nothing was sent")


def _size(path: Path) -> int:
    """Raises Refused when the bin can't take this item as it is."""
    def measure(entry: os.DirEntry) -> int:
        if winfs.is_link(entry):
            raise ops.Refused(f"has a link inside: {entry.name}")
        if len(str(winfs.plain(entry.path))) > _LONGEST_PATH:
            raise ops.Refused("its path is too long for the Recycle Bin")
        if not entry.is_dir():
            return entry.stat().st_size
        with os.scandir(entry.path) as entries:
            return sum(measure(e) for e in entries)

    with os.scandir(winfs.long(path.parent)) as entries:
        return next(measure(e) for e in entries if e.name == path.name)


class _BinInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("bytes", ctypes.c_int64), ("items", ctypes.c_int64)]


def bin_for(path: Path) -> Bin | None:
    """None when Windows does not say, for example for a network drive."""
    kernel32, shell32 = ctypes.windll.kernel32, ctypes.windll.shell32
    root = ctypes.create_unicode_buffer(300)
    volume = ctypes.create_unicode_buffer(60)
    if not kernel32.GetVolumePathNameW(str(path), root, 300) \
            or kernel32.GetDriveTypeW(root) != _FIXED_DRIVE \
            or not kernel32.GetVolumeNameForVolumeMountPointW(root, volume, 60):
        return None
    info = _BinInfo(size=ctypes.sizeof(_BinInfo))
    key = _SETTINGS + "\\" + volume.value.removeprefix("\\\\?\\Volume").strip("\\")
    capacity = _registry(winreg.HKEY_CURRENT_USER, key, "MaxCapacity")
    if not capacity or shell32.SHQueryRecycleBinW(root, ctypes.byref(info)) != 0:
        return None
    turned_off = _registry(winreg.HKEY_CURRENT_USER, key, "NukeOnDelete") or any(
        _registry(hive, _POLICIES, "NoRecycleFiles")
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE))
    return Bin(capacity * 2**20, info.bytes, bool(turned_off))


def _registry(hive: int, key: str, name: str) -> int | None:
    try:
        with winreg.OpenKey(hive, key) as opened:
            return winreg.QueryValueEx(opened, name)[0]
    except OSError:
        return None
