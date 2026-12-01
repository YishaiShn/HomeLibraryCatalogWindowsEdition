"""מודול core.entities – סופרים, מתרגמים, עורכים והוצאות: מודל "ישות + שמות".

תפקיד המודול (תוכנית האב, סעיפים 4.5 ו-4.6)
---------------------------------------------
לכל סופר, מתרגם, עורך והוצאה יש מזהה קבוע אחד (A-/T-/E-/P-xxxx) ורשימת
שמות: כתיב בעברית, באנגלית, שם עט, צורת "משפחה, פרטי". ג'ון גרישם ו-John
Grisham הם אותה ישות; ספר מקושר לישות *וגם* לשם הספציפי שהופיע בו, כך
ש"תיק שקנאי" מציג "ג'ון גרישם" ו-The Pelican Brief מציג "John Grisham".

ארבעת הסוגים עובדים באותו קוד; ההבדלים מוגדרים ב-KINDS:

    "author"     → Author / AuthorName / BookAuthor        (A-)
    "translator" → Translator / TranslatorName / BookTranslator (T-)
    "editor"     → Editor / EditorName / BookEditor        (E-)
    "publisher"  → Publisher / PublisherName / books.publisher_id (P-)

הרשאות
------
הוספה של ישות או שם, ועריכה – כל בני הבית (entity.add / entity.edit).
מיזוג, פיצול ומחיקה – מנהל בלבד (entity.merge / entity.split / entity.delete).
ישות שאין לה ספרים לא נמחקת אוטומטית.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from homelib.core.ids import next_code
from homelib.core.normalize import guess_language, normalize_name
from homelib.core.users import require
from homelib.storage.models import (
    Author, AuthorName, Book, BookAuthor, BookEditor, BookTranslator, Editor, EditorName,
    Publisher, PublisherName, Translator, TranslatorName, User,
)


@dataclass(frozen=True)
class Kind:
    """תיאור של סוג ישות אחד.

    Attributes:
        key: "author" / "translator" / "editor" / "publisher".
        model: מחלקת הישות.
        name_model: מחלקת השמות שלה.
        link_model: טבלת הקישור לספרים, או None להוצאה (שנשמרת ישירות
            בעמודות books.publisher_id / books.publisher_name_id).
        prefix: קידומת המזהה.
        label_he: השם בעברית להודעות ("סופר").
        external_fields: עמודות המזהים החיצוניים, שממוזגות במיזוג ישויות.
    """

    key: str
    model: type
    name_model: type
    link_model: type | None
    prefix: str
    label_he: str
    external_fields: tuple[str, ...]


_PERSON_EXT = ("wikidata_id", "nli_id", "viaf_id", "benyehuda_id", "hewiki_url",
               "birth_date", "death_date", "gender")
KINDS: dict[str, Kind] = {
    "author": Kind("author", Author, AuthorName, BookAuthor, "A", "סופר", _PERSON_EXT),
    "translator": Kind("translator", Translator, TranslatorName, BookTranslator, "T", "מתרגם", _PERSON_EXT),
    "editor": Kind("editor", Editor, EditorName, BookEditor, "E", "עורך", _PERSON_EXT),
    "publisher": Kind("publisher", Publisher, PublisherName, None, "P", "הוצאה",
                      ("wikidata_id", "hewiki_title", "website", "founded", "headquarters",
                       "icon_path", "icon_source", "icon_license")),
}


class AmbiguousName(Exception):
    """השם תואם ליותר מישות אחת; צריך לבחור (candidates) או ליצור חדשה."""

    def __init__(self, kind: str, name: str, candidates: list[Any]):
        """kind – סוג הישות; name – השם שהוקלד; candidates – הישויות התואמות."""
        super().__init__(f"{kind}: '{name}' matches {len(candidates)} entities")
        self.kind, self.name, self.candidates = kind, name, candidates


class EntityInUse(Exception):
    """ניסיון למחוק ישות שיש לה ספרים; קודם צריך למזג אותה או לנתק את הספרים."""


@dataclass
class NameMatch:
    """תוצאת השלמה אוטומטית אחת.

    Attributes:
        entity: הישות.
        matched: השם שתאם להקלדה – מוצג בכתב שהוקלד.
        others: שאר השמות של אותה ישות – מוצגים באפור לידו.
        exact: True אם ההתאמה מלאה (ולא רק תחילת מילה).
    """

    entity: Any
    matched: Any
    others: list[Any]
    exact: bool


def kind_of(kind: str | Kind) -> Kind:
    """מקבלת שם סוג ("author") או Kind ומחזירה Kind."""
    return kind if isinstance(kind, Kind) else KINDS[kind]


# ---------------------------------------------------------------- יצירה ושמות

def create_entity(session: Session, actor: User | None, kind: str | Kind, name: str,
                  language: str | None = None, source: str = "manual", **attrs: Any) -> Any:
    """יוצרת ישות חדשה עם מזהה חדש ושם ראשי אחד.

    Args:
        session: ה-Session הפעיל.
        actor: מי שמוסיף; צריך הרשאת entity.add. None = פעולת מערכת (ייבוא
            ראשוני), בלי בדיקת הרשאה.
        kind: סוג הישות.
        name: השם הראשי.
        language: שפת השם; None → ניחוש לפי הכתב (guess_language).
        source: מקור השם (manual / wikidata / benyehuda / notion...).
        **attrs: עמודות נוספות לישות (birth_date, wikidata_id, icon_path...).

    Returns:
        הישות החדשה (Author / Translator / Editor / Publisher), אחרי flush.
    """
    k = kind_of(kind)
    if actor is not None:
        require(actor, "entity.add")
    entity = k.model(code=next_code(session, k.prefix), **attrs)
    session.add(entity)
    add_name(session, None, k, entity, name, language=language, primary=True, source=source)
    session.flush()
    return entity


def add_name(session: Session, actor: User | None, kind: str | Kind, entity: Any, name: str,
             language: str | None = None, primary: bool = False, source: str = "manual") -> Any:
    """מוסיפה שם לישות קיימת ("שם נוסף של...").

    כללים:
    - שם שכבר קיים אצל הישות (אותה צורה מנורמלת ואותה שפה) לא מתווסף שוב;
      מוחזר השם הקיים.
    - primary=True → השם הופך לראשי בשפה שלו, ושם ראשי קודם באותה שפה
      מפסיק להיות ראשי.
    - אם לישות אין עדיין שם ראשי בשפה הזאת, השם החדש הופך לראשי אוטומטית.

    Args:
        actor: צריך הרשאת entity.edit; None = פעולת מערכת.
        language: שפת השם; None → ניחוש לפי הכתב.

    Returns:
        אובייקט השם (AuthorName וכו').
    """
    k = kind_of(kind)
    if actor is not None:
        require(actor, "entity.edit")
    name = " ".join(name.split())
    norm = normalize_name(name)
    if not norm:
        raise ValueError("שם ריק")
    language = language or guess_language(name)
    for existing in entity.names:
        if existing.name_norm == norm and existing.language_code == language:
            if primary and not existing.is_primary:
                _make_primary(entity, existing)
            return existing
    has_primary = any(n.is_primary and n.language_code == language for n in entity.names)
    obj = k.name_model(name=name, name_norm=norm, language_code=language,
                       is_primary=primary or not has_primary, source=source)
    if obj.is_primary:
        for n in entity.names:
            if n.language_code == language:
                n.is_primary = False
    entity.names.append(obj)
    return obj


def _make_primary(entity: Any, name_obj: Any) -> None:
    """הופכת שם לראשי בשפה שלו ומבטלת את הראשי הקודם באותה שפה."""
    for n in entity.names:
        if n.language_code == name_obj.language_code:
            n.is_primary = n is name_obj


def display_name(entity: Any, language: str = "he") -> str:
    """השם הראשי של הישות בשפה המבוקשת; אם אין – השם הראשי הראשון שקיים."""
    for n in entity.names:
        if n.is_primary and n.language_code == language:
            return n.name
    primaries = [n for n in entity.names if n.is_primary] or list(entity.names)
    return primaries[0].name if primaries else entity.code


# ---------------------------------------------------------------- חיפוש והשלמה

def exact_matches(session: Session, kind: str | Kind, name: str) -> list[Any]:
    """כל הישויות שאחד משמותיהן זהה לשם אחרי נרמול (בלי תלות בשפה)."""
    k = kind_of(kind)
    norm = normalize_name(name)
    ids = session.scalars(select(k.name_model.entity_id).where(k.name_model.name_norm == norm).distinct()).all()
    return [session.get(k.model, i) for i in ids]


def autocomplete(session: Session, kind: str | Kind, text: str, limit: int = 10) -> list[NameMatch]:
    """השלמה אוטומטית בזמן הקלדה: מחפשת בכל השמות של כל הישויות מהסוג.

    תואם שם שמתחיל במה שהוקלד, או שאחת המילים בו מתחילה בזה ("גריש" מוצא
    "ג'ון גרישם"). התאמה מלאה מופיעה ראשונה, ואחריה לפי אורך השם. כל ישות
    מופיעה פעם אחת, עם השם שתאם ועם שאר שמותיה.

    Args:
        text: מה שהוקלד עד עכשיו.
        limit: מספר מקסימלי של ישויות בתוצאה.

    Returns:
        list[NameMatch]
    """
    k = kind_of(kind)
    q = normalize_name(text)
    if not q:
        return []
    nm = k.name_model
    rows = session.scalars(
        select(nm).where(or_(nm.name_norm.like(f"{q}%"), nm.name_norm.like(f"% {q}%")))
        .order_by((nm.name_norm == q).desc(), func.length(nm.name_norm), nm.id)
        .limit(limit * 5)
    ).all()
    seen: dict[int, NameMatch] = {}
    for row in rows:
        if row.entity_id in seen:
            continue
        entity = session.get(k.model, row.entity_id)
        others = [n for n in entity.names if n.id != row.id]
        seen[row.entity_id] = NameMatch(entity, row, others, row.name_norm == q)
        if len(seen) >= limit:
            break
    return list(seen.values())


def resolve_for_book(session: Session, actor: User, kind: str | Kind, name: str,
                     language: str | None = None, alias_of: Any | None = None) -> tuple[Any, Any, bool]:
    """מוצאת או יוצרת את הישות והשם עבור שם שהוקלד בספר.

    זה מה שקורה בשמירת ספר (סעיף 4.5):
    - alias_of ניתן → השם נוסף כ"שם נוסף של..." לישות הזאת.
    - יש בדיוק ישות אחת עם השם הזה → משתמשים בה ובשם הקיים.
    - יש יותר מאחת → AmbiguousName; הממשק מציג את המועמדים לבחירה.
    - אין אף אחת → נוצרת ישות חדשה ("סופר חדש").

    Returns:
        (entity, name_obj, created): created=True אם נוצרה ישות חדשה.

    Raises:
        AmbiguousName: כשהשם תואם ליותר מישות אחת ולא ניתן alias_of.
    """
    k = kind_of(kind)
    if alias_of is not None:
        return alias_of, add_name(session, actor, k, alias_of, name, language), False
    matches = exact_matches(session, k, name)
    if len(matches) > 1:
        raise AmbiguousName(k.key, name, matches)
    if len(matches) == 1:
        entity = matches[0]
        norm = normalize_name(name)
        same = [n for n in entity.names if n.name_norm == norm]
        exact = [n for n in same if n.name == " ".join(name.split())]
        return entity, (exact or same)[0], False
    entity = create_entity(session, actor, k, name, language)
    return entity, entity.names[0], True


# ---------------------------------------------------------------- קישורים לספרים

def book_count(session: Session, kind: str | Kind, entity: Any) -> int:
    """כמה ספרים מקושרים לישות (לתצוגה במסך הניהול ולבדיקה לפני מחיקה)."""
    k = kind_of(kind)
    if k.link_model is None:
        return session.scalar(select(func.count()).select_from(Book).where(Book.publisher_id == entity.id))
    return session.scalar(select(func.count()).select_from(k.link_model).where(k.link_model.entity_id == entity.id))


def books_of(session: Session, kind: str | Kind, entity: Any) -> list[Book]:
    """כל הספרים של הישות (לדף סופר/הוצאה ולדפדוף "אותו סופר")."""
    k = kind_of(kind)
    if k.link_model is None:
        return list(session.scalars(select(Book).where(Book.publisher_id == entity.id).order_by(Book.title_norm)))
    return list(session.scalars(
        select(Book).join(k.link_model, k.link_model.book_id == Book.id)
        .where(k.link_model.entity_id == entity.id).order_by(Book.year, Book.title_norm)))


# ---------------------------------------------------------------- מיזוג, פיצול, מחיקה

def merge_entities(session: Session, actor: User, kind: str | Kind, source: Any, target: Any) -> Any:
    """ממזגת ישות source לתוך target (מנהל בלבד). source נמחקת; המזהה שלה לא ממוחזר.

    מה עובר ל-target:
    1. כל השמות של source. שם שכבר קיים ב-target (אותה צורה ואותה שפה)
       לא משוכפל – הקישורים שהשתמשו בו מופנים לשם הקיים. השם הראשי של
       target נשאר ראשי.
    2. כל הקישורים לספרים. ספר שכבר מקושר גם ל-target לא מקבל קישור כפול.
    3. מזהים חיצוניים ופרטים (wikidata_id, תאריכים, אייקון...) שחסרים
       ב-target נלקחים מ-source.

    Returns:
        target.
    """
    k = kind_of(kind)
    require(actor, "entity.merge")
    if source.id == target.id:
        raise ValueError("אי אפשר למזג ישות לעצמה")
    name_map: dict[int, int] = {}
    for n in list(source.names):
        twin = next((t for t in target.names if t.name_norm == n.name_norm and t.language_code == n.language_code), None)
        if twin is not None:
            name_map[n.id] = twin.id
            continue
        source.names.remove(n)
        n.is_primary = n.is_primary and not any(
            t.is_primary and t.language_code == n.language_code for t in target.names)
        target.names.append(n)
    session.flush()
    if k.link_model is None:
        for old, new in name_map.items():
            session.execute(update(Book).where(Book.publisher_name_id == old).values(publisher_name_id=new))
        session.execute(update(Book).where(Book.publisher_id == source.id).values(publisher_id=target.id))
    else:
        lm = k.link_model
        for link in session.scalars(select(lm).where(lm.entity_id == source.id)).all():
            new_name = name_map.get(link.name_id, link.name_id)
            book_id = link.book_id
            if session.get(lm, (book_id, target.id)) is None:
                values = {c: getattr(link, c) for c in ("position", "role") if hasattr(link, c)}
                session.delete(link)
                session.flush()
                session.add(lm(book_id=book_id, entity_id=target.id, name_id=new_name, **values))
            else:
                session.delete(link)
    for field in k.external_fields:
        if getattr(target, field, None) in (None, "") and getattr(source, field, None) not in (None, ""):
            setattr(target, field, getattr(source, field))
    session.flush()
    session.delete(source)
    session.flush()
    return target


def split_entity(session: Session, actor: User, kind: str | Kind, entity: Any, name_ids: list[int]) -> Any:
    """מפצלת ישות (מנהל בלבד): השמות שנבחרו עוברים לישות חדשה עם מזהה חדש.

    שימוש: שני אנשים שונים ששמם זהה נרשמו בטעות כאותה ישות. ספרים שקושרו
    דרך אחד מהשמות שעברו – עוברים יחד איתם לישות החדשה.

    Args:
        name_ids: מזהי השמות שיעברו. חייב להישאר לפחות שם אחד בישות המקורית.

    Returns:
        הישות החדשה.
    """
    k = kind_of(kind)
    require(actor, "entity.split")
    moving = [n for n in entity.names if n.id in set(name_ids)]
    if not moving or len(moving) == len(entity.names):
        raise ValueError("צריך להעביר לפחות שם אחד ולהשאיר לפחות שם אחד")
    new = k.model(code=next_code(session, k.prefix))
    session.add(new)
    for n in moving:
        entity.names.remove(n)
        new.names.append(n)
    for lang in {n.language_code for n in new.names}:
        group = [n for n in new.names if n.language_code == lang]
        if not any(n.is_primary for n in group):
            group[0].is_primary = True
    for lang in {n.language_code for n in entity.names}:
        group = [n for n in entity.names if n.language_code == lang]
        if not any(n.is_primary for n in group):
            group[0].is_primary = True
    session.flush()
    moved = [n.id for n in moving]
    if k.link_model is None:
        session.execute(update(Book).where(Book.publisher_name_id.in_(moved)).values(publisher_id=new.id))
    else:
        lm = k.link_model
        for link in session.scalars(select(lm).where(lm.entity_id == entity.id, lm.name_id.in_(moved))).all():
            values = {c: getattr(link, c) for c in ("position", "role") if hasattr(link, c)}
            book_id, name_id = link.book_id, link.name_id
            session.delete(link)
            session.flush()
            session.add(lm(book_id=book_id, entity_id=new.id, name_id=name_id, **values))
    session.flush()
    return new


def delete_entity(session: Session, actor: User, kind: str | Kind, entity: Any) -> None:
    """מוחקת ישות (מנהל בלבד), רק אם אין לה ספרים.

    Raises:
        EntityInUse: לישות יש ספרים – צריך למזג אותה לישות אחרת או לנתק אותם.
    """
    k = kind_of(kind)
    require(actor, "entity.delete")
    if book_count(session, k, entity):
        raise EntityInUse(f"{k.label_he} {entity.code} מקושר לספרים")
    session.delete(entity)
    session.flush()


# ---------------------------------------------------------------- מסך ניהול

def list_entities(session: Session, kind: str | Kind, text: str = "", limit: int = 200,
                  offset: int = 0) -> tuple[int, list[dict]]:
    """רשימת ישויות למסך הניהול: מזהה, שם ראשי (עברית, אחרת הראשון), שאר השמות
    ומספר הספרים. text מסנן לפי כל השמות (מכיל, אחרי נרמול).

    Returns:
        (total, items): סך הישויות שמתאימות לסינון, והעמוד המבוקש לפי השם הראשי.
    """
    k = kind_of(kind)
    nm = k.name_model
    q = normalize_name(text)
    ids_q = select(nm.entity_id).distinct()
    if q:
        ids_q = ids_q.where(nm.name_norm.like(f"%{q}%"))
    ids = list(session.scalars(ids_q))
    if k.link_model is None:
        counts = dict(session.execute(select(Book.publisher_id, func.count()).group_by(Book.publisher_id)).all())
    else:
        counts = dict(session.execute(select(k.link_model.entity_id, func.count())
                                      .group_by(k.link_model.entity_id)).all())
    entities = [session.get(k.model, i) for i in ids]
    entities.sort(key=lambda e: normalize_name(display_name(e)))
    items = [{"code": e.code, "name": display_name(e), "others": [n.name for n in e.names if n.name != display_name(e)],
              "books": counts.get(e.id, 0)} for e in entities[offset:offset + limit]]
    return len(entities), items


def set_primary_name(session: Session, actor: User, kind: str | Kind, entity: Any, name_id: int) -> None:
    """הופכת שם קיים של הישות לשם הראשי בשפה שלו (כל בני הבית)."""
    require(actor, "entity.edit")
    name = next((n for n in entity.names if n.id == name_id), None)
    if name is None:
        raise ValueError("השם לא שייך לישות")
    _make_primary(entity, name)
    session.flush()


def rename_name(session: Session, actor: User, kind: str | Kind, entity: Any, name_id: int, new_text: str) -> None:
    """מתקנת כתיב של שם קיים (למשל "יכאל אורן" → "מיכאל אורן"). ספרים שהשתמשו
    בשם הזה יציגו מעכשיו את הכתיב המתוקן."""
    require(actor, "entity.edit")
    name = next((n for n in entity.names if n.id == name_id), None)
    if name is None:
        raise ValueError("השם לא שייך לישות")
    text = " ".join(new_text.split())
    if not normalize_name(text):
        raise ValueError("שם ריק")
    name.name, name.name_norm = text, normalize_name(text)
    session.flush()


def remove_name(session: Session, actor: User, kind: str | Kind, entity: Any, name_id: int) -> None:
    """מוחקת שם נוסף של ישות. אסור: השם האחרון, או שם שספר משתמש בו כרגע.

    Raises:
        ValueError: עם הסבר בעברית למה אי אפשר.
    """
    k = kind_of(kind)
    require(actor, "entity.edit")
    name = next((n for n in entity.names if n.id == name_id), None)
    if name is None:
        raise ValueError("השם לא שייך לישות")
    if len(entity.names) == 1:
        raise ValueError("אי אפשר למחוק את השם האחרון")
    if k.link_model is None:
        used = session.scalar(select(func.count()).select_from(Book).where(Book.publisher_name_id == name_id))
    else:
        used = session.scalar(select(func.count()).select_from(k.link_model).where(k.link_model.name_id == name_id))
    if used:
        raise ValueError(f"השם משמש ב-{used} ספרים")
    was_primary, lang = name.is_primary, name.language_code
    entity.names.remove(name)
    if was_primary:
        rest = [n for n in entity.names if n.language_code == lang]
        if rest:
            rest[0].is_primary = True
    session.flush()
