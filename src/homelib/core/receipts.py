"""מודול core.receipts – קבלות רכישה (תוכנית האב, סעיף 4.7).

קבלה היא קובץ (PDF, HTML או תמונה) על כמה שולם עבור ספרים. המודול:
- שומר את הקובץ בתיקיית receipts/ (תת-תיקייה לכל שנה) עם טביעת אצבע
  SHA-256 – אותה קבלה לא נשמרת פעמיים (מוחזרת הקבלה הקיימת);
- מקשר קבלה לעותקים (copy_receipts) עם הסכום ששולם עבור כל עותק – קבלה
  אחת לכמה עותקים, וכמה קבלות לעותק;
- ממלא בעותק תאריך ומחיר רכישה כשהם ריקים (לא דורס ערך קיים);
- מזהיר כשסכום הקישורים שונה מהסכום הכולל בקבלה;
- שומר על פרטיות: קבלה גלויה למנהל ולמי שהוסיף אותה, אלא אם סומנה
  "משותפת לכל הבית".

כל הפונקציות מקבלות Session פתוח ולא מבצעות commit.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.config import Paths
from homelib.core.users import PermissionDenied, require
from homelib.storage.models import Book, Copy, CopyReceipt, Receipt, User

#: סיומות קבצים מותרות, ולאיזה סוג קבלה כל אחת שייכת.
KINDS = {".pdf": "pdf", ".html": "html", ".htm": "html", ".png": "image", ".jpg": "image", ".jpeg": "image",
         ".webp": "image", ".gif": "image", ".heic": "image"}

#: גודל מקסימלי לקובץ קבלה (25MB) – קבלות הן קבצים קטנים; מונע העלאה בטעות של קובץ ענק.
MAX_BYTES = 25 * 1024 * 1024


@dataclass
class LinkResult:
    """תוצאת קישור קבלה לעותק.

    Attributes:
        filled: אילו שדות בעותק מולאו מהקבלה ("purchase_date", "purchase_price").
        mismatch: ההפרש (סכום הקבלה פחות סכום הקישורים), או None כשאין
            הפרש או כשחסר סכום כולל / סכום לאחד הקישורים.
    """

    filled: list[str]
    mismatch: Decimal | None


def kind_of_file(filename: str) -> str:
    """מחזירה את סוג הקבלה (pdf / html / image) לפי סיומת הקובץ.

    Raises:
        ValueError: סיומת שאינה נתמכת.
    """
    kind = KINDS.get(Path(filename).suffix.lower())
    if kind is None:
        raise ValueError("סוג קובץ לא נתמך – רק PDF, HTML או תמונה")
    return kind


def _safe_name(filename: str) -> str:
    """שם קובץ בטוח לשמירה: בלי תיקיות, בלי תווים בעייתיים, עד 80 תווים (עברית נשמרת)."""
    stem, suffix = Path(Path(filename).name).stem, Path(filename).suffix.lower()
    stem = re.sub(r"[^\w\-. ]+", "_", stem).strip(" ._") or "receipt"
    return f"{stem[:80]}{suffix}"


def can_see(actor: User, receipt: Receipt) -> bool:
    """האם הפרופיל רשאי לראות את הקבלה: מנהל, מי שהוסיף, או קבלה משותפת לכל הבית."""
    return actor.role == "admin" or receipt.added_by == actor.id or bool(receipt.shared_with_household)


def _require_see(actor: User, receipt: Receipt) -> None:
    """זורקת PermissionDenied אם הקבלה אינה גלויה לפרופיל."""
    if not can_see(actor, receipt):
        raise PermissionDenied("הקבלה פרטית")


def _require_own(actor: User, receipt: Receipt) -> None:
    """עריכה ומחיקה של קבלה: רק המנהל או מי שהוסיף אותה."""
    if not (actor.role == "admin" or receipt.added_by == actor.id):
        raise PermissionDenied("רק מי שהוסיף את הקבלה (או המנהל) יכול לשנות אותה")


def add_receipt(session: Session, paths: Paths, actor: User, filename: str, data: bytes, *,
                receipt_date: date | None = None, store: str | None = None, total: Decimal | None = None,
                currency: str | None = "ILS", notes: str | None = None,
                shared: bool = False) -> tuple[Receipt, bool]:
    """שומרת קובץ קבלה ויוצרת רשומה.

    הקובץ נשמר ב-receipts/<שנה>/<12 תווים מטביעת האצבע>-<שם>. אם קובץ זהה
    (אותה טביעת אצבע) כבר קיים – לא נשמר שוב, ומוחזרת הקבלה הקיימת.

    Args:
        session: חיבור פתוח למסד.
        paths: נתיבי תיקיית הנתונים (בשביל receipts/).
        actor: מי שמוסיף (צריך receipt.add); הקבלה גלויה לו ולמנהל.
        filename: שם הקובץ המקורי (קובע את הסוג לפי הסיומת).
        data: תוכן הקובץ.
        receipt_date / store / total / currency / notes: פרטי הקבלה (אופציונליים).
        shared: True = גלויה לכל בני הבית.

    Returns:
        (receipt, created): created=False כשהקובץ כבר היה קיים.

    Raises:
        ValueError: קובץ ריק, גדול מדי או מסוג לא נתמך.
        PermissionDenied: אין הרשאה, או שהקבלה הקיימת פרטית של מישהו אחר.
    """
    require(actor, "receipt.add")
    kind = kind_of_file(filename)
    if not data:
        raise ValueError("הקובץ ריק")
    if len(data) > MAX_BYTES:
        raise ValueError("הקובץ גדול מדי (עד 25MB)")
    digest = hashlib.sha256(data).hexdigest()
    existing = session.scalars(select(Receipt).where(Receipt.sha256 == digest)).first()
    if existing is not None:
        _require_see(actor, existing)
        return existing, False
    year = (receipt_date or date.today()).year
    rel = Path("receipts") / str(year) / f"{digest[:12]}-{_safe_name(filename)}"
    target = paths.root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    receipt = Receipt(file_path=rel.as_posix(), kind=kind, original_name=Path(filename).name, sha256=digest,
                      receipt_date=receipt_date, store=(store or "").strip() or None, total=total,
                      currency=(currency or None), notes=notes, added_by=actor.id, shared_with_household=shared)
    session.add(receipt)
    session.flush()
    return receipt, True


def update_receipt(session: Session, actor: User, receipt: Receipt, **fields: Any) -> None:
    """מעדכנת פרטי קבלה: receipt_date, store, total, currency, notes, shared_with_household.

    Raises:
        PermissionDenied: לא המנהל ולא מי שהוסיף.
        ValueError: שדה לא מוכר.
    """
    _require_own(actor, receipt)
    allowed = {"receipt_date", "store", "total", "currency", "notes", "shared_with_household"}
    for key, value in fields.items():
        if key not in allowed:
            raise ValueError(f"שדה לא מוכר: {key}")
        setattr(receipt, key, value)
    session.flush()


def delete_receipt(session: Session, paths: Paths, actor: User, receipt: Receipt) -> None:
    """מוחקת קבלה, את הקישורים שלה ואת הקובץ. תאריך ומחיר שכבר מולאו בעותקים נשארים.

    Raises:
        PermissionDenied: לא המנהל ולא מי שהוסיף.
    """
    _require_own(actor, receipt)
    path = (paths.root / receipt.file_path).resolve()
    session.delete(receipt)
    session.flush()
    if paths.root.resolve() in path.parents and path.is_file():
        path.unlink()


def file_path(paths: Paths, actor: User, receipt: Receipt) -> Path:
    """הנתיב המלא של קובץ הקבלה (לצפייה), אחרי בדיקת הרשאה ושהקובץ בתוך תיקיית הנתונים.

    Raises:
        PermissionDenied: הקבלה פרטית.
        FileNotFoundError: הקובץ חסר או מחוץ לתיקיית הנתונים.
    """
    _require_see(actor, receipt)
    path = (paths.root / receipt.file_path).resolve()
    if paths.root.resolve() not in path.parents or not path.is_file():
        raise FileNotFoundError(receipt.file_path)
    return path


def _links(session: Session, receipt: Receipt) -> list[CopyReceipt]:
    """כל הקישורים של קבלה לעותקים."""
    return list(session.scalars(select(CopyReceipt).where(CopyReceipt.receipt_id == receipt.id)))


def mismatch(session: Session, receipt: Receipt) -> Decimal | None:
    """ההפרש בין הסכום הכולל בקבלה לסכום הקישורים.

    Returns:
        total − Σ amount, כשיש סכום כולל, יש לפחות קישור אחד ולכל הקישורים
        יש סכום, וההפרש אינו 0. אחרת None (אין מה להזהיר).
    """
    links = _links(session, receipt)
    if receipt.total is None or not links or any(l.amount is None for l in links):
        return None
    diff = Decimal(receipt.total) - sum((Decimal(l.amount) for l in links), Decimal(0))
    return diff if diff != 0 else None


def link_copy(session: Session, actor: User, receipt: Receipt, copy: Copy,
              amount: Decimal | None = None) -> LinkResult:
    """מקשרת קבלה לעותק (או מעדכנת את הסכום אם כבר מקושרת).

    בעותק מתמלאים תאריך הרכישה (מתאריך הקבלה) ומחיר הרכישה (מהסכום, ואם לא
    נשלח סכום וזה העותק היחיד בקבלה – מהסכום הכולל) רק כשהם ריקים.

    Raises:
        PermissionDenied: אין copy.edit, או שהקבלה פרטית.
    """
    require(actor, "copy.edit")
    _require_see(actor, receipt)
    link = session.get(CopyReceipt, (copy.id, receipt.id))
    if link is None:
        link = CopyReceipt(copy_id=copy.id, receipt_id=receipt.id, amount=amount)
        session.add(link)
    else:
        link.amount = amount
    session.flush()
    filled: list[str] = []
    if copy.purchase_date is None and receipt.receipt_date is not None:
        copy.purchase_date = receipt.receipt_date
        filled.append("purchase_date")
    price = amount
    if price is None and receipt.total is not None and len(_links(session, receipt)) == 1:
        price = receipt.total
    if copy.purchase_price is None and price is not None:
        copy.purchase_price = price
        copy.currency = copy.currency or receipt.currency
        filled.append("purchase_price")
    session.flush()
    return LinkResult(filled, mismatch(session, receipt))


def unlink_copy(session: Session, actor: User, receipt: Receipt, copy: Copy) -> None:
    """מבטלת קישור קבלה↔עותק. פרטי הרכישה שמולאו בעותק נשארים."""
    require(actor, "copy.edit")
    _require_see(actor, receipt)
    link = session.get(CopyReceipt, (copy.id, receipt.id))
    if link is not None:
        session.delete(link)
        session.flush()


def _as_float(v: Decimal | None) -> float | None:
    """Decimal → float ל-JSON (None נשאר None)."""
    return None if v is None else float(v)


def receipt_dict(session: Session, receipt: Receipt) -> dict:
    """קבלה כמילון לתשובת API: פרטים, מי הוסיף, הקישורים (עותק, ספר, סכום) וההפרש."""
    links = []
    for l in _links(session, receipt):
        c = session.get(Copy, l.copy_id)
        b = session.get(Book, c.book_id) if c else None
        links.append({"copy_id": l.copy_id, "copy_code": c.code if c else None, "book_id": b.id if b else None,
                      "title": b.title if b else None, "amount": _as_float(l.amount)})
    adder = session.get(User, receipt.added_by) if receipt.added_by else None
    diff = mismatch(session, receipt)
    return {"id": receipt.id, "kind": receipt.kind, "original_name": receipt.original_name,
            "receipt_date": receipt.receipt_date.isoformat() if receipt.receipt_date else None,
            "store": receipt.store, "total": _as_float(receipt.total), "currency": receipt.currency,
            "notes": receipt.notes, "added_by": receipt.added_by, "added_by_name": adder.name if adder else None,
            "shared": bool(receipt.shared_with_household), "links": links, "mismatch": _as_float(diff)}


def list_receipts(session: Session, actor: User, unlinked_only: bool = False) -> list[Receipt]:
    """הקבלות שהפרופיל רשאי לראות, מהחדשה לישנה (לפי תאריך הקבלה ואז מזהה).

    Args:
        unlinked_only: רק קבלות שלא קושרו לאף עותק ("קבלות שלא קושרו").
    """
    q = select(Receipt).order_by(Receipt.receipt_date.desc().nulls_last(), Receipt.id.desc())
    if unlinked_only:
        linked = select(CopyReceipt.receipt_id).distinct()
        q = q.where(Receipt.id.not_in(linked))
    return [r for r in session.scalars(q) if can_see(actor, r)]


def receipts_of_copy(session: Session, actor: User, copy: Copy) -> list[Receipt]:
    """הקבלות של עותק שהפרופיל רשאי לראות."""
    ids = session.scalars(select(CopyReceipt.receipt_id).where(CopyReceipt.copy_id == copy.id))
    return [r for r in (session.get(Receipt, i) for i in ids) if r is not None and can_see(actor, r)]


def count_unlinked(session: Session, actor: User) -> int:
    """כמה קבלות גלויות לפרופיל עדיין לא קושרו לעותק (למונה בסרגל)."""
    return len(list_receipts(session, actor, unlinked_only=True))


__all__ = ["KINDS", "LinkResult", "add_receipt", "can_see", "count_unlinked", "delete_receipt", "file_path",
           "kind_of_file", "link_copy", "list_receipts", "mismatch", "receipt_dict", "receipts_of_copy",
           "unlink_copy", "update_receipt"]
