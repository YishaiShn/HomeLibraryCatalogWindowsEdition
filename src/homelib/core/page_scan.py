"""מודול core.page_scan – "צילום עמוד": נתונים מעמוד הקרדיטים / השער אל המקום הנכון בקטלוג.

הקריאה עצמה (תמונה → שדות) נעשית ב-providers.vision. כאן מה שעושים איתה:

1. read_pages – מכינה את התמונות, בודקת את התקרה החודשית, קוראת (AI)
   ורושמת את העלות. מחזירה PageResult.
2. לספר קיים:
   - compare – טבלת השוואה שדה-שדה: לכל שדה שנקרא – הערך עכשיו, הערך
     שנקרא, הטקסט המודפס ("evidence"), ולאן הוא ייכנס: לספר (שנת הוצאה,
     מהדורה, ISBN, דאנאקוד, שם מקורי, מתרגמים, עורכים...) או לעותק
     (מספר הדפסה ושנת הדפסה – שייכים לעותק הפיזי שצולם, סעיף 4.8). שדה
     שריק עכשיו מסומן מראש; שדה עם ערך אחר – לא (המשתמש מחליט).
   - apply – שומרת רק את השדות שאושרו, דרך פונקציות העריכה הרגילות של
     core.books (כך ההרשאות, מפתח הייחודיות והאינדקס עובדים כרגיל), ומתעדת אותם ב-ai_suggestions (provider="page").
3. לטיוטה (סריקה / ייבוא ברקודים):
   - apply_to_draft – השדות שנקראו נכנסים לטיוטה כמקור "page" (עדיפות
     ראשונה – זה מה שמודפס בספר עצמו); הערך הקודם נשאר כחלופה. הם נשמרים
     גם ב-payload["page_fields"], כך שחיפוש חוזר בספקים לא דורס אותם.
   - create_page_draft – ספר חדש מצילום בלבד: אם בעמוד יש ISBN – טיוטה
     רגילה לפי ה-ISBN (הספקים משלימים עטיפה ותקציר) עם שדות העמוד; אחרת
     טיוטה מסוג "page" בלי קוד, מוכנה לאישור.

התמונות עצמן לא נשמרות – רק מה שנקרא מהן.
"""

from __future__ import annotations

from typing import Any, Callable

from sqlalchemy.orm import Session

from homelib.core import books as bk
from homelib.core.normalize import normalize_edition, normalize_isbn, normalize_name
from homelib.core.users import require
from homelib.providers import ai as ai_mod
from homelib.providers.vision import ESTIMATE_USD, MAX_IMAGES, PageReader, PageResult, prepare_image
from homelib.storage.models import AiSuggestion, Book, Copy, Language, ReviewItem, User

#: שדות שנכנסים לעותק (ולא לספר).
COPY_FIELDS = ("printing_number", "print_year")
#: שמות השדות בעברית (לממשק ולשורת הפקודה), לפי סדר התצוגה.
LABELS = {
    "title": "שם", "subtitle": "כותר משנה", "original_title": "שם מקורי", "authors": "מחבר",
    "translators": "תרגום", "editors": "עריכה", "publisher": "הוצאה", "year": "שנת הוצאה",
    "edition": "מהדורה", "printing_number": "מספר הדפסה", "print_year": "שנת הדפסה", "isbn13": "ISBN",
    "danacode": "דאנאקוד", "language": "שפה", "original_language": "שפת מקור", "series": "סדרה",
    "series_number": "מס' בסדרה",
}
#: שדות פשוטים של הספר (update_fields): שם השדה בעמוד → העמודה בספר.
SIMPLE = {"title": "title", "subtitle": "subtitle", "original_title": "original_title", "year": "year",
          "danacode": "danacode", "series": "series", "series_number": "series_number"}

ReaderFactory = Callable[[str, str], Any]


# ---------------------------------------------------------------- קריאה

def check_budget(session: Session, model: str) -> None:
    """BudgetExceeded אם קריאת עמוד נוספת עלולה לעבור את התקרה החודשית."""
    st = ai_mod.ai_settings(session)
    est = ESTIMATE_USD.get(model, 0.05)
    if st["spent_usd"] + est > st["cap_usd"]:
        raise ai_mod.BudgetExceeded(f"תקרת העלות החודשית ({st['cap_usd']:.2f}$) הייתה נעברת – "
                                    f"הוצאו כבר {st['spent_usd']:.2f}$ החודש")


