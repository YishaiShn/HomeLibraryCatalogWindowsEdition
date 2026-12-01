"""מודול storage.db – חיבור ל-SQLite, הרצת מיגרציות וגיבוי לפני מיגרציה.

תפקיד המודול
------------
זו השכבה היחידה שפותחת את library.db. היא:
- יוצרת Engine של SQLAlchemy עם הגדרות SQLite הנכונות (מפתחות זרים פעילים,
  מצב WAL כדי שקריאה וכתיבה במקביל לא יחסמו זו את זו);
- מריצה את מיגרציות Alembic עד הגרסה האחרונה (כל שינוי במבנה הנתונים
  הוא מיגרציה – תוכנית העבודה, "כללי עבודה");
- שומרת גיבוי של ה-DB לפני כל מיגרציה של מסד קיים (תוכנית האב, סעיף 8.3:
  "בעדכון גרסה: גיבוי ← מיגרציית סכמה אוטומטית ← בדיקת תקינות").

המיגרציות עצמן נמצאות בתיקייה migrations/ שליד המודול, ומוגדרות כאן
בקוד (בלי alembic.ini), כדי שיעבדו גם בתוך האפליקציה הארוזה.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from homelib.config import Paths

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def make_engine(db_path: Path) -> Engine:
    """יוצרת Engine של SQLAlchemy לקובץ SQLite, עם הגדרות החיבור שלנו.

    בכל חיבור חדש מופעלות שלוש הגדרות:
    - foreign_keys=ON – SQLite לא אוכף מפתחות זרים בלי זה, ובלעדיו מחיקת
      ספר לא הייתה מוחקת את העותקים שלו (ON DELETE CASCADE).
    - journal_mode=WAL – קוראים לא נחסמים בזמן כתיבה (למשל סנכרון ברקע
      בזמן שהממשק קורא).
    - synchronous=NORMAL – מהיר יותר, ועדיין בטוח במצב WAL.

    Args:
        db_path: הנתיב לקובץ library.db (ייווצר אם אינו קיים).

    Returns:
        Engine: מנוע מוכן לשימוש.
    """
    engine = create_engine(f"sqlite:///{db_path}", future=True)

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
        """מפעילה את הגדרות ה-PRAGMA על כל חיבור חדש למסד."""
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine


def alembic_config(db_path: Path) -> Config:
    """בונה הגדרות Alembic בקוד, בלי קובץ alembic.ini.

    Args:
        db_path: קובץ המסד שעליו ירוצו המיגרציות.

    Returns:
        Config: הגדרות שמצביעות על תיקיית migrations/ ועל המסד.
    """
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def _current_and_head(engine: Engine, cfg: Config) -> tuple[str | None, str | None]:
    """מחזירה את גרסת המיגרציה הנוכחית במסד ואת הגרסה האחרונה בקוד.

    Returns:
        (current, head): current הוא None במסד חדש שעוד לא הורצה עליו
        אף מיגרציה; head הוא מזהה המיגרציה האחרונה בתיקיית versions/.
    """
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
    head = ScriptDirectory.from_config(cfg).get_current_head()
    return current, head


def backup_db(paths: Paths, reason: str) -> Path | None:
    """שומרת עותק עקבי של library.db בתיקיית backups/.

    משתמשת ב-backup API של SQLite (ולא בהעתקת קובץ), כך שהעותק תקין גם
    אם המסד פתוח באותו רגע ובמצב WAL.

    Args:
        paths: נתיבי תיקיית הנתונים.
        reason: מילה קצרה שתיכנס לשם הקובץ (למשל "before_migration_0002"),
            כדי שיהיה ברור למה נוצר הגיבוי.

    Returns:
        Path | None: נתיב קובץ הגיבוי, או None אם אין עדיין מסד (או שהוא
        ריק) ולכן אין מה לגבות.
    """
    if not paths.db.exists() or paths.db.stat().st_size == 0:
        return None
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    target = paths.backups / f"library_{stamp}_{reason}.db"
    src = sqlite3.connect(paths.db)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def migrate(paths: Paths) -> Engine:
    """מביאה את המסד לגרסה האחרונה ומחזירה Engine מוכן לעבודה.

    התנהגות:
    - מסד חדש → כל המיגרציות רצות, בלי גיבוי (אין מה לגבות).
    - מסד קיים שמחכה לו מיגרציה → גיבוי, ואז הרצת המיגרציות.
    - מסד שכבר בגרסה האחרונה → לא קורה כלום.

    Args:
        paths: נתיבי תיקיית הנתונים.

    Returns:
        Engine: מנוע מחובר למסד המעודכן.
    """
    engine = make_engine(paths.db)
    cfg = alembic_config(paths.db)
    current, head = _current_and_head(engine, cfg)
    if current != head:
        if current is not None:
            backup_db(paths, f"before_migration_{head}")
        command.upgrade(cfg, "head")
    return engine


def session_factory(engine: Engine) -> sessionmaker[Session]:
    """מחזירה מפעל Sessions למנוע.

    expire_on_commit=False – אובייקטים שנטענו נשארים קריאים גם אחרי commit,
    כדי שה-API יוכל להחזיר אותם בלי טעינה חוזרת.

    Args:
        engine: המנוע שהחזירה migrate().

    Returns:
        sessionmaker: קריאה לו (factory()) פותחת Session חדש.
    """
    return sessionmaker(engine, expire_on_commit=False, future=True)
