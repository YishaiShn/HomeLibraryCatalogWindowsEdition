"""מודול core.export – ייצוא הטבלה ל-CSV או ל-Excel (תוכנית האב, סעיף 6.2).

מה אפשר לבחור (ExportRequest):
- פורמט: "csv" או "xlsx".
- מצב: "user" – הטבלה של פרופיל אחד (העמודות האישיות שלו: סטטוס, דירוג,
  הערות, קריאה אחרונה...), עם אפשרות "רק הספרים שלו" לפי "שייך ל";
  או "unified" – טבלה אחודה: שורה לכל ספר, ולכל עמודה אישית עמודה נפרדת
  לכל פרופיל ("דירוג – מנהל", "דירוג – דנה").
- עמודות: רשימת מפתחות (כמו בטבלה במסך), או None = כל העמודות.
- עד 3 פרמטרים, "וגם" ביניהם: לעמודת טקסט – ערך שמוכל בשדה (אחרי
  נרמול: בלי ניקוד, אותיות סופיות וכו'); למספרים ותאריכים – טווח מ/עד.
- עמודות מזהה אופציונליות (מזהי סופרים, הוצאה, ז'אנרים, עותקים).

הרשאות: כל פרופיל מייצא את עצמו (export.self); ייצוא של פרופיל אחר או
טבלה אחודה – מנהל בלבד (export.all). מחירים – רק לפרופיל שמורשה לנתוני
רכישה (מנהל וחבר בית; לא ילד).

כללי הקובץ:
- CSV: תמיד UTF-8 עם BOM, מפריד פסיק, כל טקסט במירכאות, סוף שורה CRLF.
- Excel: ‎.xlsx אמיתי; גיליון מימין לשמאל; כותרת מודגשת, מוקפאת ועם סינון;
  רוחב עמודות מותאם; גופן Arial (עברית וניקוד); ISBN/ברקוד/דאנאקוד כטקסט;
  תאריכים אמיתיים בתבנית dd/mm/yyyy; מספרים כמספרים; גיליון "פרטי ייצוא".
- ערכים מרובים מופרדים ב-"; ".
- הגנה מנוסחאות: טקסט שמתחיל ב-= + - @ (או טאב/CR) נשמר כטקסט – ב-CSV
  עם גרש בתחילתו, ב-Excel כתא מסוג טקסט.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core.normalize import normalize_name
from homelib.core.table import book_rows
from homelib.core.users import PermissionDenied, can, require
from homelib.storage.models import Genre, Language, User

SEP = "; "


@dataclass(frozen=True)
class ExportColumn:
    """עמודה בקובץ המיוצא.

    Attributes:
        key: המזהה (זהה למפתח העמודה בממשק).
        label: הכותרת בעברית.
        kind: text / int / float / date / code (code = טקסט שאסור להפוך למספר).
        get: מחזירה את הערך משורת טבלה (book_rows) ומהקשר הייצוא.
        personal: עמודה של נתונים אישיים (בטבלה אחודה – עמודה לכל פרופיל).
        price: עמודת מחיר – רק לפרופיל מורשה.
        width: רוחב בתווים ב-Excel.
    """

    key: str
    label: str
    kind: str
    get: Callable[[dict, "_Ctx"], Any]
    personal: bool = False
    price: bool = False
    width: int = 14


@dataclass
class _Ctx:
    """הקשר לחישוב ערכים: שמות שפות וקודי ז'אנרים."""

    languages: dict[str, str]
    genre_codes: dict[int, str]


def _names(items: list[dict]) -> str:
    """שמות אנשים מופרדים ב-"; "."""
    return SEP.join(p["name"] for p in items)


def _date(v: str | None) -> date | None:
    """מחרוזת ISO (תאריך או תאריך ושעה) → date."""
    if not v:
        return None
    return date.fromisoformat(v[:10])