def read_pages(session: Session, images: list[bytes], known: dict | None = None,
               reader_factory: ReaderFactory | None = None) -> PageResult:
    """קוראת תמונות של עמודי ספר ומחזירה את השדות שנמצאו.

    Args:
        images: הקבצים כפי שהועלו (JPEG / PNG / HEIC...), 1 עד MAX_IMAGES.
        known: מה שכבר ידוע (שם, ISBN) – רק כרמז למודל.
        reader_factory: (key, model) → קורא (בבדיקות – מדומה); ברירת מחדל PageReader.

    Raises:
        ValueError: אין תמונות / יותר מדי / AI כבוי או בלי מפתח.
        vision.PageImageError: קובץ שאינו תמונה קריאה.
        ai.BudgetExceeded: התקרה החודשית.
        ProviderError: שגיאה מ-Claude.
    """
    from homelib.core.secrets import get_secret

    if not images:
        raise ValueError("לא נבחרה תמונה")
    if len(images) > MAX_IMAGES:
        raise ValueError(f"עד {MAX_IMAGES} תמונות בכל פעם")
    st = ai_mod.ai_settings(session)
    if not st["has_key"]:
        raise ValueError("צריך מפתח Claude (ANTHROPIC_API_KEY) – מסך \"מפתחות API\"")
    if not st["enabled"]:
        raise ValueError("ה-AI כבוי בהגדרות החיפוש")
    prepared = [prepare_image(b) for b in images]
    check_budget(session, st["model"])
    factory = reader_factory or (lambda key, model: PageReader(key, model))
    result = factory(get_secret("ANTHROPIC_API_KEY"), st["model"]).read(prepared, known)
    ai_mod.record_cost(session, result.cost_usd)
    session.flush()
    return result


def known_of(book: Book | None) -> dict | None:
    """מה שידוע על ספר – כרמז לקורא."""
    if book is None:
        return None
    return {k: v for k, v in {"title": book.title, "isbn": book.isbn13}.items() if v}


# ---------------------------------------------------------------- השוואה לספר

def editor_text(e: dict) -> str:
    """עורך לתצוגה: "שם" או "שם (תפקיד)" כשהתפקיד אינו "עורך"."""
    role = e.get("role") or "עורך"
    return e["name"] if role == "עורך" else f"{e['name']} ({role})"


def parse_editor(x: Any) -> bk.EditorInput | None:
    """עורך מהממשק: {"name","role"} או "שם (תפקיד)" → EditorInput."""
    import re

    if isinstance(x, dict):
        name = str(x.get("name") or "").strip()
        return bk.EditorInput(name, str(x.get("role") or "עורך").strip()) if name else None
    s = str(x or "").strip()
    if not s:
        return None
    m = re.match(r"^(.*?)\s*\(([^()]+)\)\s*$", s)
    return bk.EditorInput(m.group(1).strip(), m.group(2).strip()) if m and m.group(1).strip() else bk.EditorInput(s)


def _people(session: Session, book: Book, kind: str) -> list:
    """האנשים בספר לפי הסדר (שמות כפי ששימשו בספר; לעורכים – עם תפקיד)."""
    from homelib.core.table import _people as load_people

    key = {"author": "authors", "translator": "translators", "editor": "editors"}[kind]
    items = load_people(session, [book.id])[key].get(book.id, [])
    if kind == "editor":
        return [{"name": p["name"], "role": p.get("role") or "עורך"} for p in items]
    return [p["name"] for p in items]


def pick_copy(book: Book, copy_id: int | None = None) -> Copy | None:
    """העותק שאליו ייכנסו פרטי ההדפסה: זה שנבחר, אחרת הראשון שעוד אין לו
    פרטי הדפסה, אחרת הראשון."""
    if copy_id is not None:
        return next((c for c in book.copies if c.id == copy_id), None)
    return next((c for c in book.copies if c.printing_number is None and c.print_year is None),
                book.copies[0] if book.copies else None)


