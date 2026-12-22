# Desktop Cleaner: specification

The only source of truth for what the app must do. Paths and names here are made up; the real ones are in `LOCAL.md` (not committed). Changing this file needs the owner's OK.

## 1. Purpose

A Windows desktop app for a student whose Desktop fills up with task sheets, reports, code, screenshots and ZIPs. It scans the Desktop, compares every file with the notes vault and the `UNI` folder, proposes where each file should go, asks only about the ones it is unsure of, and tidies up after one click.

**A file that exists nowhere else must never be lost.** When speed or convenience conflicts with that, safety wins.

## 2. Hard rules

- **H1.** Never permanently delete anything. Leftovers go to `Desktop\_do_usuniecia`. Emptying that folder is a separate button that sends it to the Recycle Bin after a confirmation. The one permitted removal is the source of a move between drives, after its copy is verified (section 8.2).
- **H2.** Never overwrite a file. When the owner chooses to replace an older version, the old one goes to the backup folder first. Index notes are edited only after a backup of the note.
- **H3.** Every copy is verified by SHA-256 before its source is moved.
- **H4.** Nothing on disk changes until the owner has seen the plan and clicked **Clean up**. The app's own data folder is the only exception.
- **H5.** A file may be proposed as a leftover without asking only if one of these holds. Everything else that would become a leftover is a question.
  - An identical copy (same SHA-256) is in the vault or `UNI`.
  - The same text is in the vault or `UNI` and only the line endings differ (section 5.2).
  - It matches a junk rule (section 5.4).
- **H6.** The app never runs a Git command that changes anything.
- **H7.** Development never writes to the real Desktop, `UNI` or vault. Tests use temporary folders. Read-only scans of the real folders are fine.

## 3. Places

| Place | Example | Role |
|---|---|---|
| Desktop | `C:\Users\student\Desktop` | What gets cleaned. Afterwards holds only `UNI` and, if needed, `_do_usuniecia`, plus protected and skipped items |
| UNI | `C:\Users\student\Desktop\UNI` | Working files for upcoming classes, one folder per subject |
| Vault | `D:\Notes\UNI` | Permanent archive: an Obsidian vault and a Git repository, one folder per subject |
| Personal folder | `C:\Users\student\Documents\From Desktop` | Where non-university files go. Outside the Desktop |
| App data | `%LOCALAPPDATA%\DesktopCleaner` | Settings, journal, cache, backups |

- Paths live in the settings file, because the owner has two computers. The Desktop location comes from Windows, because OneDrive can redirect it. On first start the app asks for the vault and proposes the rest.
- A missing or unreadable place is an error shown before scanning, never treated as an empty folder.

### 3.1 Vault structure

- Labs: `<subject>/Lab N - topic/`, sometimes without a topic, sometimes with subfolders such as `Zad1`. Teachers' materials: `<subject>/Materiały/`.
- A subject may keep labs in a subfolder and number them differently, such as `Fizyka 2/Laboratoria/Ćw 5 - topic/`.
- `UNI` spells the same lab differently: `AOK\LAB6`, `SO\Lab8`, `PO\lab5`, `SWB\lab3swb`. A subject folder may have another name in `UNI` than in the vault. Settings hold this mapping and each subject's lab pattern.
- Each subject has an index note, such as `SO/SO.md`. Some contain a table with one row per lab and links to its files. Links inside tables escape the pipe: `[[path\|label]]`.
- Names are compared in Unicode NFC, ignoring case. Notes are read and written as UTF-8, keeping their line endings.

## 4. What is scanned

- Every file on the Desktop, including files inside loose folders and ZIPs. A ZIP inside a ZIP is treated as one file. A damaged or password-protected ZIP is a question.
- The vault and `UNI` are indexed by SHA-256, skipping `.git`, `.obsidian` and `.trash`. Files inside ZIPs in the vault or `UNI` do not count as copies.
- Hashes are cached by path, size and modification time. The cache only speeds up the plan: before a file is moved, it and the copy that justifies the move are hashed again.

**Never touched:** existing `UNI` contents, `_do_usuniecia`, `desktop.ini`, shortcuts (`.lnk`, `.url`), Office lock files (`~$*`), links to other folders, cloud files not downloaded to this computer, and files open in another program. Skipped open files are listed in the summary.

**Inside a loose folder**, `desktop.ini` and shortcuts travel with the folder. A folder with a shortcut is never a leftover without asking. A folder containing an open file is skipped as a whole.

## 5. How the app decides

### 5.1 Situations

The first matching row wins.

