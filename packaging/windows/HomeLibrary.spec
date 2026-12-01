# -*- mode: python ; coding: utf-8 -*-
# HomeLibrary.spec – אריזת "ספריה ביתית" ל-Windows 10 ומעלה (x64) עם PyInstaller.
#
# התוצאה: תיקייה אחת, dist\HomeLibrary\, ובה שני קובצי הפעלה שחולקים את אותן ספריות:
#   HomeLibrary.exe – חלון האפליקציה (בלי חלון שורת פקודה)
#   homelib.exe     – שורת הפקודה (import-catalog, keys, review, stats...)
# את התיקייה אורז אחר כך installer.iss (Inno Setup) לקובץ התקנה אחד.
#
# לא מריצים את הקובץ ישירות – build.ps1 מריץ:
#   pyinstaller packaging\windows\HomeLibrary.spec --noconfirm --clean
#
# קבצים שלא בקוד Python ונכנסים כ"נתונים" (נקראים מהדיסק בזמן ריצה):
#   homelib/ui_dist              הממשק הבנוי (Svelte)
#   homelib/storage/migrations   מיגרציות Alembic – נטענות כקובצי .py מהדיסק
#   homelib/seed                 נתוני הבסיס: הוצאות, אייקונים, סופרים

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

HERE = Path(SPECPATH)
ROOT = HERE.parent.parent
SRC = ROOT / "src" / "homelib"
ICON = str(HERE / "HomeLibrary.ico")
VERSION_FILE = str(HERE / "version_info.txt")


def tree(src: Path, dest: str) -> list[tuple[str, str]]:
    """כל הקבצים בתיקייה (בלי __pycache__), כזוגות (קובץ, תיקיית יעד) ל-datas."""
    out = []
    for f in src.rglob("*"):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
            out.append((str(f), str(Path(dest) / f.parent.relative_to(src))))
    return out


datas = (tree(SRC / "ui_dist", "homelib/ui_dist")
         + tree(SRC / "storage" / "migrations", "homelib/storage/migrations")
         + tree(SRC / "seed", "homelib/seed")
         + copy_metadata("keyring"))  # keyring מוצא את ה-backends שלו דרך entry points

hidden = (collect_submodules("homelib")
          + collect_submodules("uvicorn")          # uvicorn טוען loops/protocols לפי שם
          + collect_submodules("keyring.backends")
          + ["keyring.backends.Windows", "win32ctypes.pywin32.win32cred", "win32ctypes.core",
             "sqlalchemy.dialects.sqlite", "alembic.runtime.migration", "alembic.ddl.sqlite", "mako",
             "openpyxl.cell._writer"])

# תמונות HEIC ב"צילום עמוד" (pillow-heif כולל ספריית libheif מקומפלת)
heif_datas, heif_bins, heif_hidden = collect_all("pillow_heif")
datas += heif_datas
hidden += heif_hidden + ["PIL.Image", "PIL.ImageOps", "PIL.JpegImagePlugin", "PIL.PngImagePlugin",
                         "PIL.WebPImagePlugin", "PIL.TiffImagePlugin", "PIL.GifImagePlugin", "PIL.BmpImagePlugin"]

# חלון האפליקציה: pywebview + pythonnet (הגשר ל-WebView2 של מיקרוסופט)
web_datas, web_bins, web_hidden = [], [], []
for pkg in ("webview", "clr_loader", "pythonnet"):
    d, b, h = collect_all(pkg)
    web_datas += d
    web_bins += b
    web_hidden += h

EXCLUDES = ["tkinter", "matplotlib", "numpy", "pandas", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi",
            "pytest", "IPython"]

# ---------------------------------------------------------------- HomeLibrary.exe (חלון)
a_app = Analysis(
    [str(HERE / "launch_app.py")],
    pathex=[str(ROOT / "src")],
    binaries=web_bins + heif_bins,
    datas=datas + web_datas,
    hiddenimports=hidden + web_hidden,
    excludes=EXCLUDES,
    noarchive=False,
)
pyz_app = PYZ(a_app.pure)
exe_app = EXE(
    pyz_app,
    a_app.scripts,
    [("X utf8", None, "OPTION")],  # UTF-8 בכל קריאה/כתיבה של קבצים, גם בלי encoding מפורש
    exclude_binaries=True,
    name="HomeLibrary",
    console=False,
    icon=ICON,
    version=VERSION_FILE,
    upx=False,
)

# ---------------------------------------------------------------- homelib.exe (שורת פקודה)
a_cli = Analysis(
    [str(HERE / "launch_cli.py")],
    pathex=[str(ROOT / "src")],
    binaries=heif_bins,
    datas=datas,
    hiddenimports=hidden,
    excludes=EXCLUDES + ["webview", "clr", "clr_loader", "pythonnet"],
    noarchive=False,
)
pyz_cli = PYZ(a_cli.pure)
exe_cli = EXE(
    pyz_cli,
    a_cli.scripts,
    [("X utf8", None, "OPTION")],
    exclude_binaries=True,
    name="homelib",
    console=True,
    icon=ICON,
    version=VERSION_FILE,
    upx=False,
)

coll = COLLECT(
    exe_app, a_app.binaries, a_app.datas,
    exe_cli, a_cli.binaries, a_cli.datas,
    name="HomeLibrary",
    upx=False,
)
