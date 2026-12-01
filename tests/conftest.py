"""הגדרות משותפות לבדיקות: מסד נתונים חדש בתיקייה זמנית לכל בדיקה.

כל בדיקה מקבלת מסד ריק שהמיגרציות כבר רצו עליו, עם 9 השפות, עם עץ
הז'אנרים ועם פרופיל מנהל – כך שאף בדיקה לא נוגעת בקטלוג האמיתי.
"""

from __future__ import annotations

import pytest

from homelib.config import get_paths
from homelib.core.genres import seed_genres
from homelib.core.languages import seed_languages
from homelib.core.users import create_user, ensure_admin
from homelib.storage.db import migrate, session_factory


@pytest.fixture()
def paths(tmp_path):
    """תיקיית נתונים זמנית ונקייה."""
    return get_paths(tmp_path / "data")


@pytest.fixture()
def session(paths):
    """Session על מסד חדש, עם שפות, ז'אנרים ופרופיל מנהל."""
    engine = migrate(paths)
    factory = session_factory(engine)
    with factory() as s:
        seed_languages(s)
        seed_genres(s)
        ensure_admin(s)
        s.commit()
        yield s
    engine.dispose()


@pytest.fixture()
def admin(session):
    """פרופיל המנהל שנוצר אוטומטית."""
    return ensure_admin(session)


@pytest.fixture()
def member(session, admin):
    """פרופיל בן בית בשם "דנה"."""
    return create_user(session, admin, "דנה", "member")


@pytest.fixture()
def child(session, admin):
    """פרופיל ילד בשם "נועם"."""
    return create_user(session, admin, "נועם", "child")
