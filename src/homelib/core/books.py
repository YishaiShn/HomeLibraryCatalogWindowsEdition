"""מודול core.books – ספרים ועותקים: יצירה, מפתח ייחודיות, כפילויות ובעלות (סעיף 4.8).

תפקיד המודול
------------
"ספר" הוא כותר במהדורה מסוימת, עם כל מה שמשותף לעותקים שלו. "עותק" הוא
פריט פיזי על המדף. המודול:
- יוצר ספר עם מזהה קבוע B-000123, ואיתו עותק ראשון B-000123-1 שנוצר
  אוטומטית (create_book);
- מחשב את מפתח הייחודיות ברקוד + ISBN-13 + מספר מהדורה, ומזהה כפילויות
  לפני שמירה (find_duplicates). ספר בלי ברקוד ובלי ISBN נבדק לפי שם +
  סופרים + הוצאה + שנה;
- כשמוסיפים ספר שכבר קיים: on_duplicate="error" (ברירת מחדל – הממשק
  שואל), "open" (פתח את הקיים) או "copy" (עותק נוסף לספר הקיים);
- מוסיף עותקים (add_copy) וקובע בעלים לעותק (set_owners). אין בעלים = משותף;
- מעדכן ברקוד/ISBN/מהדורה, ומזהה התנגשות עם ספר אחר (update_keys);
- מקשר סופרים, מתרגמים, עורכים, הוצאה וז'אנרים, עם השם ששימש בספר;
- מתחזק את אינדקס החיפוש המלא books_fts (refresh_search_index).

איך מעבירים שם של ישות
----------------------
בכל מקום שמקבל סופר/מתרגם/עורך/הוצאה אפשר להעביר:
- מחרוזת – תפוענח ב-entities.resolve_for_book (קיים / חדש / AmbiguousName);
- EntityRef(entity, name) – כשהמשתמש כבר בחר ישות ושם בהשלמה האוטומטית.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Iterable

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from homelib.core import entities as ent
from homelib.core.genres import resolve_genre
from homelib.core.ids import copy_code, next_code
from homelib.core.normalize import (classify_scan, guess_language, normalize_barcode, normalize_edition,
                                    normalize_isbn, normalize_name)
from homelib.core.users import require
from homelib.storage.models import (
    Book, BookAuthor, BookEditor, BookGenre, BookTranslator, Copy, CopyOwner, User,
)


@dataclass
class EntityRef:
    """ישות ושם שנבחרו מראש (מתוך ההשלמה האוטומטית). role – לעורכים בלבד."""

    entity: Any
    name: Any
    role: str | None = None


@dataclass
class EditorInput:
    """עורך כמחרוזת עם תפקיד: EditorInput("רינה ליטווין", "עורכת תרגום")."""

    name: str
    role: str = "עורך"


class DuplicateBook(Exception):
    """הספר כבר קיים בקטלוג. existing – הספרים שנמצאו (לרוב אחד)."""

    def __init__(self, existing: list[Book]):
        """existing – רשימת הספרים הזהים שנמצאו."""
        super().__init__(f"duplicate of {[b.code for b in existing]}")
        self.existing = existing


class KeyConflict(Exception):
    """שינוי ברקוד/ISBN/מהדורה הופך את הספר לזהה לספר אחר; המנהל יכול למזג."""

    def __init__(self, other: Book):
        """other – הספר האחר שכבר מחזיק במפתח הזה."""
        super().__init__(f"conflicts with {other.code}")
        self.other = other


@dataclass
class CopyInput:
    """פרטי עותק ביצירת ספר או בהוספת עותק."""

    owners: list[User] | None = None   # None → מי שמוסיף; [] → משותף
    printing_number: int | None = None
    print_year: int | None = None
    location_id: int | None = None
    holding: str | None = None
    purchase_date: date | None = None
    purchase_price: Decimal | None = None
    currency: str | None = "ILS"
    condition: str | None = None
    notes: str | None = None


# ---------------------------------------------------------------- מפתח וכפילויות

def make_uniq_key(barcode_norm: str | None, isbn13: str | None, edition_num: int | None) -> str | None:
    """בונה את מפתח הייחודיות "ברקוד|ISBN|מהדורה".

    Returns:
        str | None: None כשאין לא ברקוד ולא ISBN – אז הייחודיות נבדקת לפי
        שם+סופרים+הוצאה+שנה (find_duplicates).
    """
    if not barcode_norm and not isbn13:
        return None
    return f"{barcode_norm or ''}|{isbn13 or ''}|{edition_num or ''}"


def normalize_keys(barcode: str | None, isbn: str | None, edition: str | None) -> dict[str, Any]:
    """מנרמלת את שדות הזיהוי של ספר ומחזירה את כל העמודות שנגזרות מהם.

    - isbn שהוזן (10 או 13 ספרות, עם מקפים או בלי) → isbn13.
    - barcode שהוזן: אם הוא ISBN תקין (978/979) הוא משמש גם כ-ISBN כשלא
      הוזן ISBN נפרד; אחרת הוא נשמר כברקוד בספרות בלבד.
    - edition → edition_num.

    Returns:
        dict עם barcode, barcode_norm, isbn13, edition, edition_num, uniq_key.
    """
    isbn13 = normalize_isbn(isbn)
    scan_isbn, barcode_norm = classify_scan(barcode) if barcode else (None, None)
    isbn13 = isbn13 or scan_isbn
    edition_num = normalize_edition(edition)
    return {
        "barcode": barcode.strip() if barcode else None,
        "barcode_norm": barcode_norm,
        "isbn13": isbn13,
        "edition": edition.strip() if edition else None,
        "edition_num": edition_num,
        "uniq_key": make_uniq_key(barcode_norm, isbn13, edition_num),
    }


def find_duplicates(session: Session, *, uniq_key: str | None, title: str | None = None,
                    author_ids: Iterable[int] = (), publisher_id: int | None = None,
                    year: int | None = None, exclude_id: int | None = None) -> list[Book]:
    """מחפשת ספרים קיימים שזהים לספר שעומדים לשמור.

    - יש uniq_key → ספר עם אותו מפתח (ברקוד + ISBN + מהדורה).
    - אין uniq_key → ספרים בלי ברקוד ו-ISBN, עם אותו שם (מנורמל), אותה
      קבוצת סופרים, אותה הוצאה ואותה שנה.

    Args:
        exclude_id: ספר להתעלם ממנו (הספר עצמו, בעדכון).

    Returns:
        list[Book]: הספרים הזהים; רשימה ריקה אם אין.
    """
    if uniq_key:
        q = select(Book).where(Book.uniq_key == uniq_key)
        if exclude_id:
            q = q.where(Book.id != exclude_id)
        return list(session.scalars(q))
    if not title:
        return []
    q = select(Book).where(Book.title_norm == normalize_name(title), Book.uniq_key.is_(None))
    if exclude_id:
        q = q.where(Book.id != exclude_id)
    wanted = set(author_ids)
    result = []
    for book in session.scalars(q):
        if book.publisher_id != publisher_id or book.year != year:
            continue
        have = set(session.scalars(select(BookAuthor.entity_id).where(BookAuthor.book_id == book.id)))
        if have == wanted:
            result.append(book)
    return result


# ---------------------------------------------------------------- יצירה

def _resolve(session: Session, actor: User, kind: str, item: str | EntityRef, language: str | None):
    """הופכת מחרוזת או EntityRef ל-(entity, name)."""
    if isinstance(item, EntityRef):
        return item.entity, item.name
    entity, name, _created = ent.resolve_for_book(session, actor, kind, item, language)
    return entity, name


def create_book(session: Session, actor: User, *, title: str,
                authors: list[str | EntityRef] = (), translators: list[str | EntityRef] = (),
                editors: list[str | EditorInput | EntityRef] = (), publisher: str | EntityRef | None = None,
                genres: list[str] = (), barcode: str | None = None, isbn: str | None = None,
                edition: str | None = None, on_duplicate: str = "error", copy: CopyInput | None = None,
                **fields: Any) -> tuple[Book, Copy, str]:
    """יוצרת ספר חדש עם עותק ראשון, אחרי בדיקת כפילויות.

    Args:
        actor: מי שמוסיף; צריך הרשאת book.add.
        title: הכותר (חובה).
        authors / translators / editors: לפי הסדר שבו יוצגו; הראשון = ראשי.
        publisher: ההוצאה.
        genres: שמות ז'אנרים; הראשון מסומן כראשי. ז'אנר לא קיים נוצר.
        barcode / isbn / edition: שדות הזיהוי; ראו normalize_keys.
        on_duplicate: מה לעשות אם הספר כבר קיים –
            "error" → DuplicateBook (הממשק שואל את המשתמש);
            "open"  → מחזירה את הספר הקיים בלי שינוי;
            "copy"  → מוסיפה עותק לספר הקיים.
        copy: פרטי העותק (בעלים, רכישה, מיקום...); None → עותק עם ברירות
            מחדל, ששייך למי שמוסיף.
        **fields: שאר עמודות הספר (subtitle, original_title, year, pages,
            actual_pages, language_code, original_language_code, danacode,
            format, series, series_number, summary).

    Returns:
        (book, copy, outcome): outcome הוא "created", "opened" או "copy_added".
        ב-"opened" ה-copy הוא העותק הראשון של הספר הקיים.

    Raises:
        DuplicateBook: on_duplicate="error" והספר קיים.
        entities.AmbiguousName: שם שתואם לכמה ישויות – הממשק מציג בחירה.
    """
    require(actor, "book.add")
    if on_duplicate not in ("error", "open", "copy"):
        raise ValueError(on_duplicate)
    title = " ".join(title.split())
    if not title:
        raise ValueError("כותר חובה")
    keys = normalize_keys(barcode, isbn, edition)
    language = fields.get("language_code") or guess_language(title)

    author_pairs = [_resolve(session, actor, "author", a, None) for a in authors]
    pub_pair = _resolve(session, actor, "publisher", publisher, None) if publisher else None

    dups = find_duplicates(session, uniq_key=keys["uniq_key"], title=title,
                           author_ids=[e.id for e, _ in author_pairs],
                           publisher_id=pub_pair[0].id if pub_pair else None, year=fields.get("year"))
    if dups:
        existing = dups[0]
        if on_duplicate == "error":
            raise DuplicateBook(dups)
        if on_duplicate == "open":
            return existing, existing.copies[0], "opened"
        return existing, add_copy(session, actor, existing, copy), "copy_added"

    book = Book(code=next_code(session, "B"), title=title, title_norm=normalize_name(title),
                language_code=language, **keys,
                **{k: v for k, v in fields.items() if k != "language_code"})
    if pub_pair:
        book.publisher_id, book.publisher_name_id = pub_pair[0].id, pub_pair[1].id
    session.add(book)
    session.flush()

    _link(session, BookAuthor, book, author_pairs)
    _link(session, BookTranslator, book, [_resolve(session, actor, "translator", t, None) for t in translators])
    editor_pairs, roles = [], []
    for e in editors:
        if isinstance(e, EditorInput):
            editor_pairs.append(_resolve(session, actor, "editor", e.name, None))
            roles.append(e.role)
        else:
            editor_pairs.append(_resolve(session, actor, "editor", e, None))
            roles.append(getattr(e, "role", None) or "עורך")
    _link(session, BookEditor, book, editor_pairs, roles)
    set_genres(session, actor, book, genres)

    first = _new_copy(session, actor, book, copy or CopyInput())
    refresh_search_index(session, book)
    return book, first, "created"


def _link(session: Session, model: type, book: Book, pairs: list[tuple[Any, Any]],
          roles: list[str] | None = None) -> None:
    """מחליפה את כל הקישורים של הספר בטבלת קישור אחת, לפי הסדר שהתקבל.

    ישות שמופיעה פעמיים נשמרת פעם אחת (במקום הראשון).
    """
    mark_changed(session, book)
    session.execute(delete(model).where(model.book_id == book.id))
    seen = set()
    for pos, (entity, name) in enumerate(pairs):
        if entity.id in seen:
            continue
        seen.add(entity.id)
        extra = {"role": roles[pos]} if roles else {}
        session.add(model(book_id=book.id, entity_id=entity.id, name_id=name.id, position=pos, **extra))
    session.flush()


def set_people(session: Session, actor: User, book: Book, kind: str,
               items: list[str | EntityRef | EditorInput]) -> None:
    """מחליפה את רשימת הסופרים / המתרגמים / העורכים של ספר (בסדר החדש)."""
    require(actor, "book.edit")
    model = {"author": BookAuthor, "translator": BookTranslator, "editor": BookEditor}[kind]
    pairs, roles = [], []
    for it in items:
        name = it.name if isinstance(it, EditorInput) else it
        pairs.append(_resolve(session, actor, kind, name, None))
        roles.append(it.role if isinstance(it, (EditorInput, EntityRef)) and it.role else "עורך")
    _link(session, model, book, pairs, roles if kind == "editor" else None)
    refresh_search_index(session, book)


def set_publisher(session: Session, actor: User, book: Book, publisher: str | EntityRef | None) -> None:
    """קובעת את ההוצאה של הספר ואת השם שלה שהופיע בספר (None = ללא הוצאה)."""
    require(actor, "book.edit")
    if publisher is None:
        book.publisher_id = book.publisher_name_id = None
    else:
        entity, name = _resolve(session, actor, "publisher", publisher, None)
        book.publisher_id, book.publisher_name_id = entity.id, name.id
    session.flush()
    refresh_search_index(session, book)


def mark_changed(session: Session, book: Book) -> None:
    """מסמנת שהספר השתנה (session.info["changed_books"]).

    בגרסת ה-Mac זה הזין את התור היוצא ל-Notion; במהדורת Windows אין סנכרון,
    והסימון נשאר כנקודת חיבור למעקב שינויים עתידי (למשל גיבוי). צריך את זה אחרי פקודות DELETE / UPDATE "גורפות" (session.execute), כי
    הן עוקפות את מעקב השינויים של SQLAlchemy.
    """
    if book.id is not None:
        session.info.setdefault("changed_books", set()).add(book.id)


def set_genres(session: Session, actor: User, book: Book, names: list[str]) -> None:
    """מחליפה את הז'אנרים של הספר; הראשון ברשימה הוא הז'אנר הראשי."""
    mark_changed(session, book)
    session.execute(delete(BookGenre).where(BookGenre.book_id == book.id))
    seen = set()
    for i, name in enumerate(n for n in names if n and n.strip()):
        genre, _ = resolve_genre(session, actor, name)
        if genre.id in seen:
            continue
        seen.add(genre.id)
        session.add(BookGenre(book_id=book.id, genre_id=genre.id, is_primary=(i == 0)))
    session.flush()


# ---------------------------------------------------------------- עותקים ובעלות

def _new_copy(session: Session, actor: User, book: Book, data: CopyInput) -> Copy:
    """יוצרת עותק עם המספר הפנוי הבא (B-000123-N), בלי בדיקת הרשאה."""
    used = [int(c.code.rsplit("-", 1)[1]) for c in book.copies]
    n = max(used, default=0) + 1
    values = {k: v for k, v in data.__dict__.items() if k != "owners"}
    c = Copy(code=copy_code(book.code, n), book_id=book.id, **values)
    book.copies.append(c)
    session.flush()
    owners = [actor] if data.owners is None else data.owners
    for u in owners:
        session.add(CopyOwner(copy_id=c.id, user_id=u.id))
    session.flush()
    return c


def add_copy(session: Session, actor: User, book: Book, data: CopyInput | None = None) -> Copy:
    """מוסיפה עותק נוסף לספר קיים ("עותק נוסף"). מספרי עותקים לא ממוחזרים
    כל עוד העותק עם המספר הגבוה קיים; המספר הבא = הגבוה הקיים + 1."""
    require(actor, "book.add")
    return _new_copy(session, actor, book, data or CopyInput())


def set_owners(session: Session, actor: User, copy: Copy, owners: list[User]) -> None:
    """קובעת את בעלי העותק ("שייך ל"). רשימה ריקה = משותף לכל הבית.

    זמין לכל בני הבית (owner.change), לא רק למנהל.
    """
    require(actor, "owner.change")
    session.execute(delete(CopyOwner).where(CopyOwner.copy_id == copy.id))
    for u in {u.id: u for u in owners}.values():
        session.add(CopyOwner(copy_id=copy.id, user_id=u.id))
    session.flush()


def owners_of(session: Session, copy: Copy) -> list[int]:
    """מזהי הפרופילים שהעותק שייך להם; רשימה ריקה = משותף."""
    return list(session.scalars(select(CopyOwner.user_id).where(CopyOwner.copy_id == copy.id)))


def books_owned_by(session: Session, user: User) -> list[Book]:
    """הספרים שלפחות עותק אחד שלהם שייך לפרופיל (התצוגה "הספרים שלי")."""
    return list(session.scalars(
        select(Book).join(Copy, Copy.book_id == Book.id).join(CopyOwner, CopyOwner.copy_id == Copy.id)
        .where(CopyOwner.user_id == user.id).distinct().order_by(Book.title_norm)))


# ---------------------------------------------------------------- עדכון ומחיקה

def update_keys(session: Session, actor: User, book: Book, *, barcode: str | None = None,
                isbn: str | None = None, edition: str | None = None) -> None:
    """מעדכנת ברקוד / ISBN / מהדורה ומחשבת מחדש את מפתח הייחודיות.

    Raises:
        KeyConflict: המפתח החדש זהה לספר אחר. הספר לא משתנה; הממשק מציע
            למנהל למזג את שני הספרים.
    """
    require(actor, "book.edit")
    keys = normalize_keys(barcode, isbn, edition)
    if keys["uniq_key"]:
        other = session.scalars(select(Book).where(Book.uniq_key == keys["uniq_key"], Book.id != book.id)).first()
        if other is not None:
            raise KeyConflict(other)
    for k, v in keys.items():
        setattr(book, k, v)
    session.flush()
    refresh_search_index(session, book)


def update_fields(session: Session, actor: User, book: Book, **fields: Any) -> None:
    """מעדכנת שדות פשוטים של ספר (כותר, שנה, עמודים, תקציר...).

    שדות הזיהוי (barcode/isbn/edition) מתעדכנים רק דרך update_keys, כדי
    שבדיקת ההתנגשות לא תידלג.
    """
    require(actor, "book.edit")
    forbidden = {"barcode", "isbn13", "barcode_norm", "edition", "edition_num", "uniq_key", "code", "id"}
    bad = forbidden & fields.keys()
    if bad:
        raise ValueError(f"use update_keys for {sorted(bad)}")
    for k, v in fields.items():
        setattr(book, k, v)
    if "title" in fields:
        book.title = " ".join(book.title.split())
        book.title_norm = normalize_name(book.title)
    session.flush()
    refresh_search_index(session, book)


def delete_book(session: Session, actor: User, book: Book) -> None:
    """מוחקת ספר וכל העותקים, הקישורים והנתונים האישיים שלו (מנהל בלבד).

    המזהה B-xxxxxx שלו לא יוקצה שוב.
    """
    require(actor, "book.delete")
    session.execute(text("DELETE FROM books_fts WHERE book_id = :id"), {"id": book.id})
    session.delete(book)
    session.flush()


# ---------------------------------------------------------------- חיפוש

def _names_for(session: Session, model: type, name_model: type, book_id: int) -> list[str]:
    """השמות ששימשו בספר בטבלת קישור אחת, ועוד כל שאר השמות של אותן ישויות."""
    ids = list(session.scalars(select(model.entity_id).where(model.book_id == book_id)))
    if not ids:
        return []
    return list(session.scalars(select(name_model.name).where(name_model.entity_id.in_(ids))))


def refresh_search_index(session: Session, book: Book) -> None:
    """כותבת מחדש את שורת הספר ב-books_fts.

    הטקסט כולל: כותר, כותר משנה, שם מקורי, סדרה, ISBN, ברקוד, דאנאקוד,
    וכל השמות (בכל השפות) של הסופרים, המתרגמים, העורכים וההוצאה – כך
    שחיפוש "Grisham" ימצא גם את "תיק שקנאי".
    """
    from homelib.storage.models import AuthorName, EditorName, PublisherName, TranslatorName
    parts = [book.title, book.subtitle, book.original_title, book.series,
             book.isbn13, book.barcode_norm, book.danacode]
    parts += _names_for(session, BookAuthor, AuthorName, book.id)
    parts += _names_for(session, BookTranslator, TranslatorName, book.id)
    parts += _names_for(session, BookEditor, EditorName, book.id)
    if book.publisher_id:
        parts += list(session.scalars(select(PublisherName.name).where(PublisherName.entity_id == book.publisher_id)))
    # נשמר מנורמל (בלי ניקוד, אותיות סופיות רגילות), כמו השאילתה ב-search_books
    body = normalize_name(" ".join(p for p in parts if p))
    session.execute(text("DELETE FROM books_fts WHERE book_id = :id"), {"id": book.id})
    session.execute(text("INSERT INTO books_fts(book_id, body) VALUES (:id, :body)"), {"id": book.id, "body": body})


def search_books(session: Session, query: str, limit: int = 50) -> list[Book]:
    """חיפוש מלא בספרים (FTS5). כל מילה בשאילתה מחופשת כתחילית ("גריש*").

    Returns:
        list[Book]: לפי רלוונטיות (bm25).
    """
    words = [w for w in normalize_name(query).split() if w]
    if not words:
        return []
    match = " ".join(f'"{w}"*' for w in words)
    ids = session.execute(text("SELECT book_id FROM books_fts WHERE books_fts MATCH :m ORDER BY bm25(books_fts) LIMIT :l"),
                          {"m": match, "l": limit}).scalars().all()
    return [session.get(Book, int(i)) for i in ids]
