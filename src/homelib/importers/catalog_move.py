r"""מודול importers.catalog_move – העברת קטלוג קיים (למשל מגרסת ה-Mac) למהדורת Windows.

למה זה אפשרי
-------------
מבנה מסד הנתונים במהדורת Windows זהה לזה של גרסת ה-Mac (אותן מיגרציות),
ולכן אפשר להעביר את library.db כמו שהוא, יחד עם התיקיות של הקבצים:
covers/, thumbs/, receipts/, publisher_icons/. אחרי ההעברה
bootstrap.init_catalog מריץ מיגרציות (אם צריך) ומנתק את שאריות Notion
(core.legacy.detach_notion) – שום ספר, עותק, קבלה או נתון אישי לא נמחק.

מה מעבירים מה-Mac
------------------
1. סוגרים את האפליקציה ב-Mac (כדי שכל השינויים ייכתבו לקובץ).
2. מעתיקים את התיקייה ~/Library/Application Support/HomeLibrary כולה
   (למשל דרך Dropbox, דיסק און קי או OneDrive) למחשב ה-Windows.
3. ב-Windows, כשהאפליקציה סגורה:
       homelib import-catalog "D:\העברה\HomeLibrary"
   (אפשר גם להצביע ישר על library.db.)

מה import_catalog עושה
-----------------------
- בודקת שהמקור הוא קטלוג תקין (יש טבלאות books ו-alembic_version, ובגרסה
  שהקוד מכיר);
- שומרת גיבוי של הקטלוג הנוכחי ב-backups/ (אם יש בו משהו);
- מעתיקה את המסד דרך backup API של SQLite (עותק עקבי, כולל מה שבקובץ ה-WAL
  שליד המקור, אם הועתק איתו);
- ממזגת את תיקיות הקבצים: קובץ שכבר קיים ביעד לא נדרס.

קטלוג יעד שכבר יש בו ספרים מוחלף רק עם replace=True (בשורת הפקודה: --replace),
כדי שלא יימחק בטעות.
"""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from homelib.config import Paths, get_paths
from homelib.storage.db import MIGRATIONS_DIR, backup_db

#: תיקיות הקבצים שעוברות עם הקטלוג.
FILE_DIRS = ("covers", "thumbs", "receipts", "publisher_icons")


class CatalogMoveError(RuntimeError):
    """המקור אינו קטלוג תקין, או שהיעד לא ריק ולא ביקשו להחליף."""


@dataclass
class MoveReport:
    """סיכום ההעברה."""

    source: Path
    books: int = 0
    copies: int = 0
    files: dict[str, int] = field(default_factory=dict)
    backup: Path | None = None

    def summary(self) -> str:
        """סיכום בעברית לשורת הפקודה."""
        files = ", ".join(f"{k}: {v}" for k, v in self.files.items() if v) or "אין"
        lines = [f"הקטלוג הועבר מ-{self.source}",
                 f"ספרים: {self.books} · עותקים: {self.copies}",
                 f"קבצים שהועתקו – {files}"]
        if self.backup:
            lines.append(f"גיבוי של הקטלוג הקודם: {self.backup}")
        return "\n".join(lines)


def _known_revisions() -> set[str]:
    """מזהי המיגרציות שהקוד מכיר (שמות הקבצים ב-migrations/versions)."""
    revs = set()
    for f in (MIGRATIONS_DIR / "versions").glob("*.py"):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("revision"):
                revs.add(line.split("=", 1)[1].strip().strip("\"'"))
                break
    return revs


def _source_db(source: Path) -> tuple[Path, Path]:
    """מאתרת את library.db במקור. מחזירה (קובץ המסד, התיקייה שלו).

    Raises:
        CatalogMoveError: לא נמצא library.db.
    """
    source = Path(source).expanduser()
    db = source if source.is_file() else source / "library.db"
    if not db.is_file():
        raise CatalogMoveError(f"לא נמצא library.db ב-{source}")
    return db, db.parent


def _count(conn: sqlite3.Connection, table: str) -> int:
    """מספר השורות בטבלה (0 אם הטבלה לא קיימת)."""
    try:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    except sqlite3.Error:
        return 0


