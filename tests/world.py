"""A made-up vault, UNI and Desktop: the main test case from SPEC.md, section 10."""

import os
from pathlib import Path

from desktop_cleaner.settings import Settings, Subject
from tests.documents import archive, docx, pdf

SUBJECTS = [
    Subject("AOK"), Subject("PO"), Subject("SO"), Subject("SWB"), Subject("Bazy danych"),
    Subject("Fizyka 2", vault="Fizyka 2/Laboratoria", uni="Fiz Laby", lab_words=["Ćw", "LabFiz"],
            order="index", uni_lab_folders=False),
]
DAY = 86400
NOW = 1_797_900_000     # 22 December 2026

TASK_SHEET = ("Laboratorium 6 WinDLX\nZadanie do wykonania\nNapisz program w asemblerze DLX, ktory "
              "sumuje elementy wektora.\nUzyj petli oraz rejestrow R1 i R2.")
OLD_CODE = "// Sklep, pierwsza wersja\n#include <vector>\nclass Sklep { int produkty; };\n"
CODE = ("#include <iostream>\n#include <vector>\nclass ProduktSpozywczy {};\n"
        "class Sklep { std::vector<ProduktSpozywczy*> produkty; };\nint main() {}\n")
SEMAPHORES = pdf("Semafory IPC\nsemget semop semctl\nPamiec dzielona shmget shmat")
PO_TASK = docx("Zadanie 1: Sklep", "Zaimplementuj klasy wedlug diagramu: Sklep, Dostawca, Chleb.")

AOK_NOTE = """---
przedmiot: Architektura i organizacja komputerów
---
# AOK

Od Lab 5: **WinDLX**, symulator potokowego procesora DLX.

## Laby
| Lab | Temat | Sprawozdanie | Pliki |
|---|---|---|---|
| 4 | Mikroprogramy rozkazów logicznych i skoków | | |
| 5 | WinDLX, testowanie rozkazów | [[AOK/Lab 5 - WinDLX/AOK_Lab5_GROUP_00_sprawozdanie.pdf\\|PDF]] | |
| 6 | WinDLX, pętle po wektorze | | [[AOK/Lab 6 - WinDLX arytmetyka/LAB6.S\\|LAB6.S]] |
"""
SO_NOTE = """---
przedmiot: Systemy operacyjne
---
# SO

## Laby
| Lab | Temat | Pliki |
|---|---|---|
| 6 | Wątki `pthread`, liczby pierwsze | [[SO/Lab 6 - wątki/pierwsze.c\\|pierwsze.c]] |
| 7 | Sygnały, `signal` i `pause()` | |
| 8 | Muteksy, kopiowanie pliku trzema wątkami | |
| 9 | Semafory IPC i pamięć dzielona | [[SO/Lab 9 - semafory/semafory.pdf\\|semafory]] |
""".replace("\n", "\r\n")
PO_NOTE = """---
przedmiot: Programowanie obiektowe
---
# PO

| Zadanie | Temat | Pliki |
|---|---|---|
| Lab 4 zad 1 | Relacje między obiektami, Parking i Bilet | |
| Lab 5 zad 1 | Klasy według diagramu: Sklep, Dostawca | [[PO/Lab 5 - Sklep/Zad1/main1.cpp\\|main1.cpp]] |
| Lab 5 zad 2 | Bajka obiektowo | |
"""
PHYSICS_NOTE = """---
przedmiot: Fizyka 2
---
| Nr | Temat | Sprawozdanie |
|---|---|---|
| 41 | Krążek Maxwella | |
| 5 | Drgania wahadeł sprzężonych | |
"""

