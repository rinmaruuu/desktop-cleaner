"""Answers the owner asked to use again for similar files."""

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from desktop_cleaner.decide import Option, Proposal
from desktop_cleaner.names import pattern

_KEEP_ONE = "Keep one of them"


@dataclass(frozen=True)
class Rule:
    situation: str
    suffix: str
    subject: str
    pattern: str
    answer: str
    example: str = ""

    def same_files(self, other: "Rule") -> bool:
        return (self.situation, self.suffix, self.subject, self.pattern) == (
            other.situation, other.suffix, other.subject, other.pattern)


class Memory:
    def __init__(self, file: Path):
        self._file = file
        self.rules: list[Rule] = []
        try:
            self.rules = [Rule(**rule) for rule in json.loads(file.read_text("utf-8"))]
        except (OSError, ValueError, TypeError):
            pass        # losing the answers only means that the app asks again

    def add(self, proposal: Proposal, option: Option) -> None:
        new = _rule(proposal, _answer(proposal, option))
        self.rules = [r for r in self.rules if not r.same_files(new)] + [new]
        self._save()

    def delete(self, rule: Rule) -> None:
        self.rules.remove(rule)
        self._save()

    def find(self, proposal: Proposal) -> int | None:
        """The option that was chosen for similar files."""
        wanted = _rule(proposal, "")
        rule = next((r for r in self.rules if r.same_files(wanted)), None)
        if rule is None:
            return None
        if rule.answer == _KEEP_ONE:
            return proposal.recommended
        return next((i for i, o in enumerate(proposal.options)
                     if _answer(proposal, o) == rule.answer), None)

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._file.with_suffix(".tmp")
        text = json.dumps([asdict(rule) for rule in self.rules], ensure_ascii=True, indent=2)
        temporary.write_text(text, "utf-8")
        os.replace(temporary, self._file)


def _rule(proposal: Proposal, answer: str) -> Rule:
    name = proposal.items[0].name
    stem, suffix = pattern(name)
    return Rule(proposal.situation, suffix, proposal.subject, stem, answer, name)


def _answer(proposal: Proposal, option: Option) -> str:
    # In a group the labels hold file names, and next time those will be different.
    if len(proposal.items) > 1 and option.label in {f"Keep {i.name}" for i in proposal.items}:
        return _KEEP_ONE
    return option.label
