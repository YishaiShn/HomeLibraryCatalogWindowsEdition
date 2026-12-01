"""מודול core.personal – הנתונים האישיים של כל פרופיל על ספר (סעיפים 4.4, 4.11).

תפקיד המודול
------------
פרטי הספר משותפים לכל הבית, אבל סטטוס הקריאה, הדירוג, ההערות, רשימת
המשאלות והקריאות עצמן שייכים לכל פרופיל בנפרד. כל אחד יכול לקרוא ולדרג
גם ספר ששייך למישהו אחר. כל הפונקציות כאן דורשות את ההרשאה personal.edit,
שקיימת גם לילד, ופועלות רק על הנתונים של הפרופיל עצמו.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from homelib.core.users import require
from homelib.storage.models import Book, Reading, User, UserBook

_UNSET = object()


def get_personal(session: Session, user: User, book: Book) -> UserBook | None:
    """הנתונים האישיים של הפרופיל על הספר, או None אם עוד לא נשמר דבר."""
    return session.get(UserBook, (user.id, book.id))


def set_personal(session: Session, user: User, book: Book, *, status=_UNSET, rating=_UNSET,
                 notes=_UNSET, wishlist=_UNSET) -> UserBook:
    """שומרת סטטוס / דירוג / הערות / משאלה של הפרופיל על הספר.

    רק שדות שהועברו משתנים; שדה שלא הועבר נשאר כפי שהיה. כדי למחוק ערך
    מעבירים None במפורש.

    Args:
        user: הפרופיל – הנתונים נשמרים רק עבורו.
        status: למשל "לקרוא", "בקריאה", "נקרא".
        rating: 0–5, אפשר חצאים (4.5).
        notes: הערות חופשיות.
        wishlist: True = ברשימת המשאלות.

    Raises:
        ValueError: דירוג מחוץ לטווח 0–5.
    """
    require(user, "personal.edit")
    ub = session.get(UserBook, (user.id, book.id))
    if ub is None:
        ub = UserBook(user_id=user.id, book_id=book.id)
        session.add(ub)
    if status is not _UNSET:
        ub.status = status
    if rating is not _UNSET:
        if rating is not None and not (0 <= Decimal(str(rating)) <= 5):
            raise ValueError("דירוג חייב להיות בין 0 ל-5")
        ub.rating = None if rating is None else Decimal(str(rating))
    if notes is not _UNSET:
        ub.notes = notes
    if wishlist is not _UNSET:
        ub.wishlist = bool(wishlist)
    session.flush()
    return ub


def add_reading(session: Session, user: User, book: Book, start: date | None,
                finish: date | None = None, notes: str | None = None) -> Reading:
    """רושמת קריאה חדשה של הספר לפרופיל (אפשר כמה קריאות לאותו ספר).

    Raises:
        ValueError: תאריך הסיום לפני תאריך ההתחלה.
    """
    require(user, "personal.edit")
    if start and finish and finish < start:
        raise ValueError("תאריך הסיום לפני תאריך ההתחלה")
    r = Reading(user_id=user.id, book_id=book.id, start_date=start, finish_date=finish, notes=notes)
    session.add(r)
    session.flush()
    return r


def finish_reading(session: Session, user: User, reading: Reading, finish: date) -> None:
    """מסמנת קריאה קיימת כגמורה בתאריך finish.

    Raises:
        PermissionError: הקריאה שייכת לפרופיל אחר.
        ValueError: הסיום לפני ההתחלה.
    """
    require(user, "personal.edit")
    if reading.user_id != user.id:
        raise PermissionError("קריאה של פרופיל אחר")
    if reading.start_date and finish < reading.start_date:
        raise ValueError("תאריך הסיום לפני תאריך ההתחלה")
    reading.finish_date = finish
    session.flush()
