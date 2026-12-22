"""Tells whether the vault may be written. Reads Git's state and never changes it."""

import os
import shutil
import subprocess
import time
from pathlib import Path

from desktop_cleaner import winfs

WAIT = 5.0      # Obsidian Git holds the lock only for a moment
_UNFINISHED = {
    "MERGE_HEAD": "merge", "rebase-merge": "rebase", "rebase-apply": "rebase",
    "CHERRY_PICK_HEAD": "cherry-pick", "REVERT_HEAD": "revert",
}


def vault_problem(vault: Path) -> str | None:
    git = _git_folder(vault)
    if git is None:
        return None
    unfinished = unfinished_operation(vault)
    if unfinished:
        return unfinished
    deadline = time.monotonic() + WAIT
    while (git / "index.lock").exists():
        if time.monotonic() > deadline:
            return "Git is working in the vault right now, or it stopped halfway"
        time.sleep(0.05)
    program = shutil.which("git")
    if (git / "index").exists():
        if not program:
            return "Git was not found, so the state of the vault can't be checked"
        result = subprocess.run(
            [program, "-C", str(vault), "ls-files", "--unmerged"], capture_output=True,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode != 0:
            return "Git can't read the state of the vault"
        if result.stdout.strip():
            return "The vault has unresolved conflicts"
    return None


def unfinished_operation(vault: Path) -> str | None:
    git = _git_folder(vault)
    if git is None:
        return None
    for name, operation in _UNFINISHED.items():
        if (git / name).exists():
            return f"The vault has an unfinished {operation}"
    return None


def _git_folder(vault: Path) -> Path | None:
    for folder in (vault, *vault.parents):
        git = folder / ".git"
        if git.is_dir():
            return git
        if git.is_file():       # a worktree or submodule: the file points to the real folder
            target = Path(git.read_text("utf-8").removeprefix("gitdir:").strip())
            return winfs.plain(os.path.abspath(folder / target))
    return None
