# Progress

**Now:** phase 4 is built and reviewed. The owner has to approve two things: the first push and the first real cleanup.
**Next:** the owner creates the empty public repository `desktop-cleaner` and approves the list of files; then push. Separately, 4.7 the first real cleanup.

## Done

- **0.1–0.2** Repository, ignore rules, private-word hook, documents. `SPEC.md` and `PLAN.md` approved.
- **1.1–1.11** Read-only scan and the `plan` command. 224 tests pass.
- **1.12** Run on the real Desktop: one question, 0.9 s, names, sizes and times unchanged.
- **2.1–2.9** Cleanup, journal, vault guard, index links, undo, crash recovery, Recycle Bin.
- **2.10** Independent review: 3 critical, 6 high, 10 medium and 6 low findings, all fixed. Each has a test in `tests/test_safety.py`. 481 tests pass.

- **3.1–3.9** The window: start, settings, scan, questions with previews, certain proposals, remembered answers, summary, undo, Recycle Bin, interrupted cleanup. 567 tests pass. Pictures of every step at 980×760 and 560×460 checked by eye.

- **4.1–4.4** Packaged app: opens in 1.8 s without a terminal. A scan of the real folders changed nothing on the Desktop or in the vault. Start menu shortcut and real settings created from the owner's terminal. README.
- **4.5** Second independent review: no critical, 2 high, 4 medium and 12 low findings, all fixed. Each has a test in `tests/test_second_review.py`. 619 tests pass. 240 random crash sequences on the final code lost nothing.
- **4.6** The whole Git history holds no private word.

## Code map

| Module | Role |
|---|---|
| `settings`, `winfs` | Places, subjects, Windows details (Desktop location, long paths, open files) |
| `names`, `text`, `hashing` | What a name says, text of documents, hashes with a cache |
| `index`, `vaultmap` | Safe copies; labs of each subject in the vault and `UNI` |
| `desktop`, `classify`, `decide`, `plan` | Items on the Desktop, subject and lab, S1–S13, all together |
| `report`, `cli` | The plan as text |
| `cleanup` | Runs the answered plan, one job per Desktop item; `run_cleanup`, `finish_cleanup`, `undo_last`, `pending` |
| `ops` | The only code that changes the owner's files |
| `journal`, `undo` | What was intended and done; putting it back |
| `review`, `remember` | The owner's answers and edited names; answers kept for next time. No Qt |
| `ui/window`, `ui/cards`, `ui/preview`, `ui/settings_page` | Pages of the window |
| `ui/app`, `ui/work`, `ui/style` | One copy of the app, work beside the window, look |
| `guard`, `notes`, `recycle` | State of the vault's Git, links in index notes, Recycle Bin limits |

`tests/world.py` builds the main test case. `Proposal`, `Option` and `Target` in `decide.py` are what the cleanup executes and the window shows.

## Checked on real documents (scripts in `local/`, not committed)

- `evaluate.py` hides each vault and `UNI` file in turn and guesses its place: 118 right, 126 become a question, 2 differ and both guesses are in fact right.
- `two_drives.py` moves made-up files between the real drives C: and D: and back: exact starting state, extra streams included.
- `replay_clean.py` cleans and undoes the same copies: nothing lost, exact starting state restored.
- `replay.py` repeats the cleanup of 22 December on temporary copies: every proposal matches what was done by hand.

## Decisions made while building

- A lab known only from similar text is always a question, because code for a new lab resembles the previous one.
- Vault dates come from Git syncs, so for an older Desktop file "Keep both" is recommended, not "Leftover".
- Teaching material without a lab number goes to `UNI` for the subject's newest lab.
- Files that need no question choose their names before questions do.
- A job succeeds as a whole or is put back. After a crash a half-done job is put back and started again.
- The journal records intentions; undo reads from the disk what really happened. Equal contents do not prove that the app made a file, so the journal also keeps its file ID.
- An undo with problems can be repeated, but it does not hold up new scans.
- If two Desktop files should replace the same vault file, the newest one does and the other stays.
- A copy whose source is gone is never removed, even when it looks unfinished.
- If the owner's file can't come back in an undo, its vault copy stays too.
- Index links are added after all files, as a job of their own.
- The Recycle Bin is refused also when it is too full, because Windows would then delete older things from it.
- A remembered answer that makes a leftover or replaces a newer file is never applied on its own: it only marks the recommended button.
- A remembered answer is saved when **Clean up** is clicked, not before.
- Previews read a file into memory and close it, so an open preview never blocks a move.
- An interrupted cleanup hides Settings until it is finished or undone.
- Journals are numbered; the time in their names is only for people.
- A cleanup that moved nothing does not count as the last one for Undo.
- A new lab folder in the vault is always a question, even if a similar answer was remembered.
- A name typed by the owner that is taken is shown as a problem, not numbered silently.
- Identical files that are both on the Desktop, such as `a.pdf` and `a (1).pdf`, share one card like S9.

## Open problems

- A move between drives does not keep the creation time or special permissions of a file. Contents, modification time, attributes and extra streams are kept.
- **For the owner:** by S4 a folder where only `main.exe` or an empty file has no copy is a question, although such a file alone would be junk. Should junk inside folders and ZIPs count as known?
- **For the owner:** the personal folder is set to `Documents\From Desktop`, not confirmed yet. It can be changed in Settings.
- After a crash, an edit made inside one of the app's unfinished `~dc-….part` folders ends up in the backup folder, not back on the Desktop.
- The real Recycle Bin has never been used, only a stand-in.
- `gh` is not installed. Before the first push the owner creates the empty public repository and approves the list of files.
