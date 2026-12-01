"""מודול core.reading – עמודות מחושבות: ימי קריאה ומהירות קריאה (סעיף 4.11).

תפקיד המודול
------------
הערכים האלה לא נשמרים במסד; הם מחושבים בכל פעם מתאריכי הקריאה וממספר
העמודים בפועל, כדי שלא יוכלו לצאת מסונכרנים עם הנתונים שמהם הם נגזרים.

הכללים שאושרו בתוכנית האב
--------------------------
- ימי קריאה = סיום − התחלה + 1 (ספירה כוללת; התחלה וסיום באותו יום = 1).
- ספר שעדיין בקריאה (יש התחלה, אין סיום): הימים נספרים עד היום, ומוצגים
  באפור (in_progress=True). מהירות מחושבת רק אחרי סיום.
- מהירות קריאה = # Actual Pages ÷ ימי קריאה (עמודים ליום).
- חסר תאריך התחלה או עמודים בפועל → הערך ריק, עם רמז למה (hint).
- סיום לפני התחלה → שגיאה (error), ולא מספר שלילי.
- לכל פרופיל ולכל קריאה בנפרד; בטבלה מוצגת הקריאה האחרונה של הפרופיל
  הפעיל (latest_reading), ובדף הספר – כל הקריאות (readings_for).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.storage.models import Book, Reading


@dataclass(frozen=True)
class ReadingStats:
    """תוצאת החישוב לקריאה אחת.

    Attributes:
        days: ימי קריאה, או None אם אי אפשר לחשב.
        in_progress: True כשהספר עדיין בקריאה (הימים נספרו עד היום).
        pages_per_day: מהירות הקריאה, מעוגלת לספרה אחת אחרי הנקודה, או None.
        hint: הסבר קצר למה ערך חסר ("חסר תאריך התחלה", "חסרים עמודים בפועל").
        error: הודעת שגיאה כשהנתונים סותרים ("סיום לפני התחלה").
    """

    days: int | None
    in_progress: bool = False
    pages_per_day: float | None = None
    hint: str | None = None
    error: str | None = None


def compute(start: date | None, finish: date | None, actual_pages: int | None,
            today: date | None = None) -> ReadingStats:
    """מחשבת ימי קריאה ומהירות קריאה לקריאה אחת.

    Args:
        start: תאריך תחילת הקריאה.
        finish: תאריך הסיום, או None אם הספר עדיין בקריאה.
        actual_pages: מספר העמודים בפועל של הספר (# Actual Pages).
        today: התאריך של "היום" – לבדיקות; ברירת מחדל date.today().

    Returns:
        ReadingStats: ראו את תיאור השדות במחלקה.

    Examples:
        compute(date(2026,1,1), date(2026,1,1), 100) → days=1, pages_per_day=100.0
        compute(date(2026,1,1), date(2026,1,10), 300) → days=10, pages_per_day=30.0
        compute(date(2026,1,1), None, 300, today=date(2026,1,5)) → days=5, in_progress=True
    """
    today = today or date.today()
    if start is None:
        return ReadingStats(days=None, hint="חסר תאריך התחלה")
    if finish is None:
        return ReadingStats(days=(today - start).days + 1, in_progress=True,
                            hint="המהירות תחושב אחרי הסיום")
    if finish < start:
        return ReadingStats(days=None, error="תאריך הסיום לפני תאריך ההתחלה")
    days = (finish - start).days + 1
    if not actual_pages:
        return ReadingStats(days=days, hint="חסרים עמודים בפועל")
    return ReadingStats(days=days, pages_per_day=round(actual_pages / days, 1))


def stats_for(reading: Reading, book: Book, today: date | None = None) -> ReadingStats:
    """מחשבת את הסטטיסטיקה לרשומת Reading, עם מספר העמודים בפועל של הספר שלה."""
    return compute(reading.start_date, reading.finish_date, book.actual_pages, today)


def readings_for(session: Session, user_id: int, book_id: int) -> list[Reading]:
    """כל הקריאות של פרופיל בספר, מהישנה לחדשה (לדף הספר)."""
    return list(session.scalars(
        select(Reading).where(Reading.user_id == user_id, Reading.book_id == book_id)
        .order_by(Reading.start_date.is_(None), Reading.start_date, Reading.id)))


def latest_reading(session: Session, user_id: int, book_id: int) -> Reading | None:
    """הקריאה האחרונה של פרופיל בספר (זו שמוצגת בטבלה), או None אם אין."""
    rows = readings_for(session, user_id, book_id)
    return rows[-1] if rows else None
