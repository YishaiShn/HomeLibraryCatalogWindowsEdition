"""מודול core.table – בניית השורות לטבלה המלאה ולתצוגת ספר בודד (סעיף 6.1).

תפקיד המודול
------------
הטבלה מציגה עמודה לכל מאפיין של הספר, ועוד הנתונים האישיים של הפרופיל
הפעיל והעמודות המחושבות. כדי שזה יהיה מהיר גם עם אלפי ספרים, כל הנתונים
נטענים בכמה שאילתות מרוכזות (ולא שאילתה לכל ספר), ומורכבים לרשימת מילונים.
המיון, הסינון והתצוגות ("כל הספרים שבבית", "הספרים שלי", לפי בעלים) נעשים
בממשק, על הרשימה המלאה.

- book_rows(session, user) – שורה לכל ספר, לטבלה.
- book_detail(session, user, book_id) – כל הפרטים של ספר אחד, כולל העותקים,
  כל הקריאות של הפרופיל, השמות המלאים, וצירי הדפדוף (אותה הוצאה, אותו סופר).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core.reading import compute
from homelib.storage.models import (
    AuthorName, Book, BookAuthor, BookEditor, BookGenre, BookTranslator, Copy, CopyOwner, Cover,
    EditorName, Genre, GenreName, Language, Publisher, PublisherName, Reading,
    TranslatorName, User, UserBook,
)

PEOPLE = (
    ("authors", BookAuthor, AuthorName, "A"),
    ("translators", BookTranslator, TranslatorName, "T"),
    ("editors", BookEditor, EditorName, "E"),
)


def _num(v: Any) -> float | None:
    """Decimal → float לתשובת JSON (None נשאר None)."""
    return None if v is None else float(v)


def _iso(d: date | None) -> str | None:
    """תאריך → "YYYY-MM-DD" (None נשאר None)."""
    return d.isoformat() if d else None


def _people(session: Session, book_ids: list[int] | None) -> dict[str, dict[int, list[dict]]]:
    """טוענת את הסופרים, המתרגמים והעורכים של הספרים, לפי הסדר.

    לכל אדם מוחזר השם ששימש בספר (name) ומזהה הישות (code), וגם id של
    הישות לצורך דפדוף. book_ids=None → כל הספרים.
    """
    from homelib.storage.models import Author, Editor, Translator
    models = {"authors": Author, "translators": Translator, "editors": Editor}
    out: dict[str, dict[int, list[dict]]] = {}
    for key, link, name_model, _prefix in PEOPLE:
        ent = models[key]
        q = (select(link.book_id, link.position, ent.id, ent.code, name_model.name,
                    *( [link.role] if key == "editors" else []))
             .join(ent, ent.id == link.entity_id).join(name_model, name_model.id == link.name_id)
             .order_by(link.book_id, link.position))
        if book_ids is not None:
            q = q.where(link.book_id.in_(book_ids))
        d: dict[int, list[dict]] = defaultdict(list)
        for row in session.execute(q):
            item = {"id": row[2], "code": row[3], "name": row[4]}
            if key == "editors":
                item["role"] = row[5]
            d[row[0]].append(item)
        out[key] = d
    return out


def _publishers(session: Session) -> dict[int, dict]:
    """מילון: מזהה שם-הוצאה → {code, id, name, icon} (לכל השמות של כל ההוצאות)."""
    q = select(PublisherName.id, Publisher.id, Publisher.code, PublisherName.name, Publisher.icon_path) \
        .join(Publisher, Publisher.id == PublisherName.entity_id)
    return {r[0]: {"id": r[1], "code": r[2], "name": r[3], "icon": r[4]} for r in session.execute(q)}


def _genres(session: Session) -> tuple[dict[int, str], dict[int, list[tuple[int, bool]]]]:
    """שמות הז'אנרים (השם הראשי בעברית) והז'אנרים של כל ספר (ראשי קודם)."""
    names: dict[int, str] = {}
    for gid, name, lang, primary, kind in session.execute(
            select(GenreName.genre_id, GenreName.name, GenreName.language_code, GenreName.is_primary, GenreName.kind)):
        if kind == "name" and primary and (lang == "he" or gid not in names):
            names[gid] = name
    per_book: dict[int, list[tuple[int, bool]]] = defaultdict(list)
    for book_id, gid, primary in session.execute(select(BookGenre.book_id, BookGenre.genre_id, BookGenre.is_primary)):
        per_book[book_id].append((gid, primary))
    for lst in per_book.values():
        lst.sort(key=lambda x: not x[1])
    return names, per_book


def _copies(session: Session) -> dict[int, list[dict]]:
    """העותקים של כל ספר, עם הבעלים (מזהי פרופילים; רשימה ריקה = משותף)."""
    owners: dict[int, list[int]] = defaultdict(list)
    for copy_id, user_id in session.execute(select(CopyOwner.copy_id, CopyOwner.user_id)):
        owners[copy_id].append(user_id)
    out: dict[int, list[dict]] = defaultdict(list)
    for c in session.scalars(select(Copy).order_by(Copy.id)):
        out[c.book_id].append({
            "id": c.id, "code": c.code, "owners": owners.get(c.id, []),
            "printing_number": c.printing_number, "print_year": c.print_year,
            "location_id": c.location_id, "holding": c.holding,
            "purchase_date": _iso(c.purchase_date), "purchase_price": _num(c.purchase_price),
            "currency": c.currency, "condition": c.condition, "notes": c.notes,
        })
    return out


def _latest_readings(session: Session, user_id: int) -> dict[int, Reading]:
    """הקריאה האחרונה של הפרופיל לכל ספר (לפי תאריך התחלה, ואז לפי מזהה)."""
    latest: dict[int, Reading] = {}
    for r in session.scalars(select(Reading).where(Reading.user_id == user_id)
                             .order_by(Reading.start_date.is_(None), Reading.start_date, Reading.id)):
        latest[r.book_id] = r
    return latest


def _row(book: Book, people, publishers, genre_names, book_genres, copies, personal, reading,
         covers: set[int], users: dict[int, str], today: date) -> dict:
    """מרכיבה שורת טבלה אחת מנתונים שכבר נטענו."""
    pub = publishers.get(book.publisher_name_id) if book.publisher_name_id else None
    gl = book_genres.get(book.id, [])
    cps = copies.get(book.id, [])
    owner_ids = sorted({u for c in cps for u in c["owners"]})
    stats = compute(reading.start_date, reading.finish_date, book.actual_pages, today) if reading else None
    return {
        "id": book.id, "code": book.code, "title": book.title, "subtitle": book.subtitle,
        "original_title": book.original_title,
        "authors": people["authors"].get(book.id, []), "translators": people["translators"].get(book.id, []),
        "editors": people["editors"].get(book.id, []),
        "publisher": pub,
        "genres": [genre_names.get(g, "") for g, _ in gl], "genre_ids": [g for g, _ in gl],
        "language": book.language_code, "original_language": book.original_language_code,
        "year": book.year, "edition": book.edition, "pages": book.pages, "actual_pages": book.actual_pages,
        "isbn": book.isbn13, "barcode": book.barcode, "danacode": book.danacode,
        "series": book.series, "series_number": book.series_number, "format": book.format,
        "copies": len(cps), "copy_list": cps,
        "owners": owner_ids, "owner_names": [users[u] for u in owner_ids if u in users],
        "purchase_date": next((c["purchase_date"] for c in cps if c["purchase_date"]), None),
        "purchase_price": sum(c["purchase_price"] or 0 for c in cps) or None,
        "status": personal.status if personal else None,
        "rating": _num(personal.rating) if personal else None,
        "notes": personal.notes if personal else None,
        "wishlist": bool(personal.wishlist) if personal else False,
        "start_date": _iso(reading.start_date) if reading else None,
        "finish_date": _iso(reading.finish_date) if reading else None,
        "reading_days": stats.days if stats else None,
        "in_progress": stats.in_progress if stats else False,
        "pages_per_day": stats.pages_per_day if stats else None,
        "reading_hint": (stats.error or stats.hint) if stats else None,
        "has_cover": book.id in covers,
        "created_at": book.created_at.isoformat() if book.created_at else None,
    }


def book_rows(session: Session, user: User, today: date | None = None) -> list[dict]:
    """שורה לכל ספר בקטלוג, עם הנתונים האישיים של הפרופיל user.

    Args:
        session: ה-Session הפעיל.
        user: הפרופיל הפעיל – הסטטוס, הדירוג, ההערות והקריאה האחרונה שלו.
        today: "היום" לחישוב ספר שבקריאה (לבדיקות).

    Returns:
        list[dict]: שורות לפי סדר הכותר. המפתחות מתוארים ב-_row.
    """
    today = today or date.today()
    people = _people(session, None)
    publishers = _publishers(session)
    genre_names, book_genres = _genres(session)
    copies = _copies(session)
    personal = {ub.book_id: ub for ub in session.scalars(select(UserBook).where(UserBook.user_id == user.id))}
    readings = _latest_readings(session, user.id)
    covers = set(session.scalars(select(Book.id).where(Book.cover_id.is_not(None))))
    users = {u.id: u.name for u in session.scalars(select(User))}
    books = session.scalars(select(Book).order_by(Book.title_norm)).all()
    return [_row(b, people, publishers, genre_names, book_genres, copies, personal.get(b.id), readings.get(b.id),
                 covers, users, today) for b in books]


def axes_for(session: Session, book: Book) -> dict:
    """צירי הדפדוף של ספר (סעיף 6.1): אותה הוצאה ואותו סופר.

    Returns:
        {"publisher": [ids לפי שם כותר], "authors": [{"code", "name", "ids": [לפי שנה ואז שם]}]}
        ציר הטבלה נבנה בממשק, מהסדר שהיה בטבלה ברגע הכניסה.
    """
    result: dict[str, Any] = {"publisher": [], "authors": []}
    if book.publisher_id:
        result["publisher"] = list(session.scalars(
            select(Book.id).where(Book.publisher_id == book.publisher_id).order_by(Book.title_norm, Book.id)))
    from homelib.storage.models import Author
    links = session.execute(select(BookAuthor.entity_id, Author.code, AuthorName.name)
                            .join(Author, Author.id == BookAuthor.entity_id)
                            .join(AuthorName, AuthorName.id == BookAuthor.name_id)
                            .where(BookAuthor.book_id == book.id).order_by(BookAuthor.position)).all()
    for author_id, code, name in links:
        ids = list(session.scalars(
            select(Book.id).join(BookAuthor, BookAuthor.book_id == Book.id)
            .where(BookAuthor.entity_id == author_id)
            .order_by(Book.year.is_(None), Book.year, Book.title_norm, Book.id)))
        result["authors"].append({"code": code, "name": name, "ids": ids})
    return result


def book_detail(session: Session, user: User, book_id: int, today: date | None = None) -> dict | None:
    """כל הפרטים של ספר אחד לתצוגת ספר בודד.

    Returns:
        dict | None: שורת הטבלה של הספר ועוד – summary, כל הקריאות של
        הפרופיל עם הסטטיסטיקה של כל אחת, כתובת המקור של העטיפה, וצירי
        הדפדוף. None אם הספר לא קיים.
    """
    today = today or date.today()
    book = session.get(Book, book_id)
    if book is None:
        return None
    people = _people(session, [book_id])
    genre_names, book_genres = _genres(session)
    personal = session.get(UserBook, (user.id, book_id))
    readings = list(session.scalars(select(Reading).where(Reading.user_id == user.id, Reading.book_id == book_id)
                                    .order_by(Reading.start_date.is_(None), Reading.start_date, Reading.id)))
    users = {u.id: u.name for u in session.scalars(select(User))}
    copies = _copies(session)
    row = _row(book, people, _publishers(session), genre_names, book_genres, {book_id: copies.get(book_id, [])},
               personal, readings[-1] if readings else None, {book_id} if book.cover_id else set(),
               users, today)
    row["summary"] = book.summary
    row["readings"] = []
    for r in readings:
        st = compute(r.start_date, r.finish_date, book.actual_pages, today)
        row["readings"].append({"id": r.id, "start_date": _iso(r.start_date), "finish_date": _iso(r.finish_date),
                                "days": st.days, "in_progress": st.in_progress, "pages_per_day": st.pages_per_day,
                                "hint": st.error or st.hint, "notes": r.notes})
    cover = session.get(Cover, book.cover_id) if book.cover_id else None
    row["cover_source"] = cover.source_url if cover else None
    lang = session.get(Language, book.language_code) if book.language_code else None
    row["direction"] = lang.direction if lang else "rtl"
    row["axes"] = axes_for(session, book)
    return row
