# Progress

**Now:** phase 0, waiting for the owner's OK on `SPEC.md` and `PLAN.md`.
**Next:** task 1.1. No app code exists yet.

## Done

- **0.1** Repository, ignore rules, private-word hook, project documents. The hook was tested in a throwaway repository: it blocks a private word in content, file name and message, and blocks everything if the word list is missing. A clean commit passes.

## Decisions from the interview (2026-12-22, all in `SPEC.md`)

1. Text that differs only in line endings counts as a copy, except `.sh` (5.2). This extends hard rule H5.
2. Recent means the two latest labs of a subject, or newer (5.3).
3. New lab without a folder: ask once per lab, with a suggested name (S11).
4. Project folder: whole to `UNI`, code and reports to the vault (5.5).
5. Non-university file: recommend the personal folder from the settings (S12).

## Open problems

- The owner has not chosen the personal folder yet. Needed in phase 3.
- `gh` is not installed. Before the first push the owner creates the empty public repository and approves the list of files.
- The real Desktop is nearly empty, so the comparison in 1.12 relies mostly on the main test case.
