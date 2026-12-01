"""מודול importers.entities_file – ייבוא כללי של ישויות מקובץ CSV, Excel או TXT.

תפקיד המודול (סעיף 4.5, "ניהול ישיר")
--------------------------------------
אפשר להוסיף סופרים, מתרגמים, עורכים והוצאות בלי ספר – גם מקובץ. כל שורה
היא ישות חדשה, או שם נוסף לישות קיימת.

פורמטים
-------
- TXT: שם אחד בכל שורה. כל שם = ישות חדשה, אלא אם כבר קיים שם זהה.
- CSV (UTF-8, עם או בלי BOM) או Excel (.xlsx, הגיליון הראשון): שורת כותרות
  ואז שורה לכל שם. עמודות מוכרות (בעברית או באנגלית):
      name / שם                 – חובה.
      language / שפה           – קוד (he, en) או שם בעברית ("אנגלית").
                                 ריק = ניחוש לפי הכתב.
      alias_of / שם נוסף של    – מזהה ישות (A-0012) או שם קיים. אם ניתן,
                                 השם נוסף לישות הזאת במקום ליצור חדשה.

כללים
-----
- שם שכבר קיים (בדיוק, אחרי נרמול) בישות אחת → מדולג ("כבר קיים").
- שם שקיים בכמה ישויות → מדולג ("שם עמום") – כדי לא לנחש.
- alias_of שלא נמצא → השורה מדולגת עם הסיבה.
- הרשאות: entity.add לישות חדשה, entity.edit לשם נוסף (כל בני הבית).
"""

from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core import entities as ent
from homelib.core.users import require
from homelib.importers.report import ImportReport
from homelib.storage.models import Language, User

_COLS = {"name": ("name", "שם"), "language": ("language", "שפה"), "alias_of": ("alias_of", "שם נוסף של")}


def _read_rows(path: Path) -> list[dict[str, str]]:
    """קוראת את הקובץ לרשימת שורות {name, language, alias_of} לפי הסיומת."""
    suffix = path.suffix.lower()
    if suffix == ".txt":
        with open(path, encoding="utf-8-sig") as f:
            return [{"name": line.strip()} for line in f if line.strip()]
    if suffix in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        ws = load_workbook(path, read_only=True, data_only=True).worksheets[0]
        rows = [[("" if c is None else str(c)).strip() for c in r] for r in ws.iter_rows(values_only=True)]
        header, body = rows[0], rows[1:]
    elif suffix == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        header, body = [h.strip() for h in rows[0]], rows[1:]
    else:
        raise ValueError(f"פורמט לא נתמך: {suffix} (CSV, XLSX או TXT)")
    idx = {}
    for key, aliases in _COLS.items():
        for a in aliases:
            if a in header:
                idx[key] = header.index(a)
    if "name" not in idx:
        raise ValueError("חסרה עמודת name / שם")
    return [{k: (r[i].strip() if i < len(r) and r[i] else "") for k, i in idx.items()} for r in body]


def _language_code(session: Session, value: str) -> str | None:
    """ממירה "en" / "אנגלית" / "English" לקוד שפה; ריק או לא מוכר → None."""
    if not value:
        return None
    v = value.strip()
    if session.get(Language, v.lower()):
        return v.lower()
    lang = session.scalars(select(Language).where((Language.name_he == v) | (Language.name_native == v))).first()
    return lang.code if lang else None


def _find_target(session: Session, kind: str, ref: str):
    """מוצאת ישות לפי מזהה (A-0012) או לפי שם שתואם לישות אחת בדיוק."""
    k = ent.kind_of(kind)
    by_code = session.scalars(select(k.model).where(k.model.code == ref.strip())).first()
    if by_code:
        return by_code
    matches = ent.exact_matches(session, k, ref)
    return matches[0] if len(matches) == 1 else None


def import_entities_file(session: Session, actor: User, kind: str, path: Path) -> ImportReport:
    """מייבאת ישויות מסוג kind מקובץ.

    Args:
        actor: מי שמייבא (צריך הרשאת entity.add).
        kind: "author", "translator", "editor" או "publisher".
        path: קובץ CSV / XLSX / TXT.

    Returns:
        ImportReport עם created["entities"], created["names"] ו-skipped.
    """
    require(actor, "entity.add")
    path = Path(path)
    report = ImportReport(source=path.name)
    for i, row in enumerate(_read_rows(path), start=2):
        name = row.get("name", "")
        if not name:
            report.skip(f"שורה {i}", "אין שם")
            continue
        lang = _language_code(session, row.get("language", ""))
        if row.get("alias_of"):
            target = _find_target(session, kind, row["alias_of"])
            if target is None:
                report.skip(name, "הישות שב-alias_of לא נמצאה")
                continue
            before = len(target.names)
            ent.add_name(session, actor, kind, target, name, language=lang)
            if len(target.names) > before:
                report.created["names"] += 1
            else:
                report.skip(name, "כבר קיים")
            continue
        matches = ent.exact_matches(session, kind, name)
        if len(matches) == 1:
            report.skip(name, "כבר קיים")
        elif len(matches) > 1:
            report.skip(name, "שם עמום")
        else:
            ent.create_entity(session, actor, kind, name, language=lang)
            report.created["entities"] += 1
    session.flush()
    return report
