"""מודול api.receipts – קבלות רכישה (תוכנית האב, סעיף 4.7).

נקודות קצה
----------
GET    /api/receipts?unlinked=1          הקבלות הגלויות לפרופיל (או רק שלא קושרו)
POST   /api/receipts                     העלאה: {filename, data (base64), receipt_date, store,
                                         total, currency, notes, shared}
PATCH  /api/receipts/{id}                עדכון פרטים (המוסיף או המנהל)
DELETE /api/receipts/{id}                מחיקה, כולל הקובץ (המוסיף או המנהל)
GET    /api/receipts/{id}/file           הקובץ לצפייה (עם אסימון; HTML במצב מוגן)
POST   /api/receipts/{id}/links          קישור לעותק {copy_id, amount}
DELETE /api/receipts/{id}/links/{copy}   ביטול קישור
GET    /api/copies/{id}/receipts         הקבלות של עותק

ההעלאה היא JSON עם תוכן הקובץ ב-base64 (ולא multipart), כדי לא להוסיף
תלות ב-python-multipart; קבלות הן קבצים קטנים, כך שזה לא מורגש.

צפייה: הממשק מושך את הקובץ עם האסימון ומציג אותו מתוך blob. קובץ HTML
נשלח עם Content-Security-Policy: sandbox – בלי סקריפטים, בלי טפסים ובלי
גישה לאפליקציה – כי קבלה מאתר חיצוני היא תוכן לא מהימן.
"""

from __future__ import annotations

import base64
import binascii
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from homelib.api.deps import current_user, db, http_errors
from homelib.core import receipts as rc
from homelib.storage.models import Copy, Receipt, User

router = APIRouter(prefix="/api")

#: סוג התוכן לכל סיומת, להצגה נכונה בדפדפן.
MEDIA = {".pdf": "application/pdf", ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
         ".gif": "image/gif", ".heic": "image/heic"}


def _receipt(s: Session, receipt_id: int) -> Receipt:
    """קבלה לפי מזהה, או 404."""
    r = s.get(Receipt, receipt_id)
    if r is None:
        raise HTTPException(404, "הקבלה לא נמצאה")
    return r


def _copy(s: Session, copy_id: int) -> Copy:
    """עותק לפי מזהה, או 404."""
    c = s.get(Copy, copy_id)
    if c is None:
        raise HTTPException(404, "העותק לא נמצא")
    return c


def _money(v: Any) -> Decimal | None:
    """סכום מהממשק (מספר / מחרוזת / ריק) ל-Decimal; ערך לא חוקי → 400."""
    if v is None or v == "":
        return None
    try:
        return Decimal(str(v)).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise HTTPException(400, f"סכום לא חוקי: {v}") from exc


def _day(v: Any) -> date | None:
    """תאריך YYYY-MM-DD מהממשק ל-date; ריק → None; לא חוקי → 400."""
    if not v:
        return None
    try:
        return date.fromisoformat(str(v))
    except ValueError as exc:
        raise HTTPException(400, f"תאריך לא חוקי: {v}") from exc


@router.get("/receipts")
def list_receipts(unlinked: bool = False, user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """הקבלות הגלויות לפרופיל, מהחדשה לישנה; unlinked=1 → רק שלא קושרו לעותק."""
    return [rc.receipt_dict(s, r) for r in rc.list_receipts(s, user, unlinked)]


@router.post("/receipts")
def upload(request: Request, payload: dict = Body(...), user: User = Depends(current_user),
           s: Session = Depends(db)) -> dict:
    """העלאת קבלה. אותו קובץ פעמיים → מוחזרת הקבלה הקיימת עם created=false."""
    try:
        data = base64.b64decode(payload.get("data", ""), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "תוכן הקובץ לא תקין") from exc
    try:
        r, created = rc.add_receipt(
            s, request.app.state.catalog.paths, user, payload.get("filename", ""), data,
            receipt_date=_day(payload.get("receipt_date")), store=payload.get("store"),
            total=_money(payload.get("total")), currency=payload.get("currency") or "ILS",
            notes=payload.get("notes"), shared=bool(payload.get("shared")))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {**rc.receipt_dict(s, r), "created": created}


@router.patch("/receipts/{receipt_id}")
def patch_receipt(receipt_id: int, payload: dict = Body(...), user: User = Depends(current_user),
                  s: Session = Depends(db)) -> dict:
    """עדכון תאריך, חנות, סכום, מטבע, הערות או שיתוף ("shared")."""
    r = _receipt(s, receipt_id)
    fields: dict[str, Any] = {}
    if "receipt_date" in payload:
        fields["receipt_date"] = _day(payload["receipt_date"])
    if "total" in payload:
        fields["total"] = _money(payload["total"])
    for key in ("store", "currency", "notes"):
        if key in payload:
            fields[key] = (payload[key] or None)
    if "shared" in payload:
        fields["shared_with_household"] = bool(payload["shared"])
    try:
        rc.update_receipt(s, user, r, **fields)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return rc.receipt_dict(s, r)


@router.delete("/receipts/{receipt_id}")
def delete_receipt(receipt_id: int, request: Request, user: User = Depends(current_user),
                   s: Session = Depends(db)) -> dict:
    """מחיקת קבלה והקובץ שלה."""
    try:
        rc.delete_receipt(s, request.app.state.catalog.paths, user, _receipt(s, receipt_id))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}


@router.get("/receipts/{receipt_id}/file")
def receipt_file(receipt_id: int, request: Request, user: User = Depends(current_user),
                 s: Session = Depends(db)) -> FileResponse:
    """קובץ הקבלה. HTML נשלח במצב מוגן (CSP sandbox), וכל קובץ עם nosniff."""
    r = _receipt(s, receipt_id)
    try:
        path = rc.file_path(request.app.state.catalog.paths, user, r)
    except FileNotFoundError as exc:
        raise HTTPException(404, "קובץ הקבלה חסר") from exc
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if r.kind == "html":
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src data: https:; style-src 'unsafe-inline'"
    return FileResponse(path, media_type=MEDIA.get(path.suffix.lower(), "application/octet-stream"), headers=headers)


@router.post("/receipts/{receipt_id}/links")
def link(receipt_id: int, payload: dict = Body(...), user: User = Depends(current_user),
         s: Session = Depends(db)) -> dict:
    """קישור קבלה לעותק עם סכום (אופציונלי). מחזיר את הקבלה, אילו שדות מולאו
    בעותק, ואזהרה (mismatch) כשסכום הקישורים שונה מסכום הקבלה."""
    r = _receipt(s, receipt_id)
    try:
        res = rc.link_copy(s, user, r, _copy(s, int(payload.get("copy_id", 0))), _money(payload.get("amount")))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {**rc.receipt_dict(s, r), "filled": res.filled}


@router.delete("/receipts/{receipt_id}/links/{copy_id}")
def unlink(receipt_id: int, copy_id: int, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """ביטול קישור קבלה↔עותק."""
    r = _receipt(s, receipt_id)
    try:
        rc.unlink_copy(s, user, r, _copy(s, copy_id))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return rc.receipt_dict(s, r)


@router.get("/copies/{copy_id}/receipts")
def copy_receipts(copy_id: int, user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """הקבלות של עותק (רק אלה שהפרופיל רשאי לראות)."""
    return [rc.receipt_dict(s, r) for r in rc.receipts_of_copy(s, user, _copy(s, copy_id))]
