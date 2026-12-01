"""מודול core.covers – עטיפות: הורדה, המרה לפורמט אחיד, תמונה ממוזערת וכפילויות (5.1).

כל עטיפה נשמרת:
- covers/<מזהה-ספר>-<12 תווים מטביעת אצבע>.jpg – JPEG, הצלע הארוכה עד 1600
  פיקסלים (תמונה קטנה יותר לא מוגדלת);
- thumbs/<אותו שם> – תמונה ממוזערת, הצלע הארוכה 300 פיקסלים (לגריד ולרשימות).
טביעת האצבע (SHA-256) מחושבת על התמונה אחרי ההמרה, כך שאותה עטיפה שהגיעה
משני ספקים בפורמטים שונים לא נשמרת פעמיים לאותו ספר.

מקורות:
- set_cover_from_url – הורדה מכתובת (ספק, או כתובת עטיפה שהגיעה עם קטלוג
  שהועבר מה-Mac). כתובת המקור נשמרת ב-covers.source_url.
- set_cover_from_bytes – קובץ שהמשתמש העלה או צילם; בלי source_url.

(מהדורת Windows: אין סנכרון עם Notion, והעטיפות לא נשלחות לשום מקום.)
- candidates – גלריית מועמדים לספר: מהספקים לפי ISBN, עם מקור.

Pillow נדרש להמרה (תלות של החבילה).
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.config import Paths
from homelib.storage.models import Book, Cover

MAX_SIDE = 1600
THUMB_SIDE = 300
MAX_BYTES = 15 * 1024 * 1024
MIN_SIDE = 60  # תמונה קטנה מזה היא כנראה "אין עטיפה" של הספק


class CoverError(Exception):
    """לא ניתן היה להוריד או להמיר את התמונה."""


def _download(url: str, fetch: Callable | None) -> bytes:
    """מורידה תמונה (עד 15MB). fetch(url, headers, timeout) → (status, body) – בבדיקות מדומה."""
    from homelib.providers.base import ProviderError, default_fetch

    try:
        status, body = (fetch or default_fetch)(url, {"Accept": "image/*"}, 20.0)
    except ProviderError as e:
        raise CoverError(str(e)) from e
    if status != 200 or not body:
        raise CoverError(f"ההורדה נכשלה (HTTP {status})")
    if len(body) > MAX_BYTES:
        raise CoverError("התמונה גדולה מדי")
    return body


def normalize_image(data: bytes) -> tuple[bytes, bytes, int, int]:
    """ממירה תמונה ל-JPEG אחיד + תמונה ממוזערת.

    Returns:
        (jpeg, thumb_jpeg, width, height).

    Raises:
        CoverError: לא תמונה, או קטנה מדי.
    """
    try:
        from PIL import Image, ImageOps
    except ImportError as e:  # pragma: no cover
        raise CoverError("חסרה הספרייה Pillow (uv pip install -e .)") from e
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.load()
    except Exception as e:  # noqa: BLE001
        raise CoverError("הקובץ אינו תמונה") from e
    if min(img.size) < MIN_SIDE:
        raise CoverError("התמונה קטנה מדי")
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
        img = bg
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88, optimize=True)
    th = img.copy()
    th.thumbnail((THUMB_SIDE, THUMB_SIDE))
    tout = io.BytesIO()
    th.save(tout, "JPEG", quality=82, optimize=True)
    return out.getvalue(), tout.getvalue(), img.width, img.height


def _save(session: Session, paths: Paths, book: Book, data: bytes, source: str | None,
          source_url: str | None, make_main: bool) -> Cover:
    """ממירה, שומרת קבצים ורשומה (או מחזירה עטיפה זהה קיימת), וקובעת כעטיפה הראשית."""
    jpeg, thumb, w, h = normalize_image(data)
    digest = hashlib.sha256(jpeg).hexdigest()
    cover = session.scalars(select(Cover).where(Cover.book_id == book.id, Cover.sha256 == digest)).first()
    if cover is None:
        name = f"{book.code}-{digest[:12]}.jpg"
        (paths.covers / name).write_bytes(jpeg)
        (paths.thumbs / name).write_bytes(thumb)
        cover = Cover(book_id=book.id, file_path=f"covers/{name}", thumb_path=f"thumbs/{name}", source=source,
                      source_url=source_url, width=w, height=h, sha256=digest)
        session.add(cover)
        session.flush()
    elif source_url and not cover.source_url:
        cover.source_url = source_url
    if make_main:
        book.cover_id = cover.id
    from homelib.core.books import mark_changed
    mark_changed(session, book)
    session.flush()
    return cover


def set_cover_from_url(session: Session, paths: Paths, book: Book, url: str, source: str | None = None,
                       make_main: bool = True, fetch: Callable | None = None) -> Cover:
    """מורידה עטיפה מכתובת ושומרת אותה לספר (ראו תיעוד המודול)."""
    return _save(session, paths, book, _download(url, fetch), source, url, make_main)


def set_cover_from_bytes(session: Session, paths: Paths, book: Book, data: bytes, make_main: bool = True) -> Cover:
    """עטיפה מקובץ שהמשתמש העלה / צילם."""
    if len(data) > MAX_BYTES:
        raise CoverError("התמונה גדולה מדי")
    return _save(session, paths, book, data, "upload", None, make_main)


def candidates(session: Session, book: Book, providers=None) -> list[dict]:
    """מועמדים לעטיפה: מהספקים (לפי ISBN) ועטיפות שכבר שמורות לספר.

    Returns:
        [{"url", "source", "saved": bool, "cover_id"?}] – שמורות קודם.
    """
    out = [{"url": f"/api/covers/{c.id}/file", "source": c.source or "", "saved": True, "cover_id": c.id,
            "main": c.id == book.cover_id, "width": c.width, "height": c.height}
           for c in session.scalars(select(Cover).where(Cover.book_id == book.id).order_by(Cover.id))]
    if book.isbn13:
        from homelib.providers.registry import lookup_free
        infos, _errors, _off = lookup_free(session, book.isbn13, providers)
        seen = {c.get("url") for c in out}
        for info in infos:
            for u in info.covers:
                if u not in seen:
                    seen.add(u)
                    out.append({"url": u, "source": info.source, "saved": False})
    return out


def file_of(paths: Paths, rel: str) -> Path:
    """נתיב מלא לקובץ עטיפה, רק בתוך תיקיית הנתונים."""
    p = (paths.root / rel).resolve()
    if paths.root.resolve() not in p.parents:
        raise CoverError("נתיב לא חוקי")
    return p
