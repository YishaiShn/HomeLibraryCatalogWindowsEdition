"""מודול importers.seed – נתוני הבסיס שמגיעים עם האפליקציה, וטעינתם בהפעלה הראשונה.

רקע
----
בגרסת ה-Mac נתוני הבסיס (קובץ ההוצאות, האייקונים וטבלת הסופרים) נטענו ידנית
מתיקיית הפרויקט ב-Dropbox. במהדורת Windows הם ארוזים בתוך האפליקציה, בתיקייה
homelib/seed/, כך שהתקנה חדשה מוכנה לעבודה בלי שום קובץ חיצוני:

    seed/israeli_publishers_hewiki.csv   313 הוצאות ספרים ישראליות
    seed/publisher_icons/*.svg           25 אייקונים של הוצאות (לפי QID)
    seed/authors_master.csv              כ-8,300 סופרים (ויקינתונים + פרויקט בן־יהודה)

seed_catalog() טוענת אותם פעם אחת: אחרי טעינה מוצלחת נרשמת ההגדרה
"seed.loaded" (עם התאריך ומה נטען), ובפתיחות הבאות לא קורה כלום. קטלוג
שכבר יש בו הוצאות וסופרים (למשל קטלוג שהועבר מה-Mac) מסומן כטעון בלי לטעון
שוב. גם הייבואים עצמם בטוחים להרצה חוזרת (מזהים לפי QID / מזהה בן־יהודה).

חלון האפליקציה (shell.app) קורא לה בכל הפעלה; ב-CLI: homelib init --seed.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select

from homelib.storage.models import Author, Publisher, Setting

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"
PUBLISHERS_CSV = "israeli_publishers_hewiki.csv"
AUTHORS_CSV = "authors_master.csv"
SETTING_KEY = "seed.loaded"


def seed_available(seed_dir: Path = SEED_DIR) -> bool:
    """האם קבצי הבסיס ארוזים עם האפליקציה (בהתקנה – תמיד; בסביבת פיתוח – אחרי העתקה)."""
    return (seed_dir / PUBLISHERS_CSV).is_file() and (seed_dir / AUTHORS_CSV).is_file()


def seed_catalog(catalog, seed_dir: Path = SEED_DIR, force: bool = False) -> dict:
    """טוענת את נתוני הבסיס לקטלוג, אם עוד לא נטענו.

    Args:
        catalog: קטלוג פתוח (bootstrap.Catalog).
        seed_dir: תיקיית קבצי הבסיס (ברירת מחדל: homelib/seed).
        force: לטעון גם אם כבר סומן כטעון (הייבואים לא יכפילו רשומות).

    Returns:
        dict: status – "loaded" (נטען עכשיו), "already" (נטען בעבר),
        "existing" (היו כבר נתונים – סומן בלי טעינה), "missing" (אין קבצים);
        ו-summary – סיכום בעברית.
    """
    from homelib.importers.authors import import_authors_master
    from homelib.importers.publishers import import_publishers

    with catalog.sessions() as s:
        done = s.get(Setting, SETTING_KEY)
        if done is not None and not force:
            return {"status": "already", "summary": "נתוני הבסיס כבר נטענו"}
        if not seed_available(seed_dir):
            return {"status": "missing", "summary": f"לא נמצאו קבצי בסיס ב-{seed_dir}"}
        n_pub = s.scalar(select(func.count()).select_from(Publisher)) or 0
        n_auth = s.scalar(select(func.count()).select_from(Author)) or 0
        if n_pub and n_auth and not force:
            s.merge(Setting(key=SETTING_KEY, value={"at": datetime.now().isoformat(timespec="seconds"),
                                                     "note": "existing catalog"}))
            s.commit()
            return {"status": "existing", "summary": "בקטלוג כבר יש הוצאות וסופרים – לא נטען דבר"}
        pub = import_publishers(s, seed_dir / PUBLISHERS_CSV, catalog.paths, seed_dir)
        auth = import_authors_master(s, seed_dir / AUTHORS_CSV)
        s.merge(Setting(key=SETTING_KEY, value={"at": datetime.now().isoformat(timespec="seconds"),
                                                 "publishers": pub.summary(), "authors": auth.summary()}))
        s.commit()
    return {"status": "loaded", "summary": f"{pub.summary()}\n{auth.summary()}"}
