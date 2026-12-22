"""The plan as plain text."""

from desktop_cleaner.decide import Proposal, Target
from desktop_cleaner.plan import Plan
from desktop_cleaner.settings import Settings

_GROUPS = ("Vault + UNI", "Vault", "UNI", "Leftovers")


def format_plan(plan: Plan, settings: Settings) -> str:
    lines = [f"Desktop: {settings.desktop}", ""]
    lines.append(f"QUESTIONS ({len(plan.questions)})")
    for number, proposal in enumerate(plan.questions, 1):
        lines += _question(number, proposal, settings)
    for group in _GROUPS:
        proposals = [p for p in plan.certain if p.group == group]
        if proposals:
            lines += ["", f"{group.upper() if group == 'UNI' else group} ({len(proposals)})"]
        for proposal in proposals:
            lines += _certain(proposal, settings)
    if plan.skipped:
        lines += ["", f"SKIPPED ({len(plan.skipped)})"]
        lines += [f"  {s.path.name}: {s.reason}" for s in plan.skipped]
    if plan.unreadable:
        lines += ["", f"COULD NOT BE CHECKED IN THE VAULT OR UNI ({len(plan.unreadable)})"]
        lines += [f"  {path}" for path in plan.unreadable]
    if not plan.proposals:
        lines += ["", "The Desktop is already tidy."]
    return "\n".join(lines + ["", "Nothing was changed."])


def _question(number: int, proposal: Proposal, settings: Settings) -> list[str]:
    label = f"  [{proposal.label}]" if proposal.label else ""
    lines = ["", f"  {number}. {', '.join(i.name for i in proposal.items)}{label}",
             f"     {proposal.reason} ({proposal.situation})"]
    if proposal.only_copies:
        shown = proposal.only_copies[:8]
        more = len(proposal.only_copies) - len(shown)
        lines.append(f"     Exists nowhere else: {', '.join(shown)}"
                     + (f" and {more} more" if more else ""))
    if proposal.new_folder:
        lines.append(f"     New folder: {_short(proposal.new_folder, settings)}")
    for index, option in enumerate(proposal.options):
        mark = "*" if index == proposal.recommended else " "
        lines.append(f"     {mark} {option.label}")
        for item, target in zip(proposal.items, option.targets):
            places = _places(target, settings)
            if places and not target.leftover or target.vault:
                name = f"{item.name}: " if len(proposal.items) > 1 else ""
                lines += [f"         {name}{place}" for place in places]
    return lines


def _certain(proposal: Proposal, settings: Settings) -> list[str]:
    lines = []
    for item, target in zip(proposal.items, proposal.options[proposal.recommended].targets):
        lines += [f"  {item.name}", f"     {proposal.reason} ({proposal.situation})"]
        if target.vault or target.uni:
            lines += [f"     -> {place}" for place in _places(target, settings)]
    for option in proposal.options[1:]:
        places = [p for t in option.targets for p in _places(t, settings)]
        lines.append(f"     or {option.label}: {', '.join(places)}")
    return lines


def _places(target: Target, settings: Settings) -> list[str]:
    places = []
    if target.replaces:
        places.append("the old version goes to the backup folder")
    places += [_short(path, settings) for path in (target.vault, target.uni, target.personal) if path]
    places += [f"{name} -> {_short(path, settings)}" for name, path in target.members]
    if target.leftover and target.vault:
        places.append("the original becomes a leftover")
    return places


def _short(path, settings: Settings) -> str:
    for label, root in (("Vault", settings.vault), ("UNI", settings.uni)):
        if path.is_relative_to(root):
            return f"{label}\\{path.relative_to(root)}"
    return str(path)
