"""מודול importers.publishers – טעינת קובץ ההוצאות ואייקוני ההוצאות.

קובץ המקור (אושר ב-01/12/2026): israeli_publishers_hewiki.csv בתיקיית הפרויקט
(~/Dropbox/HomeLibraryCatalog; במהדורת Windows – ארוז באפליקציה, homelib/seed/) –
313 הוצאות ספרים ישראליות שיש להן ערך בוויקיפדיה העברית. העמודות:

    QID, שם בעברית, שם באנגלית, אייקון, ערך בוויקיפדיה העברית, סוג,
    שנת ייסוד, מיקום מטה, קישור ויקינתונים, מקור האייקון, רישיון האייקון

לכל שורה נוצרת הוצאה (P-xxxx) עם:
- שם ראשי מ"שם בעברית" (השפה לפי הכתב – יש הוצאות ששמן בעברית כתוב
  באותיות לטיניות, כמו "Ibis Editions");
- שם באנגלית כשם נוסף, אם הוא שונה;
- QID כמזהה חיצוני (wikidata_id), שמשמש לזיהוי בהרצה חוזרת;
- האייקון, אם יש: הקובץ מועתק מ-publisher_icons/ שליד ה-CSV לתיקיית
  publisher_icons/ שבתיקיית הנתונים, ונשמרים מקור האייקון והרישיון שלו.
"""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.config import Paths
from homelib.core import entities as ent
from homelib.core.normalize import guess_language, normalize_name
from homelib.importers.report import ImportReport
from homelib.storage.models import Publisher


def import_publishers(session: Session, csv_path: Path, paths: Paths,
                      icons_dir: Path | None = None) -> ImportReport:
    """מייבאת את קובץ ההוצאות למסד.

    Args:
        session: ה-Session הפעיל (מי שקורא מבצע commit).
        csv_path: הנתיב ל-israeli_publishers_hewiki.csv.
        paths: נתיבי תיקיית הנתונים (לשם מועתקים האייקונים).
        icons_dir: תיקיית האייקונים המקורית; ברירת מחדל – publisher_icons/
            שליד קובץ ה-CSV. עמודת "אייקון" בקובץ היא נתיב יחסי אליה.

    Returns:
        ImportReport: created["publishers"], created["names"], created["icons"],
        updated["publishers"] (הוצאה שכבר הייתה – לפי QID – ורק הושלמו לה
        פרטים חסרים), skipped לשורות בלי שם.
    """
    csv_path = Path(csv_path)
    icons_dir = Path(icons_dir) if icons_dir else csv_path.parent
    report = ImportReport(source=csv_path.name)
    existing = {p.wikidata_id: p for p in session.scalars(select(Publisher).where(Publisher.wikidata_id.is_not(None)))}

    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            qid = (row.get("QID") or "").strip() or None
            name_he = (row.get("שם בעברית") or "").strip()
            name_en = (row.get("שם באנגלית") or "").strip()
            if not name_he and not name_en:
                report.skip(qid or "?", "אין שם")
                continue
            attrs = {
                "wikidata_id": qid,
                "hewiki_title": (row.get("ערך בוויקיפדיה העברית") or "").strip() or None,
                "founded": (row.get("שנת ייסוד") or "").strip() or None,
                "headquarters": (row.get("מיקום מטה") or "").strip() or None,
                "extra": {"type": row.get("סוג") or None, "wikidata_url": row.get("קישור ויקינתונים") or None},
            }
            icon_rel = (row.get("אייקון") or "").strip()
            if icon_rel:
                src = icons_dir / icon_rel
                if src.exists():
                    dst = paths.publisher_icons / src.name
                    if not dst.exists():
                        shutil.copy2(src, dst)
                        report.created["icons"] += 1
                    attrs["icon_path"] = f"publisher_icons/{src.name}"
                    attrs["icon_source"] = (row.get("מקור האייקון") or "").strip() or None
                    attrs["icon_license"] = (row.get("רישיון האייקון") or "").strip() or None
                else:
                    report.skip(qid or name_he, "קובץ אייקון חסר")

            primary = name_he or name_en
            pub = existing.get(qid) if qid else None
            if pub is None:
                pub = ent.create_entity(session, None, "publisher", primary,
                                        language=guess_language(primary) or "he", source="hewiki", **attrs)
                if qid:
                    existing[qid] = pub
                report.created["publishers"] += 1
                report.created["names"] += 1
            else:
                changed = False
                for k, v in attrs.items():
                    if v is not None and getattr(pub, k) in (None, ""):
                        setattr(pub, k, v)
                        changed = True
                report.updated["publishers"] += int(changed)
            if name_en and normalize_name(name_en) != normalize_name(primary):
                before = len(pub.names)
                ent.add_name(session, None, "publisher", pub, name_en, language="en", source="wikidata")
                report.created["names"] += len(pub.names) - before
    session.flush()
    return report