| # | Situation | Proposal |
|---|---|---|
| S1 | Identical copy in the vault or `UNI`, even under another name | Leftover. Show where the copy is. If the lab is recent and the file is missing in its `UNI` folder, offer `UNI` as the other choice |
| S2 | Same text, only line endings differ | Leftover, labelled "Same text, different line endings". Show where the copy is |
| S3 | Junk (5.4) | Leftover |
| S4 | ZIP or ordinary folder where every file already has a copy (S1, S2) | Leftover |
| S5 | Project folder (5.5) with new content | **Ask**, one card for the folder: whole folder to `UNI`, plus sources, reports and screenshots to the vault |
| S6 | ZIP or folder with at least one file that exists nowhere else | **Ask.** Label "Only copy" and list those files |
| S7 | Over 50 MB | Never to the vault. University-related: offer `UNI`. Otherwise **ask** |
| S8 | Same name as a file at the vault destination, different content | **Ask.** Show both dates and sizes and which is newer: replace, keep both, or leftover |
| S9 | Same text as another file but different bytes, such as two printouts | **Ask** (5.6). Recommend keeping one |
| S10 | University file not in the vault, clear subject and lab | Copy to the vault. Also move to `UNI` if the lab is recent (5.3), otherwise the original becomes a leftover |
| S11 | Clear subject and lab number, but the vault has no folder for that lab | **Ask** once per lab: suggest `Lab N - topic`, editable. All files of that lab follow the answer. The folder is created in the vault and, if missing, in `UNI` |
| S12 | Not a university file, no other copy | **Ask.** Recommend the personal folder; also offer keeping it on the Desktop, or leftover |
| S13 | Subject, lab or purpose unclear | **Ask** |

- A match between two Desktop items is not a safe copy, because both could end up as leftovers.
- Names count as the same if they differ only in case, spaces, `_` and `-`, or a browser's ` (1)` suffix.
- If several folders fit, such as two folders for Lab 3, **ask** which one.

### 5.2 Line endings

Git can rewrite LF as CRLF, so the same source file has different bytes in the vault. For known text types (source code, `.txt`, `.md`, `.log`, `.html`, `.json`, `.pm` and similar) two files are the same if they match after CRLF becomes LF. `.sh` is excluded, because a script with CRLF can fail on Linux: it stays a question (S8 or S13).

### 5.3 Recent labs

A lab is recent if it is one of the two latest labs of its subject in the vault, or newer. "Latest" means the highest numbers. If a subject's numbers are not in order of time, as in a physics lab where exercise 41 comes before 5, a setting makes the last two rows of the index table count instead.

### 5.4 Junk

- Empty files.
- Program installers: `.msi`, `.msix`, or an `.exe` with `setup` or `install` in its name and no source file beside it.
- An `.exe` or `.o` with a source file of the same name beside it.

### 5.5 Project folders

A folder with Keil (`.uvproj`), Proteus (`.pdsprj`) or VS Code (`.vscode`) files. It is never split up: the whole folder goes to `UNI` unchanged. Only sources, reports and screenshots are copied to the vault, not generated files or backups.

### 5.6 Copies of the same document

- PDF, DOCX and similar files are the same document if their extracted text matches after whitespace is normalized.
- They share one card: choose which one to keep and its name. The rest become leftovers.
- A PDF without readable text joins the group only as "possibly the same", if the lab and page count match. The card says that the app could not read it.
- The kept file then follows S10.

### 5.7 Finding the subject and lab

1. File name, such as `AOK_Lab6_GROUP_00_sprawozdanie.pdf` or `PO lab5 zad1 v3.docx`.
2. Text of PDF, DOCX, PPTX, ODT and source files.
3. Similar files already in the vault.

Teaching material goes to `Materiały`; reports, task sheets and code go to the lab folder. Weak or conflicting evidence means **ask**, not guess. Every proposal has a one-line reason in plain words.

### 5.8 Better names

For a meaningless name, such as `4564564.pdf`, suggest one in the style of the files around its destination. The owner can edit it. Characters Windows does not allow are rejected.

### 5.9 Name taken at the destination

Identical content: nothing to copy. Different content: S8 in the vault; in `UNI`, `_do_usuniecia` and the personal folder a number is added, such as `name (2).pdf`.

## 6. Remembered answers

- "Do this for similar files next time" stores the situation, file type, subject and name pattern together with the answer. Settings lists remembered answers and can delete them.
- They never override the hard rules. A remembered "leftover" only preselects the answer for a file without a copy; the question is still asked. A remembered "replace" applies only when the Desktop file is newer.

## 7. The window

One window, in English, three steps. Before the first scan it is empty: no sample data.

1. **Scan.** One big button, with progress while it works.
2. **Review.**
   - Questions first, one card per file or group: a preview (image, first PDF page or first lines of text), the reason, 2–4 answer buttons with the recommended one marked, and the checkbox "Do this for similar files next time".
   - Below, the certain proposals grouped by destination: *Vault + UNI*, *Vault*, *UNI*, *Leftovers*. Any destination can be changed and any file excluded.
   - **Clean up** is disabled until every question is answered or skipped. Skipped files stay on the Desktop.
3. **Done.** What moved where, what was skipped and why, missing index links, and the buttons **Undo**, **Open leftovers** and **Send leftovers to Recycle Bin**.