COLUMNS: list[ExportColumn] = [
    ExportColumn("code", "מזהה", "code", lambda r, c: r["code"], width=11),
    ExportColumn("title", "שם", "text", lambda r, c: r["title"], width=36),
    ExportColumn("subtitle", "כותר משנה", "text", lambda r, c: r["subtitle"], width=24),
    ExportColumn("original_title", "שם מקורי", "text", lambda r, c: r["original_title"], width=24),
    ExportColumn("authors", "מחבר", "text", lambda r, c: _names(r["authors"]), width=24),
    ExportColumn("translators", "מתרגם", "text", lambda r, c: _names(r["translators"]), width=20),
    ExportColumn("editors", "עורך", "text", lambda r, c: SEP.join(
        e["name"] + (f" ({e['role']})" if e.get("role") and e["role"] != "עורך" else "") for e in r["editors"]), width=20),
    ExportColumn("publisher", "הוצאה", "text", lambda r, c: r["publisher"]["name"] if r["publisher"] else None, width=18),
    ExportColumn("genres", "ז'אנר", "text", lambda r, c: SEP.join(r["genres"]), width=20),
    ExportColumn("language", "שפה", "text", lambda r, c: c.languages.get(r["language"] or "", r["language"]), width=9),
    ExportColumn("original_language", "שפת מקור", "text",
                 lambda r, c: c.languages.get(r["original_language"] or "", r["original_language"]), width=9),
    ExportColumn("year", "שנה", "int", lambda r, c: r["year"], width=7),
    ExportColumn("edition", "מהדורה", "text", lambda r, c: r["edition"], width=10),
    ExportColumn("pages", "עמודים", "int", lambda r, c: r["pages"], width=8),
    ExportColumn("actual_pages", "עמודים בפועל", "int", lambda r, c: r["actual_pages"], width=10),
    ExportColumn("isbn", "ISBN", "code", lambda r, c: r["isbn"], width=16),
    ExportColumn("barcode", "ברקוד", "code", lambda r, c: r["barcode"], width=16),
    ExportColumn("danacode", "דאנאקוד", "code", lambda r, c: r["danacode"], width=12),
    ExportColumn("series", "סדרה", "text", lambda r, c: r["series"], width=18),
    ExportColumn("series_number", "מס' בסדרה", "text", lambda r, c: r["series_number"], width=8),
    ExportColumn("format", "פורמט", "text", lambda r, c: r["format"], width=10),
    ExportColumn("copies", "עותקים", "int", lambda r, c: r["copies"], width=7),
    ExportColumn("owners", "שייך ל", "text", lambda r, c: SEP.join(r["owner_names"]) or "משותף", width=14),
    ExportColumn("purchase_date", "תאריך רכישה", "date", lambda r, c: _date(r["purchase_date"]), price=True, width=12),
    ExportColumn("purchase_price", "מחיר", "float", lambda r, c: r["purchase_price"], price=True, width=9),
    ExportColumn("status", "סטטוס", "text", lambda r, c: r["status"], personal=True, width=10),
    ExportColumn("rating", "דירוג", "float", lambda r, c: r["rating"], personal=True, width=7),
    ExportColumn("notes", "הערות", "text", lambda r, c: r["notes"], personal=True, width=30),
    ExportColumn("wishlist", "משאלה", "text", lambda r, c: "כן" if r["wishlist"] else None, personal=True, width=7),
    ExportColumn("start_date", "התחלה", "date", lambda r, c: _date(r["start_date"]), personal=True, width=12),
    ExportColumn("finish_date", "סיום", "date", lambda r, c: _date(r["finish_date"]), personal=True, width=12),
    ExportColumn("reading_days", "ימי קריאה", "int", lambda r, c: r["reading_days"], personal=True, width=9),
    ExportColumn("pages_per_day", "עמודים ליום", "float", lambda r, c: r["pages_per_day"], personal=True, width=10),
    ExportColumn("created_at", "נוסף", "date", lambda r, c: _date(r["created_at"]), width=12),
]
COLUMN_BY_KEY = {c.key: c for c in COLUMNS}

