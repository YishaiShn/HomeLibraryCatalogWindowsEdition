"""מודול core.stats – סטטיסטיקות קריאה (תוכנית האב, סעיף 4.11).

מה מחושב (מהקריאות שבטבלת readings, לפי אותם כללים של core.reading):
- לכל פרופיל: כמה קריאות הסתיימו, סך העמודים שנקראו, ממוצע ימי קריאה
  וממוצע עמודים ליום, וכמה ספרים בקריאה עכשיו.
- לפרופיל אחד, לפי שנת הסיום: אותם ממוצעים לכל שנה.
- לפרופיל אחד, לפי ז'אנר: אותם ממוצעים לכל ז'אנר (ספר עם כמה ז'אנרים
  נספר בכל אחד מהם).
- המהירות והאיטיות ביותר (עמודים ליום) – עד 5 בכל רשימה.

רק קריאות שהסתיימו נכנסות לממוצעים; ממוצע מהירות – רק מקריאות שיש להן
עמודים בפועל. קריאה עם סיום לפני התחלה לא נכנסת (זו שגיאה בנתונים).
הערכים לא נשמרים – מחושבים בכל בקשה.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core.genres import display_name
from homelib.core.reading import compute
from homelib.storage.models import Book, BookGenre, Genre, Reading, User


@dataclass
class _Done:
    """קריאה שהסתיימה, עם מה שצריך לסטטיסטיקה."""

    book_id: int
    title: str
    finish: date
    days: int
    pages: int | None
    ppd: float | None


def _finished(session: Session, user_id: int, today: date) -> tuple[list[_Done], int]:
    """הקריאות שהסתיימו של פרופיל, ומספר הספרים שבקריאה עכשיו."""
    done: list[_Done] = []
    in_progress = 0
    q = select(Reading, Book).join(Book, Book.id == Reading.book_id).where(Reading.user_id == user_id)
    for reading, book in session.execute(q):
        st = compute(reading.start_date, reading.finish_date, book.actual_pages, today)
        if st.in_progress:
            in_progress += 1
        elif st.days is not None and not st.error and reading.finish_date:
            done.append(_Done(book.id, book.title, reading.finish_date, st.days, book.actual_pages, st.pages_per_day))
    return done, in_progress


def _summary(items: list[_Done]) -> dict:
    """ממוצעים לקבוצת קריאות: מספר, עמודים, ממוצע ימים וממוצע עמודים ליום (מעוגלים)."""
    days = [d.days for d in items]
    ppd = [d.ppd for d in items if d.ppd is not None]
    return {"finished": len(items), "pages": sum(d.pages or 0 for d in items),
            "avg_days": round(sum(days) / len(days), 1) if days else None,
            "avg_pages_per_day": round(sum(ppd) / len(ppd), 1) if ppd else None}


def _entry(d: _Done) -> dict:
    """קריאה אחת לרשימות המהיר/האיטי."""
    return {"book_id": d.book_id, "title": d.title, "finish_date": d.finish.isoformat(), "days": d.days,
            "pages": d.pages, "pages_per_day": d.ppd}


def profile_summaries(session: Session, actor: User, today: date | None = None) -> list[dict]:
    """שורת סיכום לכל פרופיל פעיל. מי שאינו מנהל רואה רק את עצמו."""
    today = today or date.today()
    users = list(session.scalars(select(User).where(User.is_active.is_(True)).order_by(User.id)))
    if actor.role != "admin":
        users = [u for u in users if u.id == actor.id]
    out = []
    for u in users:
        done, now = _finished(session, u.id, today)
        out.append({"id": u.id, "name": u.name, "in_progress": now, **_summary(done)})
    return out


def profile_detail(session: Session, user: User, today: date | None = None) -> dict:
    """פירוט לפרופיל אחד: סיכום, לפי שנה, לפי ז'אנר, 5 המהירים ו-5 האיטיים."""
    today = today or date.today()
    done, now = _finished(session, user.id, today)
    by_year: dict[int, list[_Done]] = defaultdict(list)
    for d in done:
        by_year[d.finish.year].append(d)
    genre_of: dict[int, list[int]] = defaultdict(list)
    for bg in session.scalars(select(BookGenre).where(BookGenre.book_id.in_({d.book_id for d in done}))):
        genre_of[bg.book_id].append(bg.genre_id)
    by_genre: dict[int, list[_Done]] = defaultdict(list)
    for d in done:
        for g in genre_of.get(d.book_id, []):
            by_genre[g].append(d)
    names = {g.id: display_name(g, "he") for g in session.scalars(select(Genre).where(Genre.id.in_(by_genre.keys())))}
    timed = sorted((d for d in done if d.ppd is not None), key=lambda d: d.ppd or 0)
    return {
        "id": user.id, "name": user.name, "in_progress": now, **_summary(done),
        "by_year": [{"year": y, **_summary(items)} for y, items in sorted(by_year.items(), reverse=True)],
        "by_genre": sorted(({"genre_id": g, "genre": names.get(g, ""), **_summary(items)} for g, items in by_genre.items()),
                           key=lambda x: -x["finished"]),
        "fastest": [_entry(d) for d in reversed(timed[-5:])],
        "slowest": [_entry(d) for d in timed[:5]],
    }


__all__ = ["profile_detail", "profile_summaries"]
