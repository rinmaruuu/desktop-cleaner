from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from desktop_cleaner.classify import Classifier
from desktop_cleaner.decide import Proposal, decide
from desktop_cleaner.desktop import Skipped, scan_desktop
from desktop_cleaner.hashing import Cache
from desktop_cleaner.index import CopyIndex
from desktop_cleaner.settings import Settings, check_places
from desktop_cleaner.vaultmap import VaultMap


class PlacesError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass
class Plan:
    proposals: list[Proposal] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)
    unreadable: list[Path] = field(default_factory=list)    # not checked in the vault or UNI
    index: CopyIndex = field(default_factory=CopyIndex)

    @property
    def questions(self) -> list[Proposal]:
        return [p for p in self.proposals if p.question]

    @property
    def certain(self) -> list[Proposal]:
        return [p for p in self.proposals if not p.question]


def make_plan(settings: Settings, cache: Cache,
              progress: Callable[[str, Path], None] = lambda step, path: None) -> Plan:
    problems = check_places(settings)
    if problems:
        raise PlacesError(problems)
    scan = scan_desktop(settings, cache, lambda path: progress("Desktop", path))
    index = CopyIndex.build({"vault": settings.vault, "uni": settings.uni}, cache,
                            lambda path: progress("Vault and UNI", path))
    vault = VaultMap.build(settings)
    classifier = Classifier(vault, index, cache)
    proposals = decide(scan.items, settings, index, vault, classifier, cache,
                       beside=[s.path.name for s in scan.skipped])
    return Plan(proposals, scan.skipped, index.unreadable, index)
