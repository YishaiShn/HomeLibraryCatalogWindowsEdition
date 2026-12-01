"""מודול core.review – תור "לאישור": פריטים שמחכים להחלטה של המשתמש.

תפקיד המודול
------------
כשייבוא נתקל בערך שאי אפשר להחליט עליו לבד – שם סופר שלא קיים בטבלה, שם
שתואם לכמה סופרים, ספר כפול – הוא לא מנחש. הספר נשמר בלי הקישור
הזה, ונוצר פריט בתור (טבלת review_queue) עם כל מה שצריך כדי להחליט.

סוגי פריטים (kind)
------------------
person_unknown    – שם סופר/מתרגם/עורך שלא נמצא. payload: book_id, role
                    (author/translator/editor), name, position, suggestions.
person_ambiguous  – שם שתואם לכמה ישויות. payload: כמו למעלה + candidates.
genre_unknown     – ז'אנר שהגיע ממקור חיצוני ולא קיים בעץ. payload: book_id, name.
notion_duplicate  – ספר שנראה כפול של ספר שכבר יובא (נוצר בייבוא מ-Notion
                    בגרסת ה-Mac; קיים רק בקטלוג שהועבר משם). payload:
                    title, existing_book_id, existing_code, row.
cover_pending     – כתובת עטיפה שעוד לא הורדה. payload: book_id, url.
                    (ההורדה עצמה – בשלב 5.)

במהדורת Windows אין סנכרון עם Notion; פריטי notion_trashed נסגרים
אוטומטית (core.legacy).

פתרון (resolve_person)
----------------------
use=<מזהה ישות>   → הספר מקושר לישות הזאת; השם נוסף לה כשם נוסף אם חסר.
create=True       → נוצרת ישות חדשה בשם הזה והספר מקושר אליה.
skip=True         → הפריט נסגר בלי קישור.
ז'אנר (resolve_genre_item): use_genre / create / skip – ראו שם.
כפול (resolve_duplicate): "copy" – עותק נוסף לספר הקיים; "ignore" – סגירה.
בקישור (use / create), פריטים פתוחים אחרים עם אותו שם בדיוק ואותו תפקיד
נפתרים יחד איתו. create_all_unknown() יוצרת ישויות לכל השמות שלא נמצאו
בבת אחת – רק כשהמשתמש בוחר בזה במפורש.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core import entities as ent
from homelib.core.users import require
from homelib.storage.models import (Book, BookAuthor, BookEditor, BookGenre, BookTranslator, Genre, ReviewItem, User,
                                    utcnow)

_LINK = {"author": BookAuthor, "translator": BookTranslator, "editor": BookEditor}


def add_item(session: Session, kind: str, payload: dict[str, Any], dedupe_keys: tuple[str, ...] = ()) -> ReviewItem:
    """מוסיפה פריט לתור, אלא אם כבר יש פריט פתוח זהה.

    Args:
        kind: סוג הפריט (ראו בתיעוד המודול).
        payload: הנתונים להחלטה (נשמרים כ-JSON).
        dedupe_keys: שדות ב-payload שמזהים פריט זהה (למשל ("book_id", "name")),
            כדי שהרצה חוזרת של ייבוא לא תכפיל פריטים.

    Returns:
        ReviewItem: הפריט החדש או הקיים.
    """
    if dedupe_keys:
        for item in session.scalars(select(ReviewItem).where(ReviewItem.kind == kind, ReviewItem.status == "pending")):
            if all(item.payload.get(k) == payload.get(k) for k in dedupe_keys):
                return item
    item = ReviewItem(kind=kind, payload=payload)
    session.add(item)
    session.flush()
    return item


def pending(session: Session, kind: str | None = None) -> list[ReviewItem]:
    """כל הפריטים הפתוחים בתור (או מסוג מסוים), מהישן לחדש."""
    q = select(ReviewItem).where(ReviewItem.status == "pending").order_by(ReviewItem.id)
    if kind:
        q = q.where(ReviewItem.kind == kind)
    return list(session.scalars(q))


def _close(item: ReviewItem, status: str) -> None:
    """סוגרת פריט עם סטטוס (resolved / skipped) ומועד."""
    item.status = status
    item.resolved_at = utcnow()


def resolve_person(session: Session, actor: User, item: ReviewItem, *, use: str | None = None,
                   create: bool = False, skip: bool = False) -> Any | None:
    """פותרת פריט person_unknown / person_ambiguous.

    Args:
        actor: מי שמחליט (צריך הרשאת book.edit).
        item: הפריט.
        use: מזהה ישות קיימת (A-0012 / T-0003 / E-0001) לקשר אליה.
        create: ליצור ישות חדשה בשם שבפריט.
        skip: לסגור בלי קישור.

    Returns:
        הישות שקושרה, או None אם דולג.

    Raises:
        ValueError: לא נבחרה בדיוק אחת מהאפשרויות, או מזהה לא נמצא.
    """
    require(actor, "book.edit")
    if item.kind not in ("person_unknown", "person_ambiguous"):
        raise ValueError(item.kind)
    if sum([bool(use), create, skip]) != 1:
        raise ValueError("בחר בדיוק אחת: use / create / skip")
    if skip:
        _close(item, "skipped")
        return None
    p = item.payload
    kind = ent.kind_of(p["role"])
    if use:
        entity = session.scalars(select(kind.model).where(kind.model.code == use)).first()
        if entity is None:
            raise ValueError(f"{use} לא נמצא")
        name = ent.add_name(session, actor, kind, entity, p["name"])
    else:
        entity = ent.create_entity(session, actor, kind, p["name"], source=p.get("source", "review"))
        name = entity.names[0]
    link_person(session, p["role"], session.get(Book, p["book_id"]), entity, name, p.get("position", 0))
    _close(item, "resolved")
    # אותו שם בדיוק בספרים אחרים (למשל שלושה ספרים של אורסולה לה גווין) –
    # מקושר לאותה ישות, כדי שלא יהיה צריך להחליט שוב ושלא תיווצר כפילות
    norm = ent.normalize_name(p["name"])
    for other in pending(session):
        q = other.payload
        if other.kind in ("person_unknown", "person_ambiguous") and q["role"] == p["role"] \
                and ent.normalize_name(q["name"]) == norm:
            other_name = ent.add_name(session, actor, kind, entity, q["name"])
            link_person(session, q["role"], session.get(Book, q["book_id"]), entity, other_name, q.get("position", 0))
            _close(other, "resolved")
    return entity


def create_all_unknown(session: Session, actor: User, role: str | None = None) -> int:
    """יוצרת ישות חדשה לכל שם שלא נמצא (person_unknown), ומקשרת את הספרים.

    שמות זהים (אחרי נרמול) הופכים לישות אחת. פריטים עמומים
    (person_ambiguous) לא נוגעים – בהם צריך לבחור בין ישויות קיימות.

    Args:
        actor: מי שמחליט (book.edit + entity.add).
        role: להגביל לסוג אחד (author / translator / editor); None = כולם.

    Returns:
        int: כמה ישויות חדשות נוצרו.
    """
    created = 0
    for item in pending(session, "person_unknown"):
        if item.status != "pending" or (role and item.payload["role"] != role):
            continue
        resolve_person(session, actor, item, create=True)
        created += 1
    return created


def link_person(session: Session, role: str, book: Book, entity: Any, name: Any, position: int) -> None:
    """מוסיפה קישור ספר↔אדם במיקום position, אם הוא עוד לא קיים."""
    model = _LINK[role]
    if session.get(model, (book.id, entity.id)) is None:
        session.add(model(book_id=book.id, entity_id=entity.id, name_id=name.id, position=position))
        session.flush()
    from homelib.core.books import refresh_search_index
    refresh_search_index(session, book)


# ---------------------------------------------------------------- ז'אנרים וכפולים

def resolve_genre_item(session: Session, actor: User, item: ReviewItem, *, use_genre: int | None = None,
                       create: bool = False, skip: bool = False) -> Genre | None:
    """פותרת פריט genre_unknown: ז'אנר שהגיע ממקור חיצוני ולא קיים בעץ.

    Args:
        actor: מי שמחליט (book.edit; לשיוך כשם חלופי – genre.manage; לז'אנר חדש – genre.add).
        item: הפריט.
        use_genre: מזהה ז'אנר קיים – הספר מקבל אותו, והשם נשמר כשם חלופי שלו
            (בפעם הבאה הוא יזוהה לבד).
        create: ז'אנר עליון חדש בשם הזה.
        skip: סגירה בלי שינוי.

    פריטים פתוחים אחרים עם אותו שם נפתרים יחד איתו.

    Returns:
        Genre | None: הז'אנר שנבחר / נוצר, או None בדילוג.

    Raises:
        ValueError: לא נבחרה בדיוק אחת מהאפשרויות, או ז'אנר לא נמצא.
    """
    from homelib.core.books import mark_changed
    from homelib.core.genres import create_genre, map_external_category

    require(actor, "book.edit")
    if sum([use_genre is not None, create, skip]) != 1:
        raise ValueError("בחר בדיוק אחת: use_genre / create / skip")
    name = item.payload["name"]
    genre = None
    if use_genre is not None:
        genre = session.get(Genre, use_genre)
        if genre is None:
            raise ValueError("הז'אנר לא נמצא")
        require(actor, "genre.manage")
        map_external_category(session, actor, genre, name)
    elif create:
        require(actor, "genre.add")
        genre = create_genre(session, name.strip())
    for it in [i for i in pending(session, "genre_unknown") if i.payload.get("name") == name]:
        book = session.get(Book, it.payload.get("book_id"))
        if genre is not None and book is not None:
            current = list(session.scalars(select(BookGenre.genre_id).where(BookGenre.book_id == book.id)))
            if genre.id not in current:
                session.add(BookGenre(book_id=book.id, genre_id=genre.id, is_primary=not current))
                mark_changed(session, book)
        _close(it, "skipped" if skip else "resolved")
    session.flush()
    return genre


def _row_date(row: dict, key: str) -> date | None:
    """תאריך ("2025-12-31" או ISO מלא) מתוך שורת הייבוא; None לערך ריק או לא תקין."""
    text = (row.get(key) or "").strip() if isinstance(row.get(key), str) else row.get(key)
    if not text:
        return None
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _row_price(row: dict, key: str) -> Decimal | None:
    """מחיר מתוך שורת הייבוא; None לערך ריק או לא מספרי."""
    v = row.get(key)
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        return Decimal(str(v).strip())
    except InvalidOperation:
        return None


def resolve_duplicate(session: Session, actor: User, item: ReviewItem, action: str) -> None:
    """פותרת פריט notion_duplicate (ספר כפול מהייבוא).

    Args:
        action: "copy" – עותק נוסף לספר הקיים, עם תאריך ומחיר הרכישה מהשורה
            שיובאה (אם יש); "ignore" – סגירה בלי שינוי.

    Raises:
        ValueError: פעולה לא מוכרת, או שהספר הקיים כבר נמחק.
    """
    from homelib.core import books as bk

    require(actor, "book.edit")
    p = item.payload
    if action == "copy":
        book = session.get(Book, p.get("existing_book_id"))
        if book is None:
            raise ValueError("הספר הקיים כבר לא קיים")
        row = p.get("row") or {}
        price = _row_price(row, "Purchase ")
        bk.add_copy(session, actor, book, bk.CopyInput(
            owners=[], purchase_date=_row_date(row, "date:Date Bought:start"),
            purchase_price=price, currency="ILS" if price is not None else None))
    elif action != "ignore":
        raise ValueError("פעולה לא מוכרת")
    _close(item, "resolved")
    session.flush()