def inspect_source(source: Path) -> dict:
    """בודקת קטלוג מקור בלי לשנות אותו.

    הקובץ מועתק לתיקייה זמנית (יחד עם -wal/-shm אם יש) ונפתח משם, כי פתיחה
    ישירה של מסד במצב WAL ממקום לקריאה בלבד (דיסק און קי, תיקייה מסונכרנת)
    עלולה להיכשל או לשנות אותו.

    Returns:
        dict: revision, books, copies.

    Raises:
        CatalogMoveError: המקור לא נמצא, אינו מסד SQLite, או בגרסה לא מוכרת.
    """
    db, _ = _source_db(source)
    with tempfile.TemporaryDirectory() as tmp:
        conn = _open_copy(db, Path(tmp))
        try:
            try:
                rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            except sqlite3.DatabaseError as e:
                raise CatalogMoveError(f"{db} אינו קטלוג של ספריה ביתית ({e})") from e
            if rev is None or not _has_table(conn, "books"):
                raise CatalogMoveError(f"{db} אינו קטלוג של ספריה ביתית")
            if rev[0] not in _known_revisions():
                raise CatalogMoveError(f"הקטלוג במקור בגרסה {rev[0]}, שהמהדורה הזאת לא מכירה – "
                                       "צריך לעדכן קודם את האפליקציה ב-Windows")
            return {"revision": rev[0], "books": _count(conn, "books"), "copies": _count(conn, "copies")}
        finally:
            conn.close()


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    """האם יש במסד טבלה בשם name."""
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _open_copy(db: Path, tmp: Path) -> sqlite3.Connection:
    """מעתיקה את המסד (עם -wal/-shm) לתיקייה זמנית ופותחת את העותק."""
    target = tmp / "library.db"
    shutil.copy2(db, target)
    for suffix in ("-wal", "-shm"):
        side = db.with_name(db.name + suffix)
        if side.is_file():
            shutil.copy2(side, tmp / ("library.db" + suffix))
    return sqlite3.connect(target)


def _copy_tree(src: Path, dst: Path) -> int:
    """ממזגת תיקייה: מעתיקה כל קובץ שעוד לא קיים ביעד. מחזירה כמה הועתקו."""
    if not src.is_dir():
        return 0
    n = 0
    for f in src.rglob("*"):
        if f.is_file() and f.name != ".DS_Store":
            target = dst / f.relative_to(src)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, target)
                n += 1
    return n


def import_catalog(source: Path, data_dir: Path | str | None = None, replace: bool = False) -> MoveReport:
    r"""מעבירה קטלוג קיים לתיקיית הנתונים של המהדורה הזאת.

    חייבים להריץ כשהאפליקציה סגורה (המסד ביעד מוחלף).

    Args:
        source: תיקיית הנתונים של הקטלוג המקורי (שבה library.db), או הקובץ עצמו.
        data_dir: תיקיית הנתונים ביעד; None = ברירת המחדל (%LOCALAPPDATA%\HomeLibrary).
        replace: להחליף קטלוג יעד שכבר יש בו ספרים.

    Returns:
        MoveReport: כמה ספרים, עותקים וקבצים עברו, ואיפה הגיבוי של הקודם.

    Raises:
        CatalogMoveError: המקור לא תקין, או שביעד יש ספרים ו-replace=False.
    """
    db, src_root = _source_db(source)
    info = inspect_source(db)
    paths: Paths = get_paths(data_dir)
    if paths.db.resolve() == db.resolve():
        raise CatalogMoveError("המקור והיעד הם אותו קובץ")
    if paths.db.is_file():
        conn = sqlite3.connect(paths.db)
        try:
            existing = _count(conn, "books")
        finally:
            conn.close()
        if existing and not replace:
            raise CatalogMoveError(f"בקטלוג הנוכחי כבר יש {existing} ספרים. כדי להחליף אותו "
                                   "(אחרי גיבוי) מריצים שוב עם --replace")
    report = MoveReport(source=src_root, books=info["books"], copies=info["copies"])
    report.backup = backup_db(paths, "before_import_catalog")

    with tempfile.TemporaryDirectory() as tmp:
        src = _open_copy(db, Path(tmp))
        dst = sqlite3.connect(paths.db)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

    for name in FILE_DIRS:
        report.files[name] = _copy_tree(src_root / name, paths.root / name)
    return report
