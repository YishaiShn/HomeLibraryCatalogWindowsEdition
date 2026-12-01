"""מודול api.pages – נקודות הקצה של "צילום עמוד" (core.page_scan).

התמונות נשלחות כ-JSON עם base64 (כמו קבלות ועטיפות – בלי python-multipart).
כל קריאה עולה כסף (Claude), ולכן העלות נשמרת מיד אחרי הקריאה (commit) –
גם אם השלב שאחריה נכשל.

POST /api/books/{id}/page-scan          {images: [base64], copy_id?} – קריאה + השוואה לספר
POST /api/books/{id}/page-scan/apply    {values: {שדה: ערך}, copy_id?, evidence?} – שמירת מה שאושר
POST /api/drafts/{id}/page-scan         {images} – השדות שנקראו נכנסים לטיוטה
POST /api/page-scan/new-draft           {images, owners?} – ספר חדש מצילום (טיוטה)
"""

from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from homelib.api.deps import current_user, db, http_errors
from homelib.core import drafts as dr
from homelib.core import page_scan as ps
from homelib.core.table import book_detail
from homelib.core.users import require
from homelib.providers import ai as ai_mod
from homelib.providers.base import ProviderError
from homelib.providers.vision import PageImageError, PageResult
from homelib.storage.models import Book, ReviewItem, User

router = APIRouter(prefix="/api")


def _images(payload: dict) -> list[bytes]:
    """התמונות מהבקשה (רשימת base64; אפשר גם {"data": ...}). 400 אם לא תקין."""
    raw = payload.get("images") or []
    if not isinstance(raw, list) or not raw:
        raise HTTPException(400, "לא נבחרה תמונה")
    out = []
    for item in raw:
        data = item.get("data") if isinstance(item, dict) else item
        if isinstance(data, str) and data.startswith("data:"):
            data = data.split(",", 1)[-1]
        try:
            out.append(base64.b64decode(data or "", validate=True))
        except (binascii.Error, ValueError) as e:
            raise HTTPException(400, "תוכן התמונה לא תקין") from e
    return out


def _read(request: Request, s: Session, payload: dict, book: Book | None = None) -> PageResult:
    """קריאת התמונות עם AI; שגיאות → HTTP מתאים. העלות נשמרת מיד."""
    try:
        result = ps.read_pages(s, _images(payload), ps.known_of(book),
                               getattr(request.app.state, "page_reader", None))
    except HTTPException:
        raise
    except ai_mod.BudgetExceeded as e:
        raise HTTPException(402, str(e)) from e
    except ProviderError as e:
        raise HTTPException(503 if e.offline else 400, f"Claude: {e}") from e
    except (PageImageError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    s.commit()
    return result


def _book(s: Session, book_id: int) -> Book:
    """ספר לפי מזהה, או 404."""
    book = s.get(Book, book_id)
    if book is None:
        raise HTTPException(404, "הספר לא נמצא")
    return book


@router.post("/books/{book_id}/page-scan")
def book_page_scan(book_id: int, request: Request, payload: dict = Body(...), user: User = Depends(current_user),
                   s: Session = Depends(db)) -> dict:
    """קריאת עמוד לספר קיים: מה שנקרא + השוואה שדה-שדה (לא שומרת כלום בספר).

    Returns:
        {"result": PageResult, "rows", "copies", "copy_id", "cost_usd"}.
    """
    book = _book(s, book_id)
    try:
        require(user, "book.edit")
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    result = _read(request, s, payload, book)
    cmp = ps.compare(s, book, result, payload.get("copy_id"))
    return {"result": result.as_dict(), **cmp, "cost_usd": round(result.cost_usd, 4)}


@router.post("/books/{book_id}/page-scan/compare")
def book_page_compare(book_id: int, payload: dict = Body(...), user: User = Depends(current_user),
                      s: Session = Depends(db)) -> dict:
    """השוואה מחדש לעותק אחר (בלי קריאה נוספת ובלי עלות): {result, copy_id}."""
    book = _book(s, book_id)
    result = PageResult(**{k: v for k, v in (payload.get("result") or {}).items()
                           if k in PageResult.__dataclass_fields__})
    return ps.compare(s, book, result, payload.get("copy_id"))


@router.post("/books/{book_id}/page-scan/apply")
def book_page_apply(book_id: int, payload: dict = Body(...), user: User = Depends(current_user),
                    s: Session = Depends(db)) -> dict:
    """שמירת השדות שאושרו בספר ובעותק. מחזירה את הספר המעודכן ואת רשימת השדות."""
    book = _book(s, book_id)
    try:
        out = ps.apply(s, user, book, payload.get("values") or {}, payload.get("copy_id"), payload.get("evidence"))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    s.flush()
    return {**out, "book": book_detail(s, user, book_id)}


@router.post("/drafts/{draft_id}/page-scan")
def draft_page_scan(draft_id: int, request: Request, payload: dict = Body(...), user: User = Depends(current_user),
                    s: Session = Depends(db)) -> dict:
    """קריאת עמוד לטיוטה פתוחה: השדות נכנסים לטיוטה (מקור "צילום עמוד")."""
    item = s.get(ReviewItem, draft_id)
    if item is None or item.kind != dr.KIND or item.status != "pending":
        raise HTTPException(404, "הטיוטה לא נמצאה")
    try:
        require(user, "book.add")
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    result = _read(request, s, payload)
    if result.empty():
        raise HTTPException(422, result.notes or "לא נמצאו נתונים בעמוד – נסו תמונה חדה יותר")
    ps.apply_to_draft(item, result)
    s.flush()
    return dr.draft_dict(s, item)


@router.post("/page-scan/new-draft")
def new_draft(request: Request, payload: dict = Body(...), user: User = Depends(current_user),
              s: Session = Depends(db)) -> dict:
    """ספר חדש מצילום עמוד: טיוטה לפי ה-ISBN שבעמוד, או טיוטת "צילום" בלי קוד."""
    try:
        require(user, "book.add")
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    result = _read(request, s, payload)
    owners = payload.get("owners")
    if owners is not None:
        owners = [int(i) for i in owners if s.get(User, int(i)) is not None]
    try:
        item = ps.create_page_draft(s, user, result, owners)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    s.flush()
    return dr.draft_dict(s, item)
