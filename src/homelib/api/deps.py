"""מודול api.deps – תלויות משותפות לנקודות הקצה: Session, פרופיל פעיל והרשאות.

תפקיד המודול
------------
כל בקשה ל-API מקבלת Session משלה למסד (נסגר בסוף הבקשה), ומזהה את הפרופיל
הפעיל לפי אסימון (token) שהממשק קיבל בכניסה. האסימונים נשמרים בזיכרון
בלבד: האפליקציה מקומית ומאזינה רק ל-127.0.0.1, ובכל הפעלה בוחרים פרופיל
מחדש (תוכנית האב, סעיף 4.4).

שימוש בנקודת קצה:
    def handler(s: Session = Depends(db), user: User = Depends(current_user)): ...
"""

from __future__ import annotations

import secrets
from typing import Iterator

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from homelib.core.users import PermissionDenied, can
from homelib.storage.models import User

_TOKENS: dict[str, int] = {}


def issue_token(user: User) -> str:
    """יוצרת אסימון אקראי לפרופיל שנכנס, ושומרת את המיפוי אסימון → פרופיל."""
    token = secrets.token_urlsafe(24)
    _TOKENS[token] = user.id
    return token


def revoke_token(token: str) -> None:
    """מבטלת אסימון (יציאה / החלפת פרופיל)."""
    _TOKENS.pop(token, None)


def db(request: Request) -> Iterator[Session]:
    """פותחת Session לבקשה ומבצעת commit בסופה אם לא הייתה שגיאה.

    שגיאה כלשהי במהלך הבקשה → rollback, כך שבקשה שנכשלה לא משאירה שינוי
    חלקי במסד.
    """
    session = request.app.state.catalog.sessions()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _token_from(request: Request) -> str | None:
    """מוציאה את האסימון מהכותרת Authorization: Bearer <token>."""
    auth = request.headers.get("authorization", "")
    return auth[7:] if auth.lower().startswith("bearer ") else None


def current_user(request: Request, s: Session = Depends(db)) -> User:
    """מחזירה את הפרופיל הפעיל של הבקשה.

    Raises:
        HTTPException 401: אין אסימון, הוא לא מוכר, או שהפרופיל הושבת.
    """
    token = _token_from(request)
    user_id = _TOKENS.get(token or "")
    user = s.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        raise HTTPException(401, "צריך לבחור פרופיל")
    return user


def require_action(user: User, action: str) -> None:
    """כמו core.users.require, אבל מחזירה שגיאת HTTP 403 עם הסבר בעברית."""
    if not can(user, action):
        raise HTTPException(403, f"אין הרשאה לפעולה הזו ({action})")


def http_errors(exc: Exception) -> HTTPException:
    """ממירה חריגות של הליבה לשגיאות HTTP מתאימות (403 / 409 / 400)."""
    from homelib.core.books import DuplicateBook, KeyConflict
    from homelib.core.entities import AmbiguousName, EntityInUse
    if isinstance(exc, PermissionDenied):
        return HTTPException(403, str(exc))
    if isinstance(exc, AmbiguousName):
        return HTTPException(409, {"error": "ambiguous", "kind": exc.kind, "name": exc.name,
                                   "candidates": [{"code": c.code} for c in exc.candidates]})
    if isinstance(exc, KeyConflict):
        return HTTPException(409, {"error": "key_conflict", "other": exc.other.code, "other_id": exc.other.id})
    if isinstance(exc, DuplicateBook):
        return HTTPException(409, {"error": "duplicate", "existing": [b.id for b in exc.existing]})
    if isinstance(exc, EntityInUse):
        return HTTPException(409, str(exc))
    return HTTPException(400, str(exc))