VAULT = {
    "_Claude.md": "Zasady",
    ".git/HEAD": "ref: refs/heads/main",
    "AOK/AOK.md": AOK_NOTE,
    "AOK/Lab 4/lab4PM.txt": "RAPS RAE LR RR mikroprogram skoki",
    "AOK/Lab 5 - WinDLX/ADD.S": "ADD R3, R1, R2\nTRAP 0\n",
    "AOK/Lab 5 - WinDLX/Zadanie Lab5.pdf": pdf("Laboratorium 5 WinDLX\nZadanie\nPrzetestuj rozkazy"),
    "AOK/Lab 5 - WinDLX/AOK_Lab5_GROUP_00_sprawozdanie.pdf": pdf("Sprawozdanie WinDLX rozkazy"),
    "AOK/Lab 6 - WinDLX arytmetyka/LAB6.S": "LW R1, wektor(R2)\nADD R3, R3, R1\nTRAP 0\n",
    "AOK/Lab 6 - WinDLX arytmetyka/Lab 6 - WinDLX arytmetyka.md":
        "Pętla po wektorze w WinDLX: suma elementów, rejestry, zależności danych w potoku DLX.",
    "AOK/Materiały/Lab5 - WinDLX wprowadzenie.pdf":
        pdf("WinDLX wprowadzenie\nPotok procesora DLX: etapy IF ID EX MEM WB"),
    "SO/SO.md": SO_NOTE,
    "SO/Lab 6 - wątki/pierwsze.c": "#include <pthread.h>\nint main() { pthread_create(); }\n",
    "SO/Lab 6 - wątki/sprawozdanie_watki.docx": docx("Sprawozdanie: wątki", "Wersja robocza"),
    "SO/Lab 7 - sygnały/sygnaly.c": "#include <signal.h>\nint main() { pause(); }\n",
    "SO/Lab 8 - muteksy/kopiuj.c": "pthread_mutex_lock(&muteks);\npthread_mutex_unlock(&muteks);\n",
    "SO/Lab 8 - muteksy/muteksy.pdf": pdf("Muteksy\npthread mutex lock unlock trylock"),
    "SO/Lab 9 - semafory/semafory.pdf": SEMAPHORES,
    "PO/PO.md": PO_NOTE,
    "PO/Lab 4 - Relacje/Zad1/main1.cpp": "class Bilet {};\nclass Parking {};\r\n",
    "PO/Lab 5 - Sklep/Zad1/main1.cpp": CODE.replace("\n", "\r\n"),
    "PO/Lab 5 - Sklep/Zad2/main2.cpp": "class Swinka {};\nclass Wilk {};\n",
    "PO/Materiały/PO_lab4_zad1_v3.docx": docx("Zadanie 1: Parking"),
    "PO/Materiały/PO_lab5_zad1_v3.docx": PO_TASK,
    "SWB/SWB.md": "Mikrokontroler 8051, Keil, Proteus, przyciski i diody.",
    "SWB/Lab 3/main.c": "#include <REGX52.H>\nvoid timer0() interrupt 1 { P1 = 0xFF; }\n",
    "Bazy danych/Bazy danych.md": "Relacje, normalizacja, SQL, projekt.",
    "Bazy danych/Materiały/w. 06 - SQL.pdf": pdf("SQL SELECT JOIN GROUP BY HAVING"),
    "Fizyka 2/Laboratoria/Laboratoria.md": PHYSICS_NOTE,
    "Fizyka 2/Laboratoria/Materiały/Karta.pdf": pdf("Niepewnosc pomiaru, karta tytulowa"),
    "Fizyka 2/Laboratoria/Ćw 41 - Krążek Maxwella/LabFiz_41.pdf": pdf("Krazek Maxwella energia"),
    "Fizyka 2/Laboratoria/Ćw 5 - Wahadła sprzężone/LabFiz_5.pdf": pdf("Wahadla sprzezone drgania"),
}
UNI = {
    "AOK/LAB4/lab4.pm": "PM",
    "PO/lab4/zad1/main1.cpp": "class Bilet {};\nclass Parking {};\n",
    "PO/lab5/zad1/main1.cpp": CODE,
    "SO/Lab7/signal.pdf": pdf("Sygnaly signal"),
    "SO/Lab9/notatki.txt": "semafory na zajecia",
    "SWB/lab3swb/LAB3.uvproj": "<Project/>",
    "Fiz Laby/Karta.pdf": pdf("Niepewnosc pomiaru, karta tytulowa"),
    "Bazy danych/Instalki/readme.txt": "x",
}
DESKTOP = {
    "AOK_Lab6_GROUP_00_sprawozdanie.pdf": pdf("Sprawozdanie Lab 6\nWinDLX suma wektora"),
    "Etapy potoku.pdf": pdf("Etapy potoku DLX\nIF ID EX MEM WB\nZaleznosci danych w WinDLX"),
    "Lab6.1.pdf": pdf(TASK_SHEET, note="first print"),
    "4564564.pdf": pdf(TASK_SHEET, note="second print"),
    "lab6.pdf": pdf("", note="scan"),
    "sprawozdanie_muteksy.docx": docx("Sprawozdanie: muteksy", "Kopiowanie pliku wątkami"),
    "sprawozdanie_watki.docx": docx("Sprawozdanie: wątki", "Wersja końcowa ze zrzutami"),
    "semafory.pdf": SEMAPHORES,
    "PO lab5 zad1 v3.docx": PO_TASK,
    "main1.cpp": CODE,
    "main1.exe": b"MZ built from main1.cpp",
    "PO_lab5.zip": archive({"Zad1/main1.cpp": OLD_CODE, "Zad1/Info.txt": "stara wersja"}),
    "Zad1/main1.cpp": OLD_CODE,
    "Zad1/Info.txt": "stara wersja",
    "ExampleBrowserSetup-1.0.exe": b"MZ installer",
    "desktop.ini": "[.ShellClassInfo]",
    "Example.lnk": b"L\0\0\0",
}


class World:
    def __init__(self, root: Path):
        self.root = root
        self.settings = Settings(
            vault=root / "Notes" / "UNI", desktop=root / "Desktop",
            personal=root / "Documents" / "From Desktop", subjects=SUBJECTS)
        for folder in (self.settings.vault, self.settings.uni):
            folder.mkdir(parents=True)

    @property
    def vault(self) -> Path:
        return self.settings.vault

    @property
    def uni(self) -> Path:
        return self.settings.uni

    @property
    def desktop(self) -> Path:
        return self.settings.desktop

    def put(self, base: Path, files: dict[str, bytes | str], age_days: float = 0) -> None:
        for name, data in files.items():
            path = base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
            os.utime(path, (NOW - age_days * DAY,) * 2)

    def with_archive(self) -> "World":
        self.put(self.vault, VAULT, age_days=20)
        self.put(self.uni, UNI, age_days=20)
        return self

    def with_desktop(self) -> "World":
        self.put(self.desktop, DESKTOP)
        return self

    def snapshot(self) -> dict[str, tuple]:
        """Every path with its contents and modification time."""
        return {str(p.relative_to(self.root)):
                (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
                for p in sorted(self.root.rglob("*"))}