#: עמודות מזהה שנוספות רק כשמבקשים (include_ids).
ID_COLUMNS: list[ExportColumn] = [
    ExportColumn("author_codes", "מזהי מחברים", "code", lambda r, c: SEP.join(p["code"] for p in r["authors"]), width=16),
    ExportColumn("translator_codes", "מזהי מתרגמים", "code", lambda r, c: SEP.join(p["code"] for p in r["translators"]), width=16),
    ExportColumn("editor_codes", "מזהי עורכים", "code", lambda r, c: SEP.join(p["code"] for p in r["editors"]), width=16),
    ExportColumn("publisher_code", "מזהה הוצאה", "code", lambda r, c: r["publisher"]["code"] if r["publisher"] else None, width=11),
    ExportColumn("genre_codes", "מזהי ז'אנרים", "code", lambda r, c: SEP.join(c.genre_codes.get(g, "") for g in r["genre_ids"]), width=14),
    ExportColumn("copy_codes", "מזהי עותקים", "code", lambda r, c: SEP.join(x["code"] for x in r["copy_list"]), width=20),
]


@dataclass
class ExportParam:
    """פרמטר סינון אחד: key + value (מוכל, לטקסט) או low/high (טווח, למספר / תאריך)."""

    key: str
    value: str | None = None
    low: str | None = None
    high: str | None = None

    def describe(self) -> str:
        """תיאור קצר לשם הקובץ ולגיליון "פרטי ייצוא", למשל "סטטוס=נקרא" או "שנה 2000–2010"."""
        label = (COLUMN_BY_KEY.get(self.key) or ExportColumn(self.key, self.key, "text", lambda r, c: None)).label
        if self.value:
            return f"{label}={self.value}"
        return f"{label} {self.low or ''}–{self.high or ''}"


@dataclass
class ExportRequest:
    """בקשת ייצוא (ראו תיעוד המודול)."""

    fmt: str = "xlsx"
    mode: str = "user"
    profile_id: int | None = None
    only_owned: bool = False
    columns: list[str] | None = None
    params: list[ExportParam] = field(default_factory=list)
    include_ids: bool = False


@dataclass
class ExportResult:
    """הקובץ שנוצר: שם (Unicode), תוכן, סוג MIME ומספר השורות."""

    filename: str
    content: bytes
    mime: str
    rows: int


# ---------------------------------------------------------------- סינון

def _comparable(col: ExportColumn, raw: str) -> Any:
    """ממירה גבול טווח מהמשתמש לטיפוס של העמודה (מספר / תאריך)."""
    raw = raw.strip()
    if col.kind in ("int", "float"):
        return float(raw)
    if col.kind == "date":
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", raw):
            d, m, y = raw.split("/")
            return date(int(y), int(m), int(d))
        return date.fromisoformat(raw)
    return raw


def _matches(row: dict, ctx: _Ctx, p: ExportParam) -> bool:
    """האם שורה עומדת בפרמטר. עמודה לא מוכרת → ValueError."""
    col = COLUMN_BY_KEY.get(p.key)
    if col is None:
        raise ValueError(f"עמודה לא מוכרת לסינון: {p.key}")
    v = col.get(row, ctx)
    if p.value is not None and p.value != "":
        return normalize_name(p.value) in normalize_name("" if v is None else str(v))
    if v is None:
        return False
    if p.low not in (None, "") and v < _comparable(col, p.low):
        return False
    if p.high not in (None, "") and v > _comparable(col, p.high):
        return False
    return True


# ---------------------------------------------------------------- עזרים

_DANGER = ("=", "+", "-", "@", "\t", "\r")


def _safe_text(v: str) -> str:
    """CSV: טקסט שמתחיל בתו של נוסחה מקבל גרש בתחילתו, כדי ש-Excel לא יריץ אותו."""
    return "'" + v if v.startswith(_DANGER) else v


def _sheet_title(text: str) -> str:
    """שם גיליון חוקי ב-Excel: בלי []:*?/\\ ועד 31 תווים."""
    return re.sub(r"[\[\]:*?/\\]", "", text)[:31]


