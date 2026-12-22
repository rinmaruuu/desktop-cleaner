# Desktop Cleaner

A small Windows app that tidies a student's Desktop. It compares every file with an Obsidian vault and a `UNI` folder of current work, proposes where each one belongs, asks only when it isn't sure, and moves everything after one click. Every cleanup can be undone.

It never deletes and never overwrites a file, and it checks each copy by SHA-256 before the original moves. [SPEC.md](SPEC.md) has all the rules.

## Start

Needs Windows and Python 3.12 or newer from python.org.

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\pyinstaller --noconfirm DesktopCleaner.spec
```

The app is now `dist\DesktopCleaner\DesktopCleaner.exe`. It needs the whole folder beside it. To add it to the Start menu, run this in the project folder:

```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Programs'))\Desktop Cleaner.lnk"); $s.TargetPath = "$PWD\dist\DesktopCleaner\DesktopCleaner.exe"; $s.Save()
```

On first start, choose the vault folder that holds one folder for each subject, and check the other places.

1. **Scan** looks at the Desktop and changes nothing.
2. Answer the questions, and change or exclude anything you like.
3. **Clean up** moves the files and shows what went where.

To try it on made-up files first: `.venv\Scripts\python -m tests.try_window`

## Undo and backups

- **Undo** on the last page puts everything back. After a restart it is on the first page, for the last cleanup only.
- Leftovers wait in `Desktop\_do_usuniecia`. **Send leftovers to Recycle Bin** empties that folder. Undo can't bring those files back, but the Recycle Bin can until it is emptied.
- Replaced files and earlier versions of index notes are in `%LOCALAPPDATA%\DesktopCleaner\backups`, one folder for each cleanup. The app never removes them.
- After a crash or power cut, the app offers to finish the cleanup or undo it before anything else.

## Tests

```powershell
.venv\Scripts\python run_tests.py
```

They work only in temporary folders.
