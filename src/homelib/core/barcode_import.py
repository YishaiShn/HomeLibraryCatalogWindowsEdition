"""מודול core.barcode_import – ייבוא קובץ ברקודים (תוכנית האב, סעיף 5.6).

קובץ TXT (ברקוד בכל שורה) או CSV (הברקוד בעמודה הראשונה שנראית כמו קוד;
שורת כותרת מדולגת). לכל שורה:
- ניקוי: רק ספרות ו-X; ISBN-10 → ISBN-13; בדיקת ספרת ביקורת;
- 978/979 עם ספרת ביקורת תקינה = ISBN; אחר עם 8 ספרות לפחות = ברקוד;
  השאר = לא תקין (לא נכנס, מופיע בסיכום);
- כפול בתוך הקובץ – לפי הבחירה: דילוג, או עותק נוסף;
- קיים כבר בקטלוג – לפי הבחירה: דילוג, או עותק נוסף.

analyze() מחזירה תצוגה מקדימה (ספירות + הערכת עלות AI) בלי לשנות דבר.
start_job() יוצרת ImportJob וטיוטה לכל קוד, עם "שייך ל" שנבחר מראש;
העובד ברקע (providers.worker) ממלא אותן – גם אחרי סגירה ופתיחה מחדש.
summary() / not_found_csv() – לסיכום ולייצוא הברקודים שלא נמצאו.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core import drafts as dr
from homelib.core.users import require
from homelib.storage.models import ImportJob, ReviewItem, User


def _decode(data: bytes) -> str:
    """טקסט מהקובץ: UTF-8 (עם BOM או בלי), ואם לא – Windows-1255."""
    for enc in ("utf-8-sig", "cp1255", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def read_codes(filename: str, data: bytes) -> list[tuple[int, str]]:
    """הקודים בקובץ: [(מספר שורה, הערך הגולמי)]. שורות ריקות מדולגות."""
    text = _decode(data)
    out: list[tuple[int, str]] = []
    if filename.lower().endswith(".csv"):
        sample = text[:2048]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        for n, row in enumerate(csv.reader(io.StringIO(text), dialect), start=1):
            cell = next((c for c in row if len(re.sub(r"[^0-9Xx]", "", c)) >= 8), None)
            if cell is not None:
                out.append((n, cell.strip()))
            elif any(c.strip() for c in row) and n > 1:
                out.append((n, row[0].strip()))
    else:
        for n, line in enumerate(text.splitlines(), start=1):
            if line.strip():
                out.append((n, line.strip()))
    return out


def analyze(session: Session, filename: str, data: bytes, ai_estimate_usd: float = 0.08) -> dict:
    """תצוגה מקדימה של הקובץ (בלי לשנות דבר).

    Returns:
        {"rows": [...], "counts": {lines, valid, isbn, barcode, invalid, dup_in_file, existing},
         "estimate": {"ai_max_usd": ...}}. ai_max_usd – אם כל הקודים התקינים והחדשים
        יגיעו ל-AI (המקרה הגרוע; בדרך כלל רובם נמצאים בחינם).
    """
    rows, seen = [], set()
    counts = {"lines": 0, "valid": 0, "isbn": 0, "barcode": 0, "invalid": 0, "dup_in_file": 0, "existing": 0}
    for line, raw in read_codes(filename, data):
        counts["lines"] += 1
        kind, isbn13, barcode = dr.classify(raw)
        row: dict[str, Any] = {"line": line, "raw": raw, "kind": kind, "code": isbn13 or barcode}
        if kind is None:
            row["status"] = "invalid"
            counts["invalid"] += 1
        elif row["code"] in seen:
            row["status"] = "dup_in_file"
            counts["dup_in_file"] += 1
        else:
            seen.add(row["code"])
            counts["valid"] += 1
            counts[kind] += 1
            book = dr.existing_book(session, isbn13, barcode)
            if book is not None:
                row["status"], row["book_id"], row["book_code"] = "existing", book.id, book.code
                counts["existing"] += 1
            else:
                row["status"] = "new"
        rows.append(row)
    new = counts["valid"] - counts["existing"]
    return {"rows": rows, "counts": counts, "estimate": {"ai_max_usd": round(new * ai_estimate_usd, 2), "new": new}}


def start_job(session: Session, actor: User, filename: str, data: bytes, *, owners: list[int] | None = None,
              duplicates: str = "skip", existing: str = "skip", free_only: bool = False,
              use_ai: bool = True) -> ImportJob:
    """יוצרת ייבוא וטיוטה לכל קוד תקין (ראו תיעוד המודול).

    Args:
        owners: "שייך ל" לכל העותקים (None = מי שמייבא; [] = משותף).
        duplicates: קוד שמופיע כמה פעמים בקובץ – "skip" / "copy".
        existing: קוד של ספר שכבר בקטלוג – "skip" / "copy".
        free_only: רק ספקים חינמיים (בלי AI בכלל).
        use_ai: AI לקודים שלא נמצאו בחינם (אם free_only=False).
    """
    require(actor, "book.add")
    if duplicates not in ("skip", "copy") or existing not in ("skip", "copy"):
        raise ValueError("בחירה לא חוקית לכפולים / קיימים")
    preview = analyze(session, filename, data)
    job = ImportJob(filename=filename, status="running", counts=preview["counts"],
                    options={"owners": owners, "duplicates": duplicates, "existing": existing,
                             "free_only": free_only, "use_ai": use_ai and not free_only, "added_by": actor.id})
    session.add(job)
    session.flush()
    for row in preview["rows"]:
        if row["status"] == "invalid":
            continue
        if row["status"] == "dup_in_file" and duplicates == "skip":
            continue
        if row["status"] == "existing" and existing == "skip":
            continue
        item = dr.create_draft(session, actor, row["code"], owners=owners, job_id=job.id,
                               on_existing="copy" if existing == "copy" else "ask")
        if item is not None and row["status"] == "dup_in_file":
            dr._update(item, copy=True)
    session.flush()
    return job


def job_summary(session: Session, job: ImportJob) -> dict:
    """מצב הייבוא: ספירות לפי מצב הטיוטה, התקדמות ועלות AI."""
    items = [i for i in session.scalars(select(ReviewItem).where(ReviewItem.kind == dr.KIND))
             if i.payload.get("job_id") == job.id]
    by: dict[str, int] = {}
    cost = 0.0
    for i in items:
        by[i.payload.get("status", "?")] = by.get(i.payload.get("status", "?"), 0) + 1
        cost += float(i.payload.get("cost_usd") or 0)
    waiting = by.get("queued", 0) + by.get("error", 0)
    total = len(items)
    return {"id": job.id, "filename": job.filename, "status": job.status, "options": job.options,
            "file_counts": job.counts, "drafts": total, "by_status": by, "done": total - waiting,
            "progress": round(100 * (total - waiting) / total) if total else 100, "cost_usd": round(cost, 4),
            "created_at": job.created_at.isoformat(),
            "finished_at": job.finished_at.isoformat() if job.finished_at else None}


def not_found_csv(session: Session, job: ImportJob) -> bytes:
    """CSV (UTF-8 עם BOM) של הקודים שלא נמצאו או נכשלו, עם מספר הניסיונות והשגיאה."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["ברקוד", "סוג", "מצב", "שגיאות"])
    for i in session.scalars(select(ReviewItem).where(ReviewItem.kind == dr.KIND).order_by(ReviewItem.id)):
        p = i.payload
        if p.get("job_id") == job.id and p.get("status") in ("not_found", "error"):
            w.writerow([p.get("code"), "ISBN" if p.get("kind") == "isbn" else "ברקוד",
                        "לא נמצא" if p.get("status") == "not_found" else "שגיאה", "; ".join(p.get("errors") or [])])
    return ("﻿" + buf.getvalue()).encode("utf-8")