def _file_part(text: str) -> str:
    """חלק בטוח לשם קובץ (Unicode נשמר; בלי / \\ : * ? \" < > |)."""
    return re.sub(r'[/\\:*?"<>|]+', "-", text).strip()


def _people_allowed(actor: User, req: ExportRequest, session: Session) -> list[User]:
    """הפרופילים שהנתונים האישיים שלהם ייוצאו, אחרי בדיקת הרשאות."""
    if req.mode == "unified":
        require(actor, "export.all")
        return list(session.scalars(select(User).where(User.is_active.is_(True)).order_by(User.id)))
    target = actor if req.profile_id in (None, actor.id) else session.get(User, req.profile_id)
    if target is None:
        raise ValueError("הפרופיל לא נמצא")
    require(actor, "export.self" if target.id == actor.id else "export.all")
    return [target]


# ---------------------------------------------------------------- הייצוא

def build_export(session: Session, actor: User, req: ExportRequest, today: date | None = None) -> ExportResult:
    """מכינה קובץ ייצוא לפי הבקשה.

    Args:
        session: חיבור פתוח למסד.
        actor: מי שמייצא (קובע הרשאות ומחירים).
        req: הבקשה (פורמט, מצב, פרופיל, עמודות, פרמטרים, מזהים).
        today: התאריך לשם הקובץ ולחישוב ימי קריאה (לבדיקות).

    Returns:
        ExportResult עם שם קובץ, תוכן וסוג MIME.

    Raises:
        PermissionDenied: ייצוא של פרופיל אחר או אחוד בלי export.all.
        ValueError: פורמט / עמודה / פרמטר לא חוקיים, או יותר מ-3 פרמטרים.
    """
    today = today or date.today()
    if req.fmt not in ("csv", "xlsx"):
        raise ValueError("פורמט לא נתמך")
    if len(req.params) > 3:
        raise ValueError("עד 3 פרמטרים")
    people = _people_allowed(actor, req, session)
    ctx = _Ctx(languages={l.code: l.name_he for l in session.scalars(select(Language))},
               genre_codes={g.id: g.code for g in session.scalars(select(Genre))})

    keys = req.columns or [c.key for c in COLUMNS]
    unknown = [k for k in keys if k not in COLUMN_BY_KEY]
    if unknown:
        raise ValueError(f"עמודות לא מוכרות: {', '.join(unknown)}")
    show_prices = can(actor, "receipt.add")
    cols = [COLUMN_BY_KEY[k] for k in keys if show_prices or not COLUMN_BY_KEY[k].price]
    if req.include_ids:
        cols = cols + ID_COLUMNS

    # שורות לכל פרופיל (הנתונים האישיים שונים); השורות הכלליות זהות
    rows_by_user = {u.id: {r["id"]: r for r in book_rows(session, u, today)} for u in people}
    base = rows_by_user[people[0].id]
    order = list(base.values())
    if req.mode == "user" and req.only_owned:
        order = [r for r in order if people[0].id in r["owners"]]
    order = [r for r in order if all(_matches(r, ctx, p) for p in req.params)]

    # כותרות וערכים
    headers: list[str] = []
    getters: list[tuple[ExportColumn, Callable[[dict], Any]]] = []
    for col in cols:
        if col.personal and req.mode == "unified":
            for u in people:
                headers.append(f"{col.label} – {u.name}")
                getters.append((col, lambda r, col=col, uid=u.id: col.get(rows_by_user[uid][r["id"]], ctx)))
        else:
            headers.append(col.label)
            getters.append((col, lambda r, col=col: col.get(r, ctx)))
    matrix = [[g(r) for _, g in getters] for r in order]

    who = "אחוד" if req.mode == "unified" else people[0].name
    parts = ["ספריה", who, today.isoformat()] + [p.describe() for p in req.params]
    filename = _file_part(" – ".join(parts))[:150] + f".{req.fmt}"
    details = [("פרופיל", who), ("תאריך", today.strftime("%d/%m/%Y")), ("ספרים", str(len(order))),
               ("פרמטרים", " · ".join(p.describe() for p in req.params) or "הכול"),
               ("רק הספרים שלו", "כן" if req.only_owned and req.mode == "user" else "לא"),
               ("מחירים", "כלולים" if show_prices else "הוסתרו (אין הרשאה)")]

    if req.fmt == "csv":
        content = _to_csv(headers, getters, matrix)
        mime = "text/csv; charset=utf-8"
    else:
        content = _to_xlsx(headers, getters, matrix, f"ספריה – {who}", details)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return ExportResult(filename, content, mime, len(order))


