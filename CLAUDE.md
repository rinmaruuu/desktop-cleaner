# Desktop Cleaner

Read `SPEC.md`, `LOCAL.md`, `PLAN.md` and `PROGRESS.md` first. `SPEC.md` is the only source of truth: if a request contradicts it, say so and ask before changing it.

## Hard rules
- The app never permanently deletes, never overwrites, and verifies every copy by SHA-256 before moving its source.
- Nothing changes on disk before the owner clicks **Clean up**.
- A leftover without a question needs a verified copy in the vault or `UNI`, or a junk rule. Two Desktop twins are not safe copies.
- NEVER run anything that writes to the real Desktop, `UNI` or vault. Use temporary folders. Read-only scans are fine.
- Work only in this folder, its GitHub repository, `%LOCALAPPDATA%\DesktopCleaner` and temporary folders.
- Ask before installing anything system-wide, adding a package not in `SPEC.md`, or doing anything that can't be undone.

## Run
- Plan only: `.venv\Scripts\python -m desktop_cleaner plan --settings local\settings.json --data local\data`
- Window on made-up files, safe to click: `.venv\Scripts\python -m tests.try_window`
- Pictures of every step, into the ignored `screenshots/`: `.venv\Scripts\python -m tests.walk_window`
- Tests: `.venv\Scripts\python run_tests.py` (all, in parallel). One file: `.venv\Scripts\python -m pytest tests\test_x.py`

## Tests
- Write them from `SPEC.md` before the code and see them fail for the right reason. Run all tests after every change.
- NEVER change, skip or delete an existing test to make it pass. If one looks wrong, stop and ask.
- Before each commit check the diff of the test files.
- Back every "it works" with output.

## Git
- Commit a working state before and after each task. Update `PROGRESS.md` with it.
- If something that worked breaks, show what changed since the last good commit before fixing it.
- Public repository, so nothing personal: use names like `C:\Users\student\Desktop`. The hook checks `.private-words`; never bypass it with `--no-verify`. It can't read images, so check screenshots by eye.
- After a fresh clone: `git config core.hooksPath .githooks`, then restore `.private-words` and `LOCAL.md`.
- First push only after the owner approves the file list. Then push after each finished task with all tests passing. Never force-push.

## Style
- Comments like an experienced senior: short, few, only for intent or invariants that aren't obvious.
- Stop after each phase, show the result and wait for OK.
