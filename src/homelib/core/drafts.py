"""מודול core.drafts – טיוטות ספרים מסריקה ומייבוא ברקודים (תוכנית האב, 5.3–5.6).

זרימה
-----
1. create_draft – ברקוד שנסרק (או שורה בקובץ) הופך לטיוטה בתור "לאישור"
   (review_queue, kind="book_draft") במצב "queued". אם יש כבר ספר עם אותו
   ISBN / ברקוד – המצב "exists" והטיוטה מציעה "עותק נוסף" או דילוג.
2. process_draft – העובד ברקע (providers.worker) שואל את הספקים החינמיים
   במקביל; אם לא נמצא, ומותר AI, ויש תקציב – שואל את ה-AI. התוצאה: לכל שדה
   ערך נבחר + מקור + חלופות מספקים אחרים, ורמת ביטחון (high/medium/low).
   מצבים: ready / not_found / error (ינוסה שוב) / exists.
3. approve_draft – יצירת הספר (או עותק נוסף) מהשדות, עם עריכות שהמשתמש
   עשה בטיוטה; עטיפה נבחרת מורדת ונשמרת (core.covers). approve_all_high –
   אישור גורף של כל הטיוטות בביטחון גבוה.

מבנה ה-payload של טיוטה
------------------------
    {"code": "9789650703479", "kind": "isbn"|"barcode", "isbn13": ..., "barcode": ...,
     "status": "queued"|"ready"|"not_found"|"exists"|"error"|"approved"|"skipped",
     "fields": {שדה: {"value": ..., "source": "nli", "alts": [{"value", "source"}]}},
     "covers": [{"url", "source"}], "sources": {ספק: כתובת}, "confidence": "high"|"medium"|"low",
     "existing_book_id": ..., "job_id": ..., "owners": [ids], "duplicate_of_draft": ...,
     "errors": [...], "attempts": n, "ai_used": bool, "cost_usd": 0.0, "categories": [...]}

רמת ביטחון:
- high – שני ספקים לפחות מסכימים על השם (אחרי נרמול), או ספר מהספרייה
  הלאומית / ספק עם ביטחון ≥0.9 שיש לו שם ומחבר;
- medium – ספק אחד עם שם;
- low – רק AI עם ביטחון נמוך מ-0.7.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from homelib.core import books as bk
from homelib.core.genres import display_name, find_genre
from homelib.core.normalize import classify_scan, normalize_name
from homelib.core.review import _close
from homelib.core.users import require
from homelib.providers.base import BookInfo
from homelib.storage.models import Book, ReviewItem, User

KIND = "book_draft"
#: שדות הטיוטה, לפי סדר התצוגה.
FIELDS = ("title", "subtitle", "original_title", "authors", "translators", "editors", "publisher", "year",
          "edition", "printing_number", "print_year", "pages", "language", "original_language", "danacode",
          "series", "series_number", "summary", "genres")
#: שדות הטיוטה שנכנסים לעותק שנוצר (מ"צילום עמוד" – core.page_scan).
COPY_DRAFT_FIELDS = ("printing_number", "print_year")
OPEN_STATES = ("queued", "ready", "not_found", "exists", "error")


# ---------------------------------------------------------------- יצירה

def classify(code: str) -> tuple[str | None, str | None, str | None]:
    """ברקוד → (kind, isbn13, barcode). kind None = קוד לא תקין (פחות מ-8 ספרות)."""
    isbn13, barcode = classify_scan(code)
    if isbn13:
        return "isbn", isbn13, isbn13
    if barcode and len(barcode) >= 8:
        return "barcode", None, barcode
    return None, None, None


def existing_book(session: Session, isbn13: str | None, barcode: str | None) -> Book | None:
    """ספר קיים עם אותו ISBN או אותו ברקוד (כל מהדורה)."""
    conds = []
    if isbn13:
        conds.append(Book.isbn13 == isbn13)
    if barcode:
        conds.append(Book.barcode_norm == barcode)
    if not conds:
        return None
    return session.scalars(select(Book).where(or_(*conds)).order_by(Book.id)).first()


def open_drafts(session: Session, job_id: int | None = None) -> list[ReviewItem]:
    """הטיוטות הפתוחות (אפשר רק של ייבוא אחד), מהישנה לחדשה."""
    q = select(ReviewItem).where(ReviewItem.kind == KIND, ReviewItem.status == "pending").order_by(ReviewItem.id)
    items = list(session.scalars(q))
    return [i for i in items if job_id is None or i.payload.get("job_id") == job_id]


def create_draft(session: Session, actor: User, code: str, *, owners: list[int] | None = None,
                 job_id: int | None = None, on_existing: str = "ask") -> ReviewItem | None:
    """טיוטה חדשה מברקוד.

    Args:
        actor: מי שסורק (book.add).
        code: הברקוד כפי שנקרא.
        owners: "שייך ל" לעותק שייווצר (None = מי שסורק; [] = משותף).
        job_id: ייבוא הקובץ שהטיוטה שייכת אליו.
        on_existing: ספר שכבר קיים – "ask" (טיוטה במצב exists), "skip" (לא
            נוצרת טיוטה; מחזירה None), "copy" (טיוטה exists שמאושרת כעותק).

    Raises:
        ValueError: קוד לא תקין.
    """
    require(actor, "book.add")
    kind, isbn13, barcode = classify(code)
    if kind is None:
        raise ValueError(f"קוד לא תקין: {code}")
    book = existing_book(session, isbn13, barcode)
    if book is not None and on_existing == "skip":
        return None
    payload: dict[str, Any] = {
        "code": isbn13 or barcode, "kind": kind, "isbn13": isbn13, "barcode": barcode,
        "status": "exists" if book else "queued", "fields": {}, "covers": [], "sources": {},
        "confidence": None, "existing_book_id": book.id if book else None, "job_id": job_id,
        "owners": [actor.id] if owners is None else owners, "added_by": actor.id,
        "copy": on_existing == "copy", "errors": [], "attempts": 0, "ai_used": False, "cost_usd": 0.0,
    }
    if book is None:
        same = [d for d in open_drafts(session) if d.payload.get("code") == payload["code"]]
        if same:
            payload["duplicate_of_draft"] = same[0].id
    item = ReviewItem(kind=KIND, payload=payload)
    session.add(item)
    session.flush()
    return item


def _update(item: ReviewItem, **changes: Any) -> None:
    """מעדכנת את ה-payload (עותק חדש, כדי ש-SQLAlchemy יזהה את השינוי ב-JSON)."""
    item.payload = {**item.payload, **changes}


# ---------------------------------------------------------------- מיזוג

def _value(info: BookInfo, field: str) -> Any:
    """ערך שדה מ-BookInfo (ריק → None)."""
    v = getattr(info, field, None)
    return v if v not in ("", [], None) else None


def _key(field: str, v: Any) -> Any:
    """ערך להשוואה בין ספקים."""
    if isinstance(v, list):
        return tuple(normalize_name(str(x)) for x in v)
    if isinstance(v, str):
        return normalize_name(v)
    return v


def merge(session: Session, infos: list[BookInfo]) -> dict:
    """משלבת את תשובות הספקים (לפי סדר העדיפות) לשדות טיוטה.

    Returns:
        {"fields", "covers", "sources", "confidence", "categories"}.
    """
    fields: dict[str, dict] = {}
    for f in FIELDS:
        if f == "genres":
            continue
        values = [(info.source, _value(info, f)) for info in infos if _value(info, f) is not None]
        if not values:
            continue
        chosen_src, chosen = values[0]
        alts, seen = [], {_key(f, chosen)}
        for src, v in values[1:]:
            if _key(f, v) not in seen:
                seen.add(_key(f, v))
                alts.append({"value": v, "source": src})
        fields[f] = {"value": chosen, "source": chosen_src, "alts": alts}
    # ז'אנרים: רק מה שמתאים לעץ (שם / שם חלופי / קטגוריה חיצונית שמופתה)
    categories: list[str] = []
    genres: list[str] = []
    for info in infos:
        for c in info.genres:
            categories.append(c)
            g = find_genre(session, c)
            if g is not None and display_name(g, "he") not in genres:
                genres.append(display_name(g, "he"))
    if genres:
        fields["genres"] = {"value": genres, "source": "map", "alts": []}
    covers, seen_c = [], set()
    for info in infos:
        for u in info.covers:
            if u not in seen_c:
                seen_c.add(u)
                covers.append({"url": u, "source": info.source})
    titles = [normalize_name(i.title) for i in infos if i.title]
    if len(titles) >= 2 and len(set(titles)) < len(titles):
        conf = "high"
    elif any(i.confidence >= 0.9 and i.title and i.authors and i.source != "ai" for i in infos):
        conf = "high"
    elif any(i.title and (i.source != "ai" or i.confidence >= 0.7) for i in infos):
        conf = "medium"
    else:
        conf = "low"
    return {"fields": fields, "covers": covers, "sources": {i.source: i.url for i in infos if i.url},
            "confidence": conf, "categories": list(dict.fromkeys(categories))[:12],
            "field_sources": {k: v for i in infos for k, v in i.sources.items()}}


def apply_lookup(item: ReviewItem, merged: dict, status: str = "ready") -> None:
    """כותבת לטיוטה את תוצאות החיפוש.

    שדות שנקראו מצילום עמוד (payload["page_fields"], core.page_scan) גוברים
    על הספקים – הם מה שמודפס בספר עצמו – והערך מהספק נשאר כחלופה.
    """
    page = item.payload.get("page_fields") or {}
    if page:
        fields = dict(merged.get("fields") or {})
        for f, pv in page.items():
            old = fields.get(f)
            alts = []
            if old and _key(f, old.get("value")) != _key(f, pv.get("value")):
                alts = [{"value": old["value"], "source": old.get("source")}, *old.get("alts", [])]
            fields[f] = {**pv, "alts": alts}
        merged = {**merged, "fields": fields}
        if page.get("title") and merged.get("confidence") in (None, "low"):
            merged["confidence"] = "medium"
    _update(item, status=status, **merged)


# ---------------------------------------------------------------- אישור

def _field(p: dict, name: str, edits: dict) -> Any:
    """ערך שדה לאישור: עריכה של המשתמש, אחרת הערך שנבחר בטיוטה."""
    if name in edits:
        return edits[name]
    return (p.get("fields", {}).get(name) or {}).get("value")


def _int(v: Any) -> int | None:
    """מספר שלם משדה טיוטה (ריק / לא מספר → None)."""
    try:
        return int(str(v).strip()) if v not in (None, "") else None
    except ValueError:
        return None


def approve_draft(session: Session, actor: User, item: ReviewItem, edits: dict | None = None,
                  paths=None, fetch=None) -> tuple[Book, str]:
    """יוצרת ספר מהטיוטה (או עותק נוסף לספר קיים) וסוגרת אותה.

    Args:
        edits: שדות שהמשתמש תיקן בטיוטה (אותם שמות כמו FIELDS), ועוד
            "cover_url" (עטיפה שנבחרה) ו-"as_copy" (לספר קיים: True = עותק נוסף).
        paths / fetch: לשמירת העטיפה (core.covers); None = בלי עטיפה.

    Returns:
        (book, outcome): outcome = "created" / "copy_added".

    Raises:
        ValueError: טיוטה סגורה, או בלי שם.
    """
    require(actor, "book.add")
    edits = edits or {}
    p = item.payload
    if item.status != "pending":
        raise ValueError("הטיוטה כבר טופלה")
    owner_ids = p.get("owners")
    owners = [session.get(User, i) for i in owner_ids] if owner_ids is not None else None
    owners = [u for u in owners if u is not None] if owners is not None else None
    copy_input = bk.CopyInput(owners=owners, **{f: _int(_field(p, f, edits)) for f in COPY_DRAFT_FIELDS})
    if p.get("existing_book_id") and (edits.get("as_copy", True)):
        book = session.get(Book, p["existing_book_id"])
        if book is None:
            raise ValueError("הספר הקיים כבר לא קיים")
        bk.add_copy(session, actor, book, copy_input)
        _update(item, status="approved", book_id=book.id)
        _close(item, "resolved")
        session.flush()
        return book, "copy_added"
    title = _field(p, "title", edits)
    if not title:
        raise ValueError("חסר שם ספר")
    # ספר עם אותו קוד שנוצר בינתיים (למשל מטיוטה קודמת עם אותו ברקוד)
    now_existing = existing_book(session, p.get("isbn13"), p.get("barcode"))
    if now_existing is not None:
        if not p.get("copy"):
            raise ValueError(f"ספר עם הקוד הזה כבר קיים: {now_existing.code} – אפשר להוסיף עותק")
        bk.add_copy(session, actor, now_existing, copy_input)
        _update(item, status="approved", book_id=now_existing.id)
        _close(item, "resolved")
        session.flush()
        return now_existing, "copy_added"
    known_genres = [g for g in (_field(p, "genres", edits) or []) if find_genre(session, g)]
    from homelib.core.page_scan import parse_editor
    from homelib.storage.models import Language

    def lang_code(name: str) -> str | None:
        """קוד שפה מהטיוטה, רק אם הוא קיים בטבלת השפות."""
        v = _field(p, name, edits)
        return v if v and len(v) <= 3 and session.get(Language, v) is not None else None

    fields = {"subtitle": _field(p, "subtitle", edits), "series": _field(p, "series", edits),
              "summary": _field(p, "summary", edits), "year": _int(_field(p, "year", edits)),
              "pages": _int(_field(p, "pages", edits)), "original_title": _field(p, "original_title", edits),
              "danacode": _field(p, "danacode", edits), "series_number": _field(p, "series_number", edits),
              "language_code": lang_code("language"), "original_language_code": lang_code("original_language")}
    editors = [e for e in (parse_editor(x) for x in _field(p, "editors", edits) or []) if e]
    book, _copy, outcome = bk.create_book(
        session, actor, title=title, authors=_field(p, "authors", edits) or [],
        translators=_field(p, "translators", edits) or [], editors=editors,
        publisher=_field(p, "publisher", edits) or None, genres=known_genres,
        barcode=p.get("barcode") if p.get("kind") == "barcode" else None, isbn=p.get("isbn13"),
        edition=_field(p, "edition", edits), on_duplicate="copy" if p.get("copy") else "error",
        copy=copy_input, **{k: v for k, v in fields.items() if v is not None})
    cover_url = edits.get("cover_url", (p.get("covers") or [{}])[0].get("url") if p.get("covers") else None)
    if cover_url and paths is not None:
        from homelib.core.covers import CoverError, set_cover_from_url
        try:
            set_cover_from_url(session, paths, book, cover_url, source="draft", fetch=fetch)
        except CoverError as e:
            _update(item, errors=[*p.get("errors", []), f"עטיפה: {e}"])
    _update(item, status="approved", book_id=book.id)
    _close(item, "resolved")
    session.flush()
    return book, ("copy_added" if outcome == "copy_added" else "created")


def skip_draft(session: Session, actor: User, item: ReviewItem) -> None:
    """דילוג על טיוטה (לא נוצר ספר)."""
    require(actor, "book.add")
    _update(item, status="skipped")
    _close(item, "skipped")
    session.flush()


def approve_all_high(session: Session, actor: User, job_id: int | None = None, paths=None, fetch=None) -> int:
    """אישור גורף של כל הטיוטות המוכנות בביטחון גבוה. מחזירה כמה ספרים נוצרו."""
    n = 0
    for item in open_drafts(session, job_id):
        p = item.payload
        if p.get("status") == "ready" and p.get("confidence") == "high" and not p.get("duplicate_of_draft"):
            try:
                with session.begin_nested():
                    approve_draft(session, actor, item, paths=paths, fetch=fetch)
                n += 1
            except (ValueError, bk.DuplicateBook):
                continue
    return n


def draft_dict(session: Session, item: ReviewItem) -> dict:
    """טיוטה לתשובת API (עם שם הספר הקיים, אם יש)."""
    p = dict(item.payload)
    if p.get("existing_book_id"):
        b = session.get(Book, p["existing_book_id"])
        p["existing"] = {"id": b.id, "code": b.code, "title": b.title, "copies": len(b.copies)} if b else None
    return {"id": item.id, "review_status": item.status, **p}


__all__ = ["FIELDS", "KIND", "approve_all_high", "approve_draft", "apply_lookup", "classify", "create_draft",
           "draft_dict", "existing_book", "merge", "open_drafts", "skip_draft"]
