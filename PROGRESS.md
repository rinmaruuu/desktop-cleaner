# Progress

**Now:** phase 2, task 2.10: independent review. Tasks 2.1 to 2.9 are done.
**Next:** fix the findings, then show phase 2 to the owner.

## Done

- **0.1–0.2** Repository, ignore rules, private-word hook, documents. `SPEC.md` and `PLAN.md` approved.
- **1.1–1.11** Read-only scan and the `plan` command. 224 tests pass.
- **1.12** Run on the real Desktop: one question, 0.9 s, names, sizes and times unchanged.

## Code map

| Module | Role |
|---|---|
| `settings`, `winfs` | Places, subjects, Windows details (Desktop location, long paths, open files) |
| `names`, `text`, `hashing` | What a name says, text of documents, hashes with a cache |
| `index`, `vaultmap` | Safe copies; labs of each subject in the vault and `UNI` |
| `desktop`, `classify`, `decide`, `plan` | Items on the Desktop, subject and lab, S1–S13, all together |
| `report`, `cli` | The plan as text |

`tests/world.py` builds the main test case. `Proposal`, `Option` and `Target` in `decide.py` are what phase 2 executes and phase 3 shows.

## Checked on real documents (scripts in `local/`, not committed)

- `evaluate.py` hides each vault and `UNI` file in turn and guesses its place: 118 right, 126 become a question, 2 differ and both guesses are in fact right.
- `replay.py` repeats the cleanup of 22 December on temporary copies: every proposal matches what was done by hand.

## Decisions made while building

- A lab known only from similar text is always a question, because code for a new lab resembles the previous one.
- Vault dates come from Git syncs, so for an older Desktop file "Keep both" is recommended, not "Leftover".
- Teaching material without a lab number goes to `UNI` for the subject's newest lab.
- Files that need no question choose their names before questions do.
- Identical files that are both on the Desktop, such as `a.pdf` and `a (1).pdf`, share one card like S9.

## Open problems

- **For the owner:** by S4 a folder where only `main.exe` or an empty file has no copy is a question, although such a file alone would be junk. Should junk inside folders and ZIPs count as known?
- The owner has not chosen the personal folder yet. Needed in phase 3.
- `gh` is not installed. Before the first push the owner creates the empty public repository and approves the list of files.
