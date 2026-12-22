"""Helpers for the tests that really move files, always inside a temporary folder."""

import hashlib
from pathlib import Path

from desktop_cleaner.cleanup import Choice, build_jobs, run_cleanup
from desktop_cleaner.hashing import Cache
from desktop_cleaner.plan import make_plan


def plan_for(world):
    with Cache(world.root.parent / "cache" / "cache.db") as cache:
        return make_plan(world.settings, cache)


def answer(plan, answers=None, default="recommended"):
    """Answers by item name: an option label, None to skip, or the recommended option."""
    answers = answers or {}
    choices = []
    for proposal in plan.proposals:
        key = next((i.name for i in proposal.items if i.name in answers), None)
        wanted = answers[key] if key else default
        if wanted is None:
            choices.append(Choice(proposal, None))
        elif wanted == "recommended":
            choices.append(Choice(proposal, proposal.recommended))
        else:
            labels = [o.label for o in proposal.options]
            choices.append(Choice(proposal, labels.index(wanted)))
    return choices


def data_folder(world) -> Path:
    return world.root / "AppData"


def clean(world, answers=None, default="recommended", plan=None):
    plan = plan or plan_for(world)
    jobs = build_jobs(plan, answer(plan, answers, default), world.settings)
    return run_cleanup(jobs, world.settings, data_folder(world))


def contents(folder: Path) -> set[str]:
    return {hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


def look(world) -> tuple[dict, set[str], list[str]]:
    """The owner's files, all contents and the app's unfinished copies, read only once."""
    everything = world.snapshot()
    return ({path: state for path, state in everything.items() if not path.startswith("AppData")},
            {hashlib.sha256(state[0]).hexdigest() for state in everything.values() if state},
            [path for path in everything if "~dc-" in path])


def owner_files(world) -> dict:
    """The snapshot without the app's own data folder."""
    return {path: state for path, state in world.snapshot().items()
            if not path.startswith("AppData")}
