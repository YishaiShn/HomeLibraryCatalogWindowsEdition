"""מודול bootstrap – הכנת קטלוג לעבודה: תיקיות, מיגרציות ונתוני בסיס.

init_catalog() היא מה שרץ בכל פתיחה של האפליקציה ושל ה-CLI:
1. יוצרת את תיקיית הנתונים ותתי-התיקיות (אם חסרות);
2. מריצה מיגרציות (עם גיבוי לפני מיגרציה של מסד קיים);
3. מוסיפה את 9 השפות ואת עץ הז'אנרים אם הם עוד לא קיימים;
4. יוצרת את פרופיל "מנהל" אם אין אף מנהל;
5. מנקה שאריות של סנכרון Notion (core.legacy.detach_notion) – רלוונטי רק
   לקטלוג שהועבר מגרסת ה-Mac. במהדורת Windows אין שום סנכרון עם Notion.

נתוני הבסיס (הוצאות, אייקונים וטבלת הסופרים) נטענים בנפרד, ב-seed_catalog():
חלון האפליקציה קורא לה בהפעלה הראשונה, וה-CLI ב-homelib init --seed.

כל השלבים בטוחים להרצה חוזרת – בפתיחה השנייה לא משתנה דבר.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from homelib.config import Paths, get_paths
from homelib.core.genres import seed_genres
from homelib.core.languages import seed_languages
from homelib.core.users import ensure_admin
from homelib.storage.db import migrate, session_factory


@dataclass
class Catalog:
    """קטלוג פתוח: נתיבים, מנוע מסד ומפעל Sessions."""

    paths: Paths
    engine: Engine
    sessions: sessionmaker[Session]


def init_catalog(data_dir: Path | str | None = None) -> Catalog:
    """פותחת (או יוצרת) קטלוג ומחזירה אותו מוכן לעבודה.

    Args:
        data_dir: תיקיית נתונים מפורשת; None = ברירת המחדל (config).

    Returns:
        Catalog: עם מסד מעודכן, שפות, ז'אנרים ופרופיל מנהל.
    """
    from homelib.core.legacy import detach_notion

    paths = get_paths(data_dir)
    engine = migrate(paths)
    sessions = session_factory(engine)
    with sessions() as s:
        seed_languages(s)
        seed_genres(s)
        ensure_admin(s)
        detach_notion(s)
        s.commit()
    return Catalog(paths, engine, sessions)
