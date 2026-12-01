"""מודול api.books – ספרים, עותקים, נתונים אישיים וקריאות.

נקודות קצה
----------
GET    /api/books                    כל הספרים כשורות טבלה (core.table.book_rows)
GET    /api/books/{id}               ספר אחד עם כל הפרטים וצירי הדפדוף
POST   /api/books                    הוספת ספר (409 על כפילות או שם עמום)
PATCH  /api/books/{id}               עריכת שדות, מזהים, אנשים, הוצאה וז'אנרים
DELETE /api/books/{id}               מחיקת ספר (מנהל)
PUT    /api/books/{id}/personal      סטטוס / דירוג / הערות / משאלה של הפרופיל
POST   /api/books/{id}/readings      קריאה חדשה
PATCH  /api/readings/{id}            עדכון תאריכים או הערות של קריאה
DELETE /api/readings/{id}            מחיקת קריאה
PUT    /api/copies/{id}/owners       קביעת בעלי עותק (רשימה ריקה = משותף)
PATCH  /api/copies/{id}               פרטי עותק: הדפסה, שנת הדפסה, מחזיק, מצב, הערות
GET    /api/books/{id}/cover         קובץ העטיפה (404 אם אין)
GET    /api/publisher-icons/{file}   אייקון של הוצאה

כללי עריכה (PATCH)
------------------
שדות פשוטים: title, subtitle, original_title, year, pages, actual_pages,
language_code, original_language_code, danacode, format, series,
series_number, summary.
מזהים: barcode, isbn, edition – יחד, דרך update_keys (409 אם מתנגש בספר אחר).
אנשים: authors / translators / editors – רשימה לפי הסדר; כל פריט הוא
מחרוזת (שם) או {"code": "A-0012", "name": "..."} כשנבחר מההשלמה.
publisher: מחרוזת, {"code": ...} או null. genres: רשימת שמות, הראשון ראשי.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.api.deps import current_user, db, http_errors, require_action
from homelib.core import books as bk
from homelib.core import entities as ent
from homelib.core.personal import add_reading, set_personal
from homelib.core.table import book_detail, book_rows
from homelib.storage.models import Book, Copy, Cover, Reading, User

router = APIRouter(prefix="/api")

SIMPLE_FIELDS = {"title", "subtitle", "original_title", "year", "pages", "actual_pages", "language_code",
                 "original_language_code", "danacode", "format", "series", "series_number", "summary"}
KEY_FIELDS = {"barcode", "isbn", "edition"}


def _get_book(s: Session, book_id: int) -> Book:
    """מחזירה ספר לפי מזהה, או שגיאת 404."""
    book = s.get(Book, book_id)
    if book is None:
        raise HTTPException(404, "הספר לא נמצא")
    return book


def _person_ref(s: Session, kind: str, item: Any):
    """הופכת פריט מהממשק (שם, או {"code", "name"}) ל-EntityRef או למחרוזת.

    {"code"} בלי name → השם הראשי של הישות; עם name שאינו קיים אצלה → נוסף
    כשם נוסף ("שם נוסף של..."). {"name", "role"} בלי code (עורך שהוקלד עם
    תפקיד) → EditorInput; השרת מוצא או יוצר את הישות כמו למחרוזת.
    """
    if isinstance(item, str):
        return item
    if not item.get("code"):
        # שם שהוקלד (בלי בחירה מההשלמה) ועם תפקיד – רלוונטי לעורכים
        if kind == "editor" and item.get("role"):
            return bk.EditorInput(item.get("name", ""), item["role"])
        return item.get("name", "")
    k = ent.kind_of(kind)
    entity = s.scalars(select(k.model).where(k.model.code == item.get("code"))).first()
    if entity is None:
        raise HTTPException(400, f"{item.get('code')} לא נמצא")
    name_text = item.get("name")
    if name_text:
        name = next((n for n in entity.names if n.name == name_text), None) or \
            ent.add_name(s, None, k, entity, name_text)
    else:
        name = next((n for n in entity.names if n.is_primary), entity.names[0])
    return bk.EntityRef(entity, name, item.get("role"))


def _check_isbn(payload: dict) -> None:
    """ISBN שהוקלד ואינו תקין (אורך / ספרת ביקורת) → 400 עם הסבר, במקום שייעלם בשקט."""
    raw = payload.get("isbn")
    if raw and str(raw).strip() and bk.normalize_keys(None, str(raw), None)["isbn13"] is None:
        raise HTTPException(400, f"ISBN לא תקין: {raw} (בדקו את הספרות – ספרת הביקורת לא מתאימה)")


@router.get("/books")
def list_books(user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """כל הספרים כשורות לטבלה, עם הנתונים האישיים של הפרופיל הפעיל."""
    return book_rows(s, user)


@router.get("/books/{book_id}")
def get_book(book_id: int, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """ספר אחד לתצוגת ספר בודד, כולל הקריאות וצירי הדפדוף."""
    detail = book_detail(s, user, book_id)
    if detail is None:
        raise HTTPException(404, "הספר לא נמצא")
    return detail


@router.post("/books")
def create_book(payload: dict = Body(...), user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """הוספת ספר. גוף: title (חובה), authors, translators, editors, publisher,
    genres, barcode, isbn, edition, on_duplicate ("error"/"open"/"copy") ושדות פשוטים.

    Returns:
        {"id", "code", "outcome"}.
    """
    _check_isbn(payload)
    try:
        book, _copy, outcome = bk.create_book(
            s, user, title=payload.get("title", ""),
            authors=[_person_ref(s, "author", a) for a in payload.get("authors", [])],
            translators=[_person_ref(s, "translator", a) for a in payload.get("translators", [])],
            editors=[_person_ref(s, "editor", a) for a in payload.get("editors", [])],
            publisher=_person_ref(s, "publisher", payload["publisher"]) if payload.get("publisher") else None,
            genres=payload.get("genres", []), barcode=payload.get("barcode"), isbn=payload.get("isbn"),
            edition=payload.get("edition"), on_duplicate=payload.get("on_duplicate", "error"),
            **{k: v for k, v in payload.items() if k in SIMPLE_FIELDS - {"title"}})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - ממופה לשגיאת HTTP
        raise http_errors(exc) from exc
    return {"id": book.id, "code": book.code, "outcome": outcome}


@router.patch("/books/{book_id}")
def patch_book(book_id: int, payload: dict = Body(...), user: User = Depends(current_user),
               s: Session = Depends(db)) -> dict:
    """עריכת ספר (ראו "כללי עריכה" בתיעוד המודול). מחזירה את הספר המעודכן."""
    book = _get_book(s, book_id)
    _check_isbn(payload)
    try:
        simple = {k: v for k, v in payload.items() if k in SIMPLE_FIELDS}
        if simple:
            bk.update_fields(s, user, book, **simple)
        if KEY_FIELDS & payload.keys():
            bk.update_keys(s, user, book,
                           barcode=payload.get("barcode", book.barcode),
                           isbn=payload.get("isbn", book.isbn13),
                           edition=payload.get("edition", book.edition))
        for kind, key in (("author", "authors"), ("translator", "translators"), ("editor", "editors")):
            if key in payload:
                bk.set_people(s, user, book, kind, [_person_ref(s, kind, x) for x in payload[key]])
        if "publisher" in payload:
            p = payload["publisher"]
            bk.set_publisher(s, user, book, _person_ref(s, "publisher", p) if p else None)
        if "genres" in payload:
            require_action(user, "book.edit")
            bk.set_genres(s, user, book, payload["genres"])
            bk.refresh_search_index(s, book)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    s.flush()
    return book_detail(s, user, book_id)


@router.delete("/books/{book_id}")
def delete_book(book_id: int, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """מחיקת ספר וכל העותקים והנתונים שלו (מנהל בלבד)."""
    try:
        bk.delete_book(s, user, _get_book(s, book_id))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}


@router.put("/books/{book_id}/personal")
def put_personal(book_id: int, payload: dict = Body(...), user: User = Depends(current_user),
                 s: Session = Depends(db)) -> dict:
    """שומרת סטטוס / דירוג / הערות / משאלה של הפרופיל הפעיל. רק השדות שנשלחו משתנים."""
    book = _get_book(s, book_id)
    allowed = {k: payload[k] for k in ("status", "rating", "notes", "wishlist") if k in payload}
    try:
        set_personal(s, user, book, **allowed)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}


def _date(v: Any) -> date | None:
    """"YYYY-MM-DD" → date; ריק → None; ערך לא תקין → 400."""
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError as exc:
        raise HTTPException(400, f"תאריך לא תקין: {v}") from exc


@router.post("/books/{book_id}/readings")
def post_reading(book_id: int, payload: dict = Body(...), user: User = Depends(current_user),
                 s: Session = Depends(db)) -> dict:
    """קריאה חדשה של הפרופיל: {start_date, finish_date?, notes?}."""
    book = _get_book(s, book_id)
    try:
        r = add_reading(s, user, book, _date(payload.get("start_date")), _date(payload.get("finish_date")),
                        payload.get("notes"))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"id": r.id}


def _own_reading(s: Session, user: User, reading_id: int) -> Reading:
    """מחזירה קריאה של הפרופיל הפעיל, או 404 (גם לקריאה של פרופיל אחר)."""
    r = s.get(Reading, reading_id)
    if r is None or r.user_id != user.id:
        raise HTTPException(404, "הקריאה לא נמצאה")
    return r


@router.patch("/readings/{reading_id}")
def patch_reading(reading_id: int, payload: dict = Body(...), user: User = Depends(current_user),
                  s: Session = Depends(db)) -> dict:
    """עדכון קריאה: start_date / finish_date / notes. סיום לפני התחלה → 400."""
    r = _own_reading(s, user, reading_id)
    start = _date(payload["start_date"]) if "start_date" in payload else r.start_date
    finish = _date(payload["finish_date"]) if "finish_date" in payload else r.finish_date
    if start and finish and finish < start:
        raise HTTPException(400, "תאריך הסיום לפני תאריך ההתחלה")
    r.start_date, r.finish_date = start, finish
    if "notes" in payload:
        r.notes = payload["notes"]
    return {"ok": True}


@router.delete("/readings/{reading_id}")
def delete_reading(reading_id: int, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """מחיקת קריאה של הפרופיל הפעיל."""
    s.delete(_own_reading(s, user, reading_id))
    return {"ok": True}


@router.put("/copies/{copy_id}/owners")
def put_owners(copy_id: int, payload: dict = Body(...), user: User = Depends(current_user),
               s: Session = Depends(db)) -> dict:
    """קביעת בעלי עותק: {"user_ids": [1, 2]}; רשימה ריקה = משותף לכל הבית."""
    copy = s.get(Copy, copy_id)
    if copy is None:
        raise HTTPException(404, "העותק לא נמצא")
    owners = [s.get(User, i) for i in payload.get("user_ids", [])]
    if any(o is None for o in owners):
        raise HTTPException(400, "פרופיל לא קיים")
    try:
        bk.set_owners(s, user, copy, owners)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}


@router.patch("/copies/{copy_id}")
def patch_copy(copy_id: int, payload: dict = Body(...), user: User = Depends(current_user),
               s: Session = Depends(db)) -> dict:
    """עריכת פרטי עותק: printing_number, print_year, holding, condition, notes (ריק = ניקוי)."""
    from homelib.core.page_scan import update_copy

    copy = s.get(Copy, copy_id)
    if copy is None:
        raise HTTPException(404, "העותק לא נמצא")
    values = {}
    for k, v in payload.items():
        if k in ("printing_number", "print_year"):
            try:
                values[k] = int(v) if v not in (None, "") else None
            except (TypeError, ValueError) as e:
                raise HTTPException(400, f"לא מספר: {v}") from e
        else:
            values[k] = (str(v).strip() or None) if v is not None else None
    if values.get("print_year") is not None and not 1450 <= values["print_year"] <= 2100:
        raise HTTPException(400, "שנת הדפסה לא סבירה")
    try:
        update_copy(s, user, copy, **values)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"id": copy.id, "printing_number": copy.printing_number, "print_year": copy.print_year,
            "holding": copy.holding, "condition": copy.condition, "notes": copy.notes}


def _safe_file(root: Path, rel: str) -> Path:
    """מחזירה קובץ בתוך root בלבד (מונע ../ שמוביל מחוץ לתיקיית הנתונים)."""
    path = (root / rel).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "הקובץ לא נמצא")
    return path


@router.get("/books/{book_id}/cover")
def get_cover(book_id: int, request: Request, s: Session = Depends(db)) -> FileResponse:
    """קובץ העטיפה הראשית של הספר מתוך covers/ (404 אם אין עטיפה מקומית)."""
    book = _get_book(s, book_id)
    cover = s.get(Cover, book.cover_id) if book.cover_id else None
    if cover is None:
        raise HTTPException(404, "אין עטיפה")
    return FileResponse(_safe_file(request.app.state.catalog.paths.root, cover.file_path))


@router.get("/publisher-icons/{name}")
def publisher_icon(name: str, request: Request) -> FileResponse:
    """אייקון של הוצאה מתוך publisher_icons/."""
    paths = request.app.state.catalog.paths
    return FileResponse(_safe_file(paths.publisher_icons, name))