def current_values(session: Session, book: Book, copy: Copy | None) -> dict[str, Any]:
    """הערכים הנוכחיים בספר ובעותק, באותה צורה שבה הקורא מחזיר אותם."""
    publisher = None
    if book.publisher_name_id:
        from homelib.storage.models import PublisherName

        pn = session.get(PublisherName, book.publisher_name_id)
        publisher = pn.name if pn else None
    return {
        "title": book.title, "subtitle": book.subtitle, "original_title": book.original_title,
        "authors": _people(session, book, "author"), "translators": _people(session, book, "translator"),
        "editors": _people(session, book, "editor"), "publisher": publisher, "year": book.year,
        "edition": book.edition, "isbn13": book.isbn13, "danacode": book.danacode, "language": book.language_code,
        "original_language": book.original_language_code, "series": book.series,
        "series_number": book.series_number,
        "printing_number": copy.printing_number if copy else None, "print_year": copy.print_year if copy else None,
    }


def _key(field: str, v: Any) -> Any:
    """ערך להשוואה: ISBN בלי מקפים, מהדורה כמספר, שמות מנורמלים."""
    if v in (None, "", []):
        return None
    if field == "editors":
        return tuple((normalize_name(e["name"]), e.get("role") or "עורך") for e in v)
    if isinstance(v, list):
        return tuple(normalize_name(str(x)) for x in v)
    if field == "isbn13":
        return normalize_isbn(str(v)) or str(v)
    if field == "edition":
        return normalize_edition(str(v)) or normalize_name(str(v))
    if field == "danacode":
        return "".join(ch for ch in str(v) if ch.isdigit())
    if isinstance(v, str):
        return normalize_name(v)
    return v


def compare(session: Session, book: Book, result: PageResult, copy_id: int | None = None) -> dict:
    """השוואה שדה-שדה בין מה שנקרא לבין הספר.

    Returns:
        {"rows": [{field, label, target ("book"/"copy"), current, found, evidence, same, checked}],
         "copies": [{id, code, printing_number, print_year}], "copy_id": העותק שנבחר}.
    """
    copy = pick_copy(book, copy_id)
    cur = current_values(session, book, copy)
    rows = []
    for f in LABELS:
        if f not in result.fields:
            continue
        found = result.fields[f]["value"]
        same = _key(f, found) == _key(f, cur.get(f))
        empty = cur.get(f) in (None, "", [])
        rows.append({"field": f, "label": LABELS[f], "target": "copy" if f in COPY_FIELDS else "book",
                     "current": cur.get(f), "found": found, "evidence": result.fields[f].get("evidence"),
                     "same": same, "checked": empty and not same})
    return {"rows": rows, "copy_id": copy.id if copy else None,
            "copies": [{"id": c.id, "code": c.code, "printing_number": c.printing_number,
                        "print_year": c.print_year} for c in book.copies]}


# ---------------------------------------------------------------- החלה על ספר

def update_copy(session: Session, actor: User, copy: Copy, **fields: Any) -> None:
    """מעדכנת פרטי עותק (הדפסה, מחזיק, מצב, הערות) – הרשאת copy.edit."""
    require(actor, "copy.edit")
    allowed = {"printing_number", "print_year", "holding", "condition", "notes"}
    bad = set(fields) - allowed
    if bad:
        raise ValueError(f"שדות עותק לא מוכרים: {sorted(bad)}")
    for k, v in fields.items():
        setattr(copy, k, v)
    session.flush()


def _int(v: Any) -> int | None:
    """מספר שלם מערך מהממשק (ריק → None)."""
    if v in (None, ""):
        return None
    try:
        return int(str(v).strip())
    except ValueError as e:
        raise ValueError(f"לא מספר: {v}") from e


def _language(session: Session, code: Any) -> str | None:
    """קוד שפה שקיים בטבלת השפות (אחרת ValueError)."""
    if code in (None, ""):
        return None
    c = str(code).strip().lower()
    if session.get(Language, c) is None:
        raise ValueError(f"שפה לא מוכרת בקטלוג: {c} (אפשר להוסיף אותה במסך השפות)")
    return c


