import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from desktop_cleaner import winfs


@dataclass
class Subject:
    name: str
    vault: str = ""             # folder with the labs, relative to the vault
    uni: str = ""               # folder name in UNI
    aliases: list[str] = field(default_factory=list)
    lab_words: list[str] = field(default_factory=lambda: ["Lab"])
    order: str = "number"       # "index": the index table gives the order of labs in time
    uni_lab_folders: bool = True
    index: str = ""             # index note, relative to the vault folder of the subject

    def __post_init__(self):
        self.vault = self.vault or self.name
        self.uni = self.uni or self.name
        self.index = self.index or f"{Path(self.vault).name}.md"


@dataclass
class Settings:
    vault: Path
    desktop: Path = None
    uni: Path = None
    personal: Path = None
    subjects: list[Subject] = field(default_factory=list)

    def __post_init__(self):
        self.vault = Path(self.vault)
        self.desktop = Path(self.desktop) if self.desktop else winfs.desktop_folder()
        self.uni = Path(self.uni) if self.uni else self.desktop / "UNI"
        self.personal = (Path(self.personal) if self.personal
                         else Path.home() / "Documents" / "From Desktop")

    @property
    def leftovers(self) -> Path:
        return self.desktop / "_do_usuniecia"

    @classmethod
    def load(cls, file: Path) -> "Settings":
        data = json.loads(Path(file).read_text("utf-8"))
        unknown = set(data) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
        data["subjects"] = [Subject(**s) for s in data.get("subjects", [])]
        return cls(**data)

    def save(self, file: Path) -> None:
        file = Path(file)
        file.parent.mkdir(parents=True, exist_ok=True)
        temporary = file.with_suffix(".tmp")
        data = asdict(self)
        if self.desktop == winfs.desktop_folder():
            del data["desktop"]     # Windows can move it, for example to OneDrive
        text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        temporary.write_text(text, "utf-8")
        os.replace(temporary, file)


def check_places(settings: Settings) -> list[str]:
    """Problems that must stop a scan. An unreadable vault that looked empty would turn
    every file with a copy into a question, or worse."""
    problems = []
    for label, place in (("Desktop", settings.desktop), ("UNI", settings.uni),
                         ("Vault", settings.vault)):
        try:
            entries = os.listdir(winfs.long(place))
        except OSError as error:
            problems.append(f"{label} folder can't be read: {place} ({error.strerror})")
            continue
        if label == "Vault" and not entries:
            problems.append(f"Vault folder is empty: {place}")
    # Real paths: a junction can lead to the same folder under another name.
    desktop, uni, vault, personal = (
        winfs.real(p) for p in (settings.desktop, settings.uni, settings.vault, settings.personal))
    for label, place in (("Vault", vault), ("Personal folder", personal)):
        if winfs.is_inside(place, desktop):
            problems.append(f"{label} must not be inside the Desktop: {place}")
    for label, place in (("the vault", vault), ("UNI", uni)):
        if winfs.is_inside(personal, place):
            problems.append(f"Personal folder must not be inside {label}: {personal}")
    if winfs.real(settings.leftovers) != desktop / settings.leftovers.name:
        problems.append(f"{settings.leftovers} is a link to another place. Remove the link first")
    for label, place in (("Vault", vault), ("UNI", uni)):
        if winfs.is_inside(desktop, place):
            problems.append(f"The Desktop must not be inside {label}: {place}")
    if winfs.is_inside(uni, desktop) and uni.parent != desktop:
        problems.append(f"UNI must be directly on the Desktop or outside of it: {uni}")
    if not os.path.exists(personal.anchor):
        problems.append(f"Personal folder is on a drive that is not available: {personal}")
    return problems


def discover_subjects(settings: Settings) -> list[Subject]:
    return [Subject(entry.name) for entry in sorted(settings.vault.iterdir())
            if entry.is_dir() and not entry.name.startswith((".", "_"))]
