"""מודול core.ids – הקצאת מזהים קבועים לספרים, לעותקים ולישויות.

תפקיד המודול
------------
לכל רשומה שהמשתמש רואה יש מזהה קריא וקבוע (תוכנית האב, סעיפים 4.5 ו-4.8):

    B-000123      ספר             (6 ספרות)
    B-000123-2    עותק שני שלו
    A-0001        סופר            (4 ספרות; ממשיך ל-A-10000 אם צריך)
    T-0001        מתרגם
    E-0001        עורך
    P-0001        הוצאה
    G-001         ז'אנר           (3 ספרות)

המזהה נגזר ממונה בטבלת id_counters, ולא מהערך הגבוה ביותר שקיים כרגע
בטבלה. כך מזהה של ספר שנמחק, או של סופר שמוזג לסופר אחר, לא יוקצה
לעולם לרשומה אחרת ("לא ממוחזר"), וקישורים ישנים אליו לא יצביעו על משהו
אחר.

הפונקציות משנות את המונה בתוך ה-Session שהועבר; ההקצאה נשמרת רק כשמי
שקרא להן מבצע commit.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.storage.models import IdCounter

WIDTHS = {"B": 6, "A": 4, "T": 4, "E": 4, "P": 4, "G": 3}


def next_code(session: Session, prefix: str) -> str:
    """מקצה את המזהה הבא לקידומת ומקדמת את המונה ב-1.

    Args:
        session: ה-Session הפעיל (השינוי במונה נשמר עם ה-commit שלו).
        prefix: אחת מ-B, A, T, E, P, G.

    Returns:
        str: המזהה החדש, למשל "A-0042".

    Raises:
        KeyError: קידומת לא מוכרת.
    """
    width = WIDTHS[prefix]
    counter = session.get(IdCounter, prefix)
    if counter is None:
        counter = IdCounter(prefix=prefix, last=0)
        session.add(counter)
    counter.last += 1
    return f"{prefix}-{counter.last:0{width}d}"


def copy_code(book_code: str, n: int) -> str:
    """בונה מזהה עותק מתוך מזהה הספר ומספר העותק: ("B-000123", 2) → "B-000123-2"."""
    return f"{book_code}-{n}"


def reserve_block(session: Session, prefix: str, count: int) -> list[str]:
    """מקצה כמה מזהים רצופים בפעולה אחת – לייבוא גדול (למשל 8,000 סופרים).

    Args:
        session: ה-Session הפעיל.
        prefix: הקידומת.
        count: כמה מזהים להקצות.

    Returns:
        list[str]: המזהים לפי הסדר, למשל ["A-0001", ..., "A-8316"].
    """
    width = WIDTHS[prefix]
    counter = session.execute(select(IdCounter).where(IdCounter.prefix == prefix)).scalar_one_or_none()
    if counter is None:
        counter = IdCounter(prefix=prefix, last=0)
        session.add(counter)
    start = counter.last + 1
    counter.last += count
    return [f"{prefix}-{i:0{width}d}" for i in range(start, start + count)]