def apply(session: Session, actor: User, book: Book, values: dict[str, Any], copy_id: int | None = None,
          evidence: dict[str, str] | None = None) -> dict:
    """שומרת בספר ובעותק את השדות שאושרו.

    Args:
        values: שדה → ערך (אחרי עריכה של המשתמש). רשימות – רשימות שמות;
            עורכים – {"name","role"} או "שם (תפקיד)". ערך ריק = ניקוי השדה.
        copy_id: העותק שאליו נכנסים מספר ההדפסה ושנת ההדפסה (None = pick_copy).
        evidence: הטקסט המודפס לכל שדה – נשמר בתיעוד (ai_suggestions).

    Returns:
        {"applied": [שדות], "copy_id": ...}.

    Raises:
        ValueError: שדה לא מוכר, מספר / שפה / ISBN לא תקינים, אין עותק.
        PermissionDenied, KeyConflict, AmbiguousName: מפונקציות העריכה הרגילות.
    """
    require(actor, "book.edit")
    unknown = set(values) - set(LABELS)
    if unknown:
        raise ValueError(f"שדות לא מוכרים: {sorted(unknown)}")
    applied: list[str] = []
    simple: dict[str, Any] = {}
    for f, col in SIMPLE.items():
        if f in values:
            v = values[f]
            simple[col] = _int(v) if f == "year" else (str(v).strip() or None if v is not None else None)
    if "title" in simple and not simple["title"]:
        raise ValueError("שם הספר לא יכול להיות ריק")
    for f, col in (("language", "language_code"), ("original_language", "original_language_code")):
        if f in values:
            simple[col] = _language(session, values[f])
    if simple:
        bk.update_fields(session, actor, book, **simple)
        applied += [f for f in values if f in SIMPLE or f in ("language", "original_language")]
    if "isbn13" in values or "edition" in values:
        isbn = values.get("isbn13", book.isbn13)
        if isbn and normalize_isbn(str(isbn)) is None:
            raise ValueError(f"ISBN לא תקין: {isbn}")
        bk.update_keys(session, actor, book, barcode=book.barcode, isbn=isbn or None,
                       edition=(values.get("edition", book.edition) or None))
        applied += [f for f in ("isbn13", "edition") if f in values]
    for f, kind in (("authors", "author"), ("translators", "translator")):
        if f in values:
            bk.set_people(session, actor, book, kind, [str(x).strip() for x in values[f] or [] if str(x).strip()])
            applied.append(f)
    if "editors" in values:
        eds = [e for e in (parse_editor(x) for x in values["editors"] or []) if e]
        bk.set_people(session, actor, book, "editor", eds)
        applied.append("editors")
    if "publisher" in values:
        p = str(values["publisher"] or "").strip()
        bk.set_publisher(session, actor, book, p or None)
        applied.append("publisher")
    copy = None
    copy_values = {f: _int(values[f]) for f in COPY_FIELDS if f in values}
    if copy_values:
        copy = pick_copy(book, copy_id)
        if copy is None:
            raise ValueError("לספר אין עותק שאפשר לשמור בו את פרטי ההדפסה")
        update_copy(session, actor, copy, **copy_values)
        applied += list(copy_values)
    for f in applied:
        ev = (evidence or {}).get(f)
        session.add(AiSuggestion(book_id=book.id, field=f, value=values[f],
                                 source_url=f"עמוד: {ev}"[:1000] if ev else None, confidence=None,
                                 provider="page", status="accepted"))
    session.flush()
    return {"applied": applied, "copy_id": copy.id if copy else None}


# ---------------------------------------------------------------- טיוטות

#: שדות העמוד שנכנסים לטיוטה (core.drafts.FIELDS).
DRAFT_FIELDS = ("title", "subtitle", "original_title", "authors", "translators", "editors", "publisher", "year",
                "edition", "printing_number", "print_year", "language", "original_language", "danacode",
                "series", "series_number")


