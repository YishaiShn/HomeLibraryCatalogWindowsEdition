r"""מודול config – מיקום תיקיית הנתונים של הקטלוג וקבועים כלליים.

תפקיד המודול
------------
כל קובץ שהאפליקציה שומרת (מסד הנתונים, עטיפות, תמונות ממוזערות, קבלות,
גיבויים ואייקונים של הוצאות) נמצא תחת תיקיית נתונים אחת. המודול הזה
מחליט איפה התיקייה נמצאת, יוצר אותה ואת תתי-התיקיות שלה, ומחזיר אובייקט
Paths שכל שאר הקוד משתמש בו כדי לא לבנות נתיבים בעצמו.

סדר העדיפויות לבחירת תיקיית הנתונים (תוכנית האב, סעיף 8):
1. משתנה הסביבה HOMELIB_DATA_DIR – "תיקייה לבחירה" מתוך ההגדרות.
2. ב-Windows (מהדורת Windows): %LOCALAPPDATA%\HomeLibrary – ברירת המחדל,
   למשל C:\Users\<שם>\AppData\Local\HomeLibrary. התיקייה מקומית ולא
   מסונכרנת לענן (בניגוד ל-Documents, שאצל רבים מסונכרנת ל-OneDrive).
3. ב-Mac: ~/Library/Application Support/HomeLibrary.
4. בכל מערכת אחרת (למשל סביבת פיתוח בלינוקס): ~/.local/share/homelib.

חשוב: אין לשים את library.db בתיקייה שמסונכרנת ל-OneDrive / Dropbox /
iCloud; סנכרון ענן של קובץ SQLite פתוח עלול להשחית אותו. רק תיקיית
הגיבויים יכולה להיות שם.

קבועים
------
APP_NAME      – שם תיקיית הנתונים (ב-%LOCALAPPDATA% / Application Support).
DEFAULT_HOST  – הכתובת היחידה שהשרת המקומי מאזין לה (127.0.0.1 בלבד).
DEFAULT_PORT  – הפורט של השרת המקומי.
SUBDIRS       – תתי-התיקיות שנוצרות תמיד תחת תיקיית הנתונים.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "HomeLibrary"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

SUBDIRS = ("covers", "thumbs", "receipts", "backups", "publisher_icons", "logs")


def default_data_dir() -> Path:
    r"""מחזירה את תיקיית הנתונים שתשמש כשלא נבחרה תיקייה אחרת.

    הפונקציה לא יוצרת שום דבר בדיסק – היא רק מחשבת נתיב.

    Returns:
        Path: הנתיב מ-HOMELIB_DATA_DIR אם הוגדר (עם הרחבת ~), אחרת
        %LOCALAPPDATA%\HomeLibrary ב-Windows, ~/Library/Application
        Support/HomeLibrary ב-Mac, ואחרת ~/.local/share/homelib.
    """
    env = os.environ.get("HOMELIB_DATA_DIR")
    if env:
        return Path(env).expanduser()
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) if local else Path.home() / "AppData" / "Local"
        return base / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path.home() / ".local" / "share" / "homelib"


@dataclass(frozen=True)
class Paths:
    """כל הנתיבים בתוך תיקיית נתונים אחת.

    האובייקט אינו ניתן לשינוי (frozen). יוצרים אותו דרך get_paths(), שגם
    מוודאת שהתיקיות קיימות.

    Attributes:
        root: שורש תיקיית הנתונים.
    """

    root: Path

    @property
    def db(self) -> Path:
        """הנתיב לקובץ מסד הנתונים library.db."""
        return self.root / "library.db"

    def sub(self, name: str) -> Path:
        """מחזירה נתיב לאחת מתתי-התיקיות המוכרות.

        Args:
            name: שם תת-התיקייה; חייב להיות אחד מ-SUBDIRS.

        Returns:
            Path: root/name.

        Raises:
            ValueError: אם name אינו ב-SUBDIRS – כדי שטעות הקלדה בשם
                תיקייה לא תיצור בשקט תיקייה חדשה.
        """
        if name not in SUBDIRS:
            raise ValueError(f"unknown data subdir: {name}")
        return self.root / name

    @property
    def covers(self) -> Path:
        """תיקיית העטיפות בגודל מלא (covers/)."""
        return self.sub("covers")

    @property
    def thumbs(self) -> Path:
        """תיקיית התמונות הממוזערות לגריד (thumbs/)."""
        return self.sub("thumbs")

    @property
    def receipts(self) -> Path:
        """תיקיית קבצי הקבלות – PDF, HTML ותמונות (receipts/)."""
        return self.sub("receipts")

    @property
    def backups(self) -> Path:
        """תיקיית הגיבויים של library.db (backups/)."""
        return self.sub("backups")

    @property
    def logs(self) -> Path:
        """תיקיית קובצי היומן של חלון האפליקציה (logs/)."""
        return self.sub("logs")

    @property
    def publisher_icons(self) -> Path:
        """תיקיית האייקונים של ההוצאות (publisher_icons/)."""
        return self.sub("publisher_icons")

    def ensure(self) -> "Paths":
        """יוצרת את תיקיית השורש ואת כל תתי-התיקיות אם הן חסרות.

        בטוחה להרצה חוזרת: תיקייה קיימת לא משתנה ולא נמחקת.

        Returns:
            Paths: אותו אובייקט, כדי לאפשר שרשור (get_paths(...).ensure()).
        """
        self.root.mkdir(parents=True, exist_ok=True)
        for name in SUBDIRS:
            (self.root / name).mkdir(exist_ok=True)
        return self


def get_paths(root: Path | str | None = None) -> Paths:
    """נקודת הכניסה לקבלת נתיבי הנתונים; יוצרת את התיקיות אם צריך.

    Args:
        root: תיקיית נתונים מפורשת (למשל בבדיקות, או תיקייה שנבחרה
            בהגדרות). None = default_data_dir().

    Returns:
        Paths: אובייקט נתיבים שכל תיקיותיו קיימות בדיסק.
    """
    return Paths(Path(root).expanduser() if root else default_data_dir()).ensure()


def downloads_dir() -> Path:
    r"""תיקיית ההורדות של המשתמש – לשם נשמר קובץ ייצוא מחלון האפליקציה.

    ב-Windows התיקייה יכולה להיות מועברת (למשל ל-D:\Downloads או ל-OneDrive),
    ולכן שואלים את Windows איפה היא (Known Folder "Downloads"); אם זה נכשל –
    %USERPROFILE%\Downloads. בשאר המערכות: ~/Downloads.

    Returns:
        Path: תיקייה קיימת (נוצרת אם חסרה).
    """
    folder = Path.home() / "Downloads"
    if sys.platform == "win32":
        try:
            folder = _windows_known_folder("{374DE290-123F-4565-9164-39C4925E467B}") or folder
        except Exception:  # noqa: BLE001 - בכל תקלה: ברירת המחדל
            pass
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _windows_known_folder(guid: str) -> Path | None:
    """הנתיב של Known Folder ב-Windows לפי ה-GUID שלו (SHGetKnownFolderPath)."""
    import ctypes
    from ctypes import wintypes
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    u = uuid.UUID(guid)
    g = GUID(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    out = ctypes.c_wchar_p()
    shell32 = ctypes.windll.shell32  # type: ignore[attr-defined]
    if shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) != 0:
        return None
    try:
        return Path(out.value) if out.value else None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(out)  # type: ignore[attr-defined]