On an ordinary day with no questions that is two clicks: **Scan**, then **Clean up**. The window stays responsive while working. Only one copy of the app runs at a time.

## 8. Cleaning up

### 8.1 Before starting

- Check free space on every drive involved.
- If the vault has an unfinished merge, rebase or conflicts, do not write to it. Files that need the vault stay on the Desktop with that reason; the rest is still allowed.
- If Obsidian is not running, remind the owner to open it so that the vault syncs.

### 8.2 Each file

- Order: copy, verify the hash, then move the original.
- Check again right before acting. If the file changed since the scan, or the copy that made it a leftover is gone, leave it alone and list it.
- A copy is written under a temporary name and gets its final name only after verification, without overwriting.
- Moving between drives: copy, verify, then remove the source.
- One failed file does not stop the others. It stays where it was and appears in the summary.

### 8.3 Journal and recovery

- Every action is written to a journal file, flushed to disk, before it happens, and marked done afterwards.
- If the app finds an unfinished cleanup on start, it offers to finish or undo it. No new scan starts before that.

### 8.4 Undo

- Reverses the last cleanup, newest action first, and restores the exact starting state: paths, contents and modification times.
- Copies the cleanup created are moved to the backup folder, not deleted. Folders it created are removed only if empty.
- If a file has changed since then, leave it alone and say so.
- Index notes are reverted unless they have changed since.
- Leftovers already sent to the Recycle Bin cannot be undone by the app. The confirmation says this beforehand, and Undo restores the rest and lists them.

### 8.5 Index notes

After adding a file to a lab folder, add a link to that lab's row, but only if exactly one row matches and the link is not there yet. Otherwise leave the note alone and list the missing link in the summary.

### 8.6 Recycle Bin

If Windows cannot put the leftovers in the Recycle Bin, for example because they are too big for it, the app refuses and says so instead of deleting.

## 9. Technology

- Python 3.12 or newer from python.org. Packages: `PySide6`, `send2trash`, `pypdf`, `pytest`, `pyinstaller`. Any other needs the owner's OK.
- Scanning, deciding and file moving are separate from the window and testable without it.
- Must handle paths longer than 260 characters.
- Code comments: short, few, only where the intent or an invariant is not obvious.

## 10. Main test case

Recreated in temporary folders with small made-up files.

| On the Desktop | Situation | Expected |
|---|---|---|
| `AOK_Lab6_GROUP_00_sprawozdanie.pdf` | Not in the vault | Vault `AOK/Lab 6 - WinDLX arytmetyka/` + `UNI\AOK\LAB6` |
| `Etapy potoku.pdf` | Not in the vault, teaching material | Vault `AOK/Materiały/` + `UNI\AOK\LAB6` |
| `Lab6.1.pdf`, `4564564.pdf`, `lab6.pdf` | Three printouts of one task sheet, different bytes; `lab6.pdf` has no readable text | Ask. After the answer one is kept as `Zadanie Lab6.pdf` in vault Lab 6 + `UNI\AOK\LAB6`, two are leftovers |
| `sprawozdanie_muteksy.docx` | Not in the vault | Vault `SO/Lab 8 - muteksy/` + `UNI\SO\Lab8` |
| `sprawozdanie_watki.docx` | Newer than the vault file of the same name | Ask. On "replace", the old version goes to backup |
| `semafory.pdf` | Identical copy in the vault, needed for the next lab | Leftover, with `UNI\SO\Lab9` offered as the other choice |
| `PO lab5 zad1 v3.docx` | In the vault as `PO_lab5_zad1_v3.docx` | Leftover |
| `main1.cpp`, `main1.exe` | Source is in the vault, `.exe` built from it | Both leftovers |
| `PO_lab5.zip`, folder `Zad1` | Same older code in both, exists nowhere else | Ask, labelled "Only copy" |
| `ExampleBrowserSetup-1.0.exe` | Installer | Leftover |
| `UNI`, `desktop.ini`, a `.lnk` shortcut | Protected | Untouched |

## 11. Done when

- [ ] The main test case passes.
- [ ] A test proves that after a cleanup every original file's content still exists in the vault, `UNI`, the leftovers, the backup folder, the personal folder or on the Desktop.
- [ ] A test proves that Undo restores the exact starting state, including after a cleanup interrupted halfway.
- [ ] Tests cover Polish characters, a name already taken at the destination, a locked file, and moving between drives (simulated as copy, verify, remove).
- [ ] The packaged app starts with a double-click, without a terminal, and completes a dry run on the real folders.
- [ ] No existing test was changed without permission, and the reviewer's critical findings are fixed.
- [ ] `PROGRESS.md` is up to date, the public repository matches the final version, and a search of its whole history finds no private word.
- [ ] A short `README.md` says how to start the app, where its backups are, and how to undo.

## 12. Not in this version

Thinning out old files in `UNI`, cleaning Downloads, scheduled runs, AI calls, cloud features, other themes and languages. Extras are suggested at the end, not built.