def draft_fields(result: PageResult) -> dict[str, dict]:
    """שדות העמוד בצורת שדות טיוטה ({value, source:"page", alts:[]}); עורכים כ"שם (תפקיד)"."""
    out = {}
    for f in DRAFT_FIELDS:
        if f not in result.fields:
            continue
        v = result.fields[f]["value"]
        if f == "editors":
            v = [editor_text(e) for e in v]
        out[f] = {"value": v, "source": "page", "alts": []}
    return out


def page_confidence(result: PageResult) -> str:
    """רמת ביטחון של טיוטה מהעמוד: high – קריאה ודאית (≥0.8) עם שם; medium – יש שם; אחרת low."""
    if result.value("title") and result.confidence >= 0.8:
        return "high"
    return "medium" if result.value("title") else "low"


def apply_to_draft(item: ReviewItem, result: PageResult) -> None:
    """מכניסה לטיוטה את מה שנקרא מהעמוד (מקור "page", עדיפות ראשונה).

    הערך הקודם של שדה (מספק) נשאר כחלופה. טיוטה שלא נמצאה בספקים, או
    שנכשלה בחיבור, הופכת ל"מוכנה" אם בעמוד היה שם ספר.
    """
    from homelib.core import drafts as dr

    p = item.payload
    page = draft_fields(result)
    fields = dict(p.get("fields") or {})
    for f, new in page.items():
        old = fields.get(f)
        alts = []
        if old and _key(f, old.get("value")) != _key(f, new["value"]):
            alts = [{"value": old["value"], "source": old.get("source")}, *[
                a for a in old.get("alts", []) if _key(f, a.get("value")) != _key(f, new["value"])]]
        fields[f] = {**new, "alts": alts}
    changes: dict[str, Any] = {
        "fields": fields, "page_fields": page,
        "page_evidence": {f: v.get("evidence") for f, v in result.fields.items() if v.get("evidence")},
        "cost_usd": round(float(p.get("cost_usd", 0.0)) + result.cost_usd, 4),
        "page_notes": result.notes,
    }
    if p.get("status") in ("not_found", "error") and fields.get("title"):
        changes["status"] = "ready"
    if changes.get("status") == "ready" or p.get("status") == "ready":
        order = {"low": 0, "medium": 1, "high": 2}
        cur, pc = p.get("confidence") or "low", page_confidence(result)
        changes["confidence"] = cur if order.get(cur, 0) >= order[pc] else pc
    dr._update(item, **changes)


def create_page_draft(session: Session, actor: User, result: PageResult, owners: list[int] | None = None) -> ReviewItem:
    """טיוטה של ספר חדש מצילום עמוד.

    יש בעמוד ISBN תקין → טיוטה רגילה לפי ה-ISBN (במצב queued – העובד ברקע
    ישלים מהספקים; ספר שכבר קיים → מצב exists, ופרטי ההדפסה ייכנסו לעותק
    החדש). אין ISBN → טיוטה מסוג "page" בלי קוד, במצב ready.

    Raises:
        ValueError: לא נקראו מהעמוד לא שם ולא ISBN.
    """
    from homelib.core import drafts as dr

    require(actor, "book.add")
    isbn = normalize_isbn(str(result.value("isbn13") or "")) if result.value("isbn13") else None
    if not isbn and not result.value("title"):
        raise ValueError("לא נמצאו בעמוד שם ספר או ISBN – נסו תמונה חדה יותר של עמוד הקרדיטים")
    if isbn:
        item = dr.create_draft(session, actor, isbn, owners=owners)
    else:
        payload = {"code": "", "kind": "page", "isbn13": None, "barcode": None, "status": "ready", "fields": {},
                   "covers": [], "sources": {}, "confidence": None, "existing_book_id": None, "job_id": None,
                   "owners": [actor.id] if owners is None else owners, "added_by": actor.id, "copy": False,
                   "errors": [], "attempts": 0, "ai_used": True, "cost_usd": 0.0}
        item = ReviewItem(kind=dr.KIND, payload=payload)
        session.add(item)
        session.flush()
    apply_to_draft(item, result)
    session.flush()
    return item


__all__ = ["COPY_FIELDS", "LABELS", "apply", "apply_to_draft", "compare", "create_page_draft", "current_values",
           "draft_fields", "editor_text", "known_of", "parse_editor", "pick_copy", "read_pages", "update_copy"]
