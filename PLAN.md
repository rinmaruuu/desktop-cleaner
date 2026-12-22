# Plan

Tasks are done in order, one at a time. For each: write tests from `SPEC.md`, see them fail for the right reason, write the code, run all tests, update `PROGRESS.md`, commit. Section numbers refer to `SPEC.md`.

**Stop after each phase and wait for the owner's OK.**

## Phase 0. Groundwork

| # | Task | How to check |
|---|---|---|
| 0.1 | Repository, ignore rules, private-word hook, project documents | Hook blocks a private word in content, file name and message |
| 0.2 | Owner approves `SPEC.md` and `PLAN.md` | OK in chat |

## Phase 1. Scan and plan, read-only

No code that can change files outside the app's data folder.

| # | Task | How to check |
|---|---|---|
| 1.1 | Virtual environment, packages, package skeleton, test setup | `pytest` runs; `python -m desktop_cleaner --help` works |
| 1.2 | Settings and places: Desktop from Windows, subject mapping, missing places (3) | Unit tests; the real paths are found |
| 1.3 | Names: NFC, equal names, lab and task numbers in all spellings (3.1, 5.1) | Table of examples, including Polish characters |
| 1.4 | Hashing, line-ending rule, vault and `UNI` index, cache (4, 5.2) | Second scan reads no unchanged file; `.sh` excluded |
| 1.5 | Desktop walk: protected, open and cloud files, folders, ZIPs, projects, long paths (4, 5.5) | One test per item, including a file really locked by another process |
| 1.6 | Text from PDF, DOCX, PPTX, ODT and source files (5.7) | Made-up documents; a PDF without text; a damaged file |
| 1.7 | Vault map: subjects, lab folders, matching `UNI` folders, recent labs (3.1, 5.3) | Both ways of ordering labs; two folders for one lab |
| 1.8 | Subject, lab and purpose from evidence, with reasons (5.7) | Clear, weak and conflicting examples |
| 1.9 | Decisions S1–S13 and junk (5.1, 5.4) | At least one test per row, plus two Desktop twins that are not safe copies |
| 1.10 | Document groups and better names (5.6, 5.8) | Three printouts from the main test case |
| 1.11 | `plan` command that prints proposals and reasons | Main test case gives the expected proposals (10); a test proves that scanning changes nothing |
| 1.12 | Run on the real Desktop, read-only | Compare with the owner. The Desktop is nearly empty now, so also show the plan for the main test case |

## Phase 2. Clean up and undo

| # | Task | How to check |
|---|---|---|
| 2.1 | Safe file operations: verified copy, move without overwriting, move between drives (8.2) | Taken name, changed source, wrong hash, full disk |
| 2.2 | Journal (8.3) | Every action is on disk before it happens; a half-written last line is handled |
| 2.3 | Cleanup: second check, order, one failure does not stop the rest (8.1, 8.2) | Copy that disappears after the scan; file locked midway |
| 2.4 | Vault guard: merge, rebase, conflicts (8.1) | Made-up repositories in each state |
| 2.5 | Index note links (8.5) | One, none and several matching rows; line endings kept |
| 2.6 | Undo (8.4) | Exact starting state; changed file left alone; changed note left alone |
| 2.7 | Recovery after a crash (8.3) | Stop the cleanup at **every** step in turn, then finish it, then undo it |
| 2.8 | Leftovers to the Recycle Bin (8.6) | Refusal when it does not fit; tests never use the real Recycle Bin |
| 2.9 | Main test case from scan to undo; nothing-is-lost test (11) | Both pass, also with randomly generated Desktops |
| 2.10 | Independent review by a subagent with only `SPEC.md` and the code | Findings shown by severity; each real bug gets a failing test, then a fix |

## Phase 3. The window

| # | Task | How to check |
|---|---|---|
| 3.1 | Window frame, background work, one copy at a time (7) | Window responds during a slow scan |
| 3.2 | First start and Settings: places, personal folder, remembered answers (3, 6) | Empty before the first scan; answers can be deleted |
| 3.3 | Scan step | Progress; clear error for a missing place |
| 3.4 | Question cards with previews | One test per kind of card; **Clean up** disabled until all are answered |
| 3.5 | Certain proposals: change destination, exclude | Changes reach the plan |
| 3.6 | Remembered answers (6) | Never turn an only copy into a leftover without asking |
| 3.7 | Done step: summary, Undo, leftovers buttons, Obsidian reminder | Confirmation text before the Recycle Bin |
| 3.8 | Unfinished cleanup on start (8.3) | Finish and undo both work from the window |
| 3.9 | Drive the real window with `QtTest` on a copy of the main test case | Screenshot of each step at normal and small size, checked by eye, fixed, shown to the owner |

## Phase 4. Packaging

| # | Task | How to check |
|---|---|---|
| 4.1 | `.exe` with PyInstaller | Starts with a double-click, no terminal window |
| 4.2 | Start menu shortcut | Created and tested from the owner's own terminal, because the development app sees a private copy of `%APPDATA%` |
| 4.3 | `README.md` | Start, backups, undo |
| 4.4 | Dry run of the packaged app on the real folders | Nothing outside the app's data folder changes |
| 4.5 | Second independent review | As in 2.10 |
| 4.6 | Search the whole Git history for private words | Nothing found |
| 4.7 | First real cleanup | Only after the owner's explicit OK |

## GitHub

Before the first push: the owner creates the empty public repository and approves the full list of files. After that, push after every finished task whose tests all pass. Never force-push.