def _to_csv(headers: list[str], getters, matrix: list[list[Any]]) -> bytes:
    """CSV: UTF-8 עם BOM, פסיק, כל טקסט במירכאות, CRLF, תאריכים dd/mm/yyyy."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=",", quotechar='"', quoting=csv.QUOTE_NONNUMERIC, lineterminator="\r\n")
    w.writerow(headers)
    for row in matrix:
        out: list[Any] = []
        for (col, _), v in zip(getters, row):
            if v is None:
                out.append("")
            elif isinstance(v, date):
                out.append(v.strftime("%d/%m/%Y"))
            elif col.kind in ("int", "float") and isinstance(v, (int, float)):
                out.append(int(v) if col.kind == "int" else v)
            else:
                out.append(_safe_text(str(v)))
        w.writerow(out)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def _to_xlsx(headers: list[str], getters, matrix: list[list[Any]], title: str,
             details: list[tuple[str, str]]) -> bytes:
    """Excel: גיליון RTL, כותרת מודגשת/מוקפאת/מסוננת, טיפוסים נכונים, וגיליון "פרטי ייצוא"."""
    from openpyxl import Workbook
    from openpyxl.cell.cell import TYPE_STRING
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = _sheet_title(title)
    ws.sheet_view.rightToLeft = True
    font, bold = Font(name="Arial", size=11), Font(name="Arial", size=11, bold=True)
    ws.append(headers)
    for cell in ws[1]:
        cell.font = bold
        cell.fill = PatternFill("solid", fgColor="E3EFE9")
        cell.alignment = Alignment(horizontal="right", vertical="center")
    for r_idx, row in enumerate(matrix, start=2):
        for c_idx, ((col, _), v) in enumerate(zip(getters, row), start=1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.font = font
            if v is None:
                continue
            if col.kind == "date" and isinstance(v, date):
                cell.value = datetime(v.year, v.month, v.day)
                cell.number_format = "dd/mm/yyyy"
            elif col.kind in ("int", "float") and isinstance(v, (int, float)):
                cell.value = v
                cell.number_format = "0" if col.kind == "int" else "General"
            else:
                cell.value = str(v)
                cell.data_type = TYPE_STRING  # גם "=..." נשאר טקסט, וגם ISBN לא הופך למספר
                cell.number_format = "@"
    for c_idx, (col, _) in enumerate(getters, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = max(col.width, min(len(headers[c_idx - 1]) + 2, 30))
    ws.freeze_panes = "A2"
    if headers:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(len(matrix) + 1, 1)}"

    info = wb.create_sheet("פרטי ייצוא")
    info.sheet_view.rightToLeft = True
    for k, v in details:
        info.append([k, v])
    for row in info.iter_rows():
        row[0].font, row[1].font = bold, font
        row[1].data_type = TYPE_STRING
    info.column_dimensions["A"].width, info.column_dimensions["B"].width = 18, 50
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def available_columns(actor: User) -> list[dict]:
    """רשימת העמודות לחלון הייצוא: מפתח, כותרת, אישית?, מחיר? (מחירים רק למורשה)."""
    show_prices = can(actor, "receipt.add")
    return [{"key": c.key, "label": c.label, "personal": c.personal, "kind": c.kind}
            for c in COLUMNS if show_prices or not c.price]


__all__ = ["COLUMNS", "ExportParam", "ExportRequest", "ExportResult", "ID_COLUMNS", "PermissionDenied",
           "available_columns", "build_export"]
