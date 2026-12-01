"""מודול importers.authors – טעינת טבלת הסופרים authors_master למסד.

קובץ המקור: authors_master_2026-12-01.csv בתיקיית הפרויקט (~/Dropbox/HomeLibraryCatalog; במהדורת Windows – ארוז באפליקציה כ-homelib/seed/authors_master.csv) – 8,316 שורות: סופרים
ישראלים מוויקינתונים ועוד כל יוצרי פרויקט בן־יהודה (פירוט העמודות במסמך
ההחלטות של הפרויקט, "נתוני מקור").

כללי הטעינה (שאושרו בתוכנית האב)
---------------------------------
- name_he → שם ראשי בעברית; name_en → שם ראשי באנגלית.
- aliases_he / aliases_en (מופרדים ב-" | ") → שמות נוספים.
- benyehuda_name ("משפחה, פרטי") → שם נוסף בעברית.
- מי שבעיסוקים שלו (occupations) מופיע "מתרגם" או "מתרגמת" → נוצר גם
  כמתרגם (T-xxxx) עם אותם שמות ומזהים, כי המתרגמים בטבלה נפרדת.
- wikidata_id, nli_id, viaf_id, benyehuda_id, hewiki_url נשמרים כמזהים
  חיצוניים; birthplace, occupations ושדות בן־יהודה נשמרים ב-extra.
- מגדר: מוויקינתונים, ואם אין – מבן־יהודה (חוץ מ"לא ידוע").
- שורה בלי שום שם (31 שורות בקובץ הנוכחי, רק QID) מדולגת ונרשמת בסיכום.
- זיהוי בהרצה חוזרת: לפי wikidata_id, ואם אין – לפי benyehuda_id. שורה
  שכבר נטענה לא נוצרת שוב; שמות חדשים שלה מתווספים.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core import entities as ent
from homelib.core.normalize import guess_language, normalize_name
from homelib.importers.report import ImportReport
from homelib.storage.models import Author, Translator

_EXTRA_FIELDS = ("birthplace", "occupations", "source", "benyehuda_url", "benyehuda_works",
                 "benyehuda_gender", "benyehuda_periods", "benyehuda_genres", "benyehuda_languages",
                 "benyehuda_copyright")


def _split(value: str | None) -> list[str]:
    """מפצלת עמודת שמות נוספים לפי " | " ומסירה ריקים."""
    return [v.strip() for v in (value or "").split("|") if v.strip()]


def row_names(row: dict[str, str]) -> list[tuple[str, str, bool, str]]:
    """מחזירה את כל השמות של שורה, לפי הכללים.

    Returns:
        list of (name, language, primary, source). השם הראשון הוא הראשי של
        הישות. כשאין name_he ו-name_en, השם הנוסף הראשון הופך לראשי.
    """
    names: list[tuple[str, str, bool, str]] = []
    if row.get("name_he", "").strip():
        n = row["name_he"].strip()
        names.append((n, guess_language(n) or "he", True, "wikidata" if row.get("wikidata_id") else "benyehuda"))
    if row.get("name_en", "").strip():
        names.append((row["name_en"].strip(), "en", True, "wikidata"))
    for a in _split(row.get("aliases_he")):
        names.append((a, guess_language(a) or "he", False, "wikidata"))
    for a in _split(row.get("aliases_en")):
        names.append((a, guess_language(a) or "en", False, "wikidata"))
    if row.get("benyehuda_name", "").strip() and row["benyehuda_name"].strip() != "_":
        names.append((row["benyehuda_name"].strip(), "he", False, "benyehuda"))
    # שם שאחרי נרמול לא נשאר בו כלום (רק פיסוק, למשל "?") – לא שם
    names = [n for n in names if normalize_name(n[0])]
    if names and not any(p for _, _, p, _ in names):
        first = names[0]
        names[0] = (first[0], first[1], True, first[3])
    return names


def is_translator(row: dict[str, str]) -> bool:
    """True אם בעיסוקים מופיע "מתרגם" או "מתרגמת" (בדיקה אחרי נרמול)."""
    return "מתרגמ" in normalize_name(row.get("occupations"))


def _attrs(row: dict[str, str]) -> dict[str, Any]:
    """העמודות של הישות (תאריכים, מגדר, מזהים חיצוניים, extra) מתוך שורה."""
    gender = (row.get("gender") or "").strip()
    if not gender:
        by = (row.get("benyehuda_gender") or "").strip()
        gender = by if by and by != "לא ידוע" else ""
    clean = lambda k: (row.get(k) or "").strip() or None  # noqa: E731
    return {
        "birth_date": clean("birth_date"), "death_date": clean("death_date"), "gender": gender or None,
        "wikidata_id": clean("wikidata_id"), "nli_id": clean("nli_id"), "viaf_id": clean("viaf_id"),
        "benyehuda_id": clean("benyehuda_id"), "hewiki_url": clean("hewiki_url"),
        "extra": {k: row[k] for k in _EXTRA_FIELDS if row.get(k)} or None,
    }


def _index(session: Session, model: type) -> tuple[dict[str, Any], dict[str, Any]]:
    """אינדקס הישויות הקיימות לפי wikidata_id ולפי benyehuda_id."""
    by_wd, by_by = {}, {}
    for e in session.scalars(select(model)):
        if e.wikidata_id:
            by_wd[e.wikidata_id] = e
        if e.benyehuda_id:
            by_by[e.benyehuda_id] = e
    return by_wd, by_by


def _upsert(session: Session, kind: str, model: type, index: tuple[dict, dict], row: dict[str, str],
            names: list[tuple[str, str, bool, str]], report: ImportReport, label: str) -> None:
    """יוצרת ישות לשורה, או משלימה ישות קיימת (שמות ופרטים חסרים)."""
    by_wd, by_by = index
    attrs = _attrs(row)
    entity = (attrs["wikidata_id"] and by_wd.get(attrs["wikidata_id"])) or \
             (attrs["benyehuda_id"] and by_by.get(attrs["benyehuda_id"])) or None
    first, lang, _, source = names[0]
    if entity is None:
        entity = ent.create_entity(session, None, kind, first, language=lang, source=source, **attrs)
        report.created[label] += 1
        report.created[f"{label}_names"] += 1
        if attrs["wikidata_id"]:
            by_wd[attrs["wikidata_id"]] = entity
        if attrs["benyehuda_id"]:
            by_by[attrs["benyehuda_id"]] = entity
    else:
        changed = False
        for k, v in attrs.items():
            if v is not None and getattr(entity, k) in (None, ""):
                setattr(entity, k, v)
                changed = True
        report.updated[label] += int(changed)
    for name, lang, primary, source in names:
        before = len(entity.names)
        ent.add_name(session, None, kind, entity, name, language=lang, primary=False, source=source)
        report.created[f"{label}_names"] += len(entity.names) - before


def import_authors_master(session: Session, csv_path: Path, batch: int = 500) -> ImportReport:
    """מייבאת את authors_master למסד – סופרים, ומתוכם גם מתרגמים.

    Args:
        session: ה-Session הפעיל (מי שקורא מבצע commit).
        csv_path: הנתיב לקובץ ה-CSV (UTF-8 עם BOM).
        batch: כל כמה שורות לבצע flush (חוסך זיכרון בייבוא גדול).

    Returns:
        ImportReport: created["authors"], created["authors_names"],
        created["translators"], created["translators_names"], updated[...]
        לישויות קיימות שהושלמו, ו-skipped לשורות בלי שם.
    """
    csv_path = Path(csv_path)
    report = ImportReport(source=csv_path.name)
    authors_idx = _index(session, Author)
    translators_idx = _index(session, Translator)
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), start=1):
            names = row_names(row)
            if not names:
                report.skip(row.get("wikidata_id") or row.get("benyehuda_id") or f"שורה {i}", "אין שם")
                continue
            _upsert(session, "author", Author, authors_idx, row, names, report, "authors")
            if is_translator(row):
                _upsert(session, "translator", Translator, translators_idx, row, names, report, "translators")
            if i % batch == 0:
                session.flush()
    session.flush()
    return report
