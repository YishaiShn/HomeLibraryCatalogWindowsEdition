"""מודול core.languages – טבלת השפות והשפות שמוצגות לכל פרופיל (סעיף 4.10).

תפקיד המודול
------------
- seed_languages() ממלאת את 9 שפות הבסיס שהמשתמש בחר, עם השם בעברית, השם
  בשפה עצמה וכיוון הכתיבה. בטוחה להרצה חוזרת.
- visible_languages() מחזירה אילו שפות להציג ברשימה הנפתחת לפרופיל מסוים:
  ברירת המחדל של הבית (שהמנהל קובע), עם התיקונים האישיים של הפרופיל, ותמיד
  גם שפה שכבר נבחרה בספר שעורכים – כדי שלא "תיעלם" מהרשימה.
- add_language() מאפשרת למנהל להוסיף שפה מרשימת ISO.

שאר השפות (שאינן מוצגות) מופיעות בממשק תחת "שפות נוספות…".
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core.users import require
from homelib.storage.models import Language, User, UserLanguagePref

# (קוד, שם בעברית, שם בשפה עצמה, כיוון)
SEED_LANGUAGES: list[tuple[str, str, str, str]] = [
    ("he", "עברית", "עברית", "rtl"),
    ("en", "אנגלית", "English", "ltr"),
    ("ar", "ערבית", "العربية", "rtl"),
    ("yi", "יידיש", "ייִדיש", "rtl"),
    ("ru", "רוסית", "Русский", "ltr"),
    ("fr", "צרפתית", "Français", "ltr"),
    ("es", "ספרדית", "Español", "ltr"),
    ("de", "גרמנית", "Deutsch", "ltr"),
    ("la", "לטינית", "Latina", "ltr"),
]


def seed_languages(session: Session) -> int:
    """מוסיפה את 9 שפות הבסיס שעוד לא קיימות בטבלה.

    שפה שכבר קיימת לא משתנה, כדי לא לדרוס שינויים שהמנהל עשה (למשל
    הסתרה מברירת המחדל).

    Returns:
        int: כמה שפות נוספו בפועל.
    """
    added = 0
    for order, (code, name_he, native, direction) in enumerate(SEED_LANGUAGES, start=1):
        if session.get(Language, code) is None:
            session.add(Language(code=code, name_he=name_he, name_native=native,
                                 direction=direction, sort_order=order * 10, default_visible=True))
            added += 1
    session.flush()
    return added


def add_language(session: Session, actor: User, code: str, name_he: str, name_native: str,
                 direction: str = "ltr", default_visible: bool = False) -> Language:
    """מוסיפה שפה חדשה (מנהל בלבד), למשל מרשימת ISO 639.

    Args:
        code: קוד ISO 639 (נשמר באותיות קטנות).
        name_he: השם בעברית.
        name_native: השם בשפה עצמה.
        direction: rtl או ltr.
        default_visible: האם להציג אותה לכל הבית כברירת מחדל.

    Returns:
        Language: השפה החדשה, או הקיימת אם הקוד כבר בטבלה.
    """
    require(actor, "language.manage")
    code = code.strip().lower()
    lang = session.get(Language, code)
    if lang is None:
        max_order = max((l.sort_order for l in session.scalars(select(Language))), default=0)
        lang = Language(code=code, name_he=name_he, name_native=name_native, direction=direction,
                        sort_order=max_order + 10, default_visible=default_visible)
        session.add(lang)
        session.flush()
    return lang


def set_default_visibility(session: Session, actor: User, code: str, visible: bool) -> None:
    """קובעת אם שפה מוצגת כברירת מחדל לכל הבית (מנהל בלבד)."""
    require(actor, "language.manage")
    session.get(Language, code).default_visible = visible


def set_user_visibility(session: Session, user: User, code: str, visible: bool | None) -> None:
    """קובעת לפרופיל מסוים אם להציג שפה, בלי קשר לברירת המחדל של הבית.

    Args:
        visible: True / False – העדפה אישית; None – מחיקת ההעדפה וחזרה
            לברירת המחדל של הבית.
    """
    pref = session.get(UserLanguagePref, (user.id, code))
    if visible is None:
        if pref is not None:
            session.delete(pref)
        return
    if pref is None:
        session.add(UserLanguagePref(user_id=user.id, language_code=code, visible=visible))
    else:
        pref.visible = visible


def visible_languages(session: Session, user: User, always_include: list[str] | None = None) -> list[Language]:
    """מחזירה את השפות שיוצגו לפרופיל ברשימה הנפתחת, לפי sort_order.

    Args:
        user: הפרופיל הפעיל.
        always_include: קודי שפות שחייבים להופיע בכל מקרה – למשל השפה ושפת
            המקור שכבר נבחרו בספר שעורכים.

    Returns:
        list[Language]: שפות שמוצגות לפי ההעדפה האישית, ואם אין – לפי
        ברירת המחדל של הבית, ועוד השפות מ-always_include.
    """
    prefs = {p.language_code: p.visible for p in session.scalars(
        select(UserLanguagePref).where(UserLanguagePref.user_id == user.id))}
    forced = set(always_include or [])
    result = []
    for lang in session.scalars(select(Language).order_by(Language.sort_order)):
        shown = prefs.get(lang.code, lang.default_visible)
        if shown or lang.code in forced:
            result.append(lang)
    return result
