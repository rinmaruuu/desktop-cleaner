"""What a cleanup is about to do and has done. Every line reaches the disk before the action."""

import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path


class JournalError(Exception):
    pass


class Journal:
    def __init__(self, file: Path, header: dict):
        self.file, self.header = file, header
        self._actions: list[dict] = []
        self.jobs: dict[int, str] = {}      # finished job -> why it was left alone, or ""
        self.marks: dict[str, object] = {}
        self._unusable = False

    @property
    def id(self) -> str:
        return self.file.stem

    @classmethod
    def create(cls, folder: Path, header: dict) -> "Journal":
        folder.mkdir(parents=True, exist_ok=True)
        # Numbered, because the clock can go back.
        number = max(map(_number, folder.glob("*.jsonl")), default=0) + 1
        time = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        journal = cls(folder / f"{number:06}-{time}.jsonl", header)
        journal._write({"header": header})
        return journal

    @classmethod
    def open(cls, file: Path) -> "Journal":
        data = file.read_bytes()
        end = data.rfind(b"\n") + 1
        if end < len(data):
            # The app died while writing this line, so the action it announces never began.
            with file.open("r+b") as handle:
                handle.truncate(end)
        journal = None
        for line in data[:end].splitlines():
            try:
                record = json.loads(line)
                if journal is None:
                    journal = cls(file, record["header"])
                else:
                    journal._apply(record)
            except (ValueError, KeyError, IndexError, TypeError) as error:
                raise JournalError(f"The journal is damaged: {file}") from error
        if journal is None:
            raise JournalError(f"The journal is empty: {file}")
        return journal

    @classmethod
    def newest_first(cls, folder: Path) -> "Iterator[Journal]":
        for file in sorted(folder.glob("*.jsonl"), key=_number, reverse=True):
            # Without a complete first line nothing was done.
            if b"\n" in file.read_bytes():
                yield cls.open(file)

    @classmethod
    def latest(cls, folder: Path) -> "Journal | None":
        return next(cls.newest_first(folder), None)

    @property
    def started(self) -> datetime:
        return datetime.strptime(self.id.split("-", 1)[1], "%Y%m%d-%H%M%S").replace(tzinfo=UTC)

    def begin(self, job: int, op: str, **details) -> dict:
        n = len(self._actions)
        self._write({"begin": {"n": n, "job": job, "op": op, **details}})
        return self._actions[n]

    def created(self, action: dict, identity: list[int]) -> None:
        self._write({"created": action["n"], "id": identity})

    def done(self, action: dict) -> None:
        self._write({"done": action["n"]})

    def reverted(self, action: dict) -> None:
        self._write({"reverted": action["n"]})

    def finish_job(self, job: int, left_alone: str = "") -> None:
        self._write({"job": job, "left_alone": left_alone})

    def mark(self, name: str, value: object = True) -> None:
        self._write({"mark": name, "value": value})

    def actions(self, job: int) -> list[dict]:
        return [a for a in self._actions if a["job"] == job]

    @property
    def ended(self) -> bool:
        return bool(self.marks.get("ended"))

    def _write(self, record: dict) -> None:
        if self._unusable:
            raise JournalError(f"The journal can't be written: {self.file}")
        line = json.dumps(record, ensure_ascii=False) + "\n"
        size = self.file.stat().st_size if self.file.exists() else 0
        try:
            with self.file.open("ab") as file:
                file.write(line.encode("utf-8", "surrogatepass"))
                file.flush()
                os.fsync(file.fileno())
        except OSError:
            self._take_back(size)
            raise
        if "header" not in record:
            self._apply(record)

    def _take_back(self, size: int) -> None:
        """Half a line, or one that was never applied, would spoil everything after it."""
        try:
            with self.file.open("r+b") as file:
                file.truncate(size)
                os.fsync(file.fileno())
        except OSError as error:
            self._unusable = True
            raise JournalError(f"The journal can't be written: {self.file}") from error

    def _apply(self, record: dict) -> None:
        if "begin" in record:
            self._actions.append({**record["begin"], "done": False, "reverted": False})
        elif "created" in record:
            self._actions[record["created"]]["created"] = record["id"]
        elif "done" in record:
            self._actions[record["done"]]["done"] = True
        elif "reverted" in record:
            self._actions[record["reverted"]]["reverted"] = True
        elif "job" in record:
            self.jobs[record["job"]] = record["left_alone"]
        else:
            self.marks[record["mark"]] = record["value"]


def _number(file: Path) -> int:
    first = file.stem.split("-")[0]
    return int(first) if first.isdecimal() else 0
