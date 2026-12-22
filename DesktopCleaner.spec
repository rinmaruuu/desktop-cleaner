# Build: .venv\Scripts\pyinstaller --noconfirm DesktopCleaner.spec
# A folder and not one file: it starts faster and unpacks nothing into Temp.

analysis = Analysis(["desktop_cleaner/__main__.py"], pathex=["."],
                    excludes=["tkinter", "unittest", "pytest", "PySide6.QtTest"])

# The window is English only and draws without OpenGL.
UNUSED = ("opengl32sw.dll", "translations")
analysis.binaries = [b for b in analysis.binaries if not any(u in b[0] for u in UNUSED)]
analysis.datas = [d for d in analysis.datas if not any(u in d[0] for u in UNUSED)]

exe = EXE(PYZ(analysis.pure), analysis.scripts, exclude_binaries=True, name="DesktopCleaner",
          console=False, upx=False)
COLLECT(exe, analysis.binaries, analysis.datas, name="DesktopCleaner", upx=False)
