"""מודול api.keys – מסך "מפתחות API": הזנה, בדיקה ומחיקה של מפתחות מתוך האפליקציה.

המפתחות נשמרים רק במנהל האישורים של Windows (core.secrets). אף נקודת קצה לא מחזירה מפתח –
רק אם הוא מוגדר, מאיפה הוא נקרא, וארבעת התווים האחרונים (••••abcd).

נקודות קצה
-----------
GET    /api/keys                  כל המפתחות המוכרים. מנהל – התיאור המלא (core.secrets.describe)
                                  ועוד storage ("keychain" / "memory") ו-file (כמה מפתחות בקובץ
                                  secrets.env עוד לא הועברו); אחר – רק name, label, group, configured.
PUT    /api/keys/{name}           {value} – שמירה / החלפה (מנהל). מחזיר את התיאור + saved_in.
DELETE /api/keys/{name}           מחיקה ממנהל האישורים (מנהל).
POST   /api/keys/{name}/test      {value?} – בדיקת חיבור עם המפתח השמור, או עם value
                                  לפני שמירה (מנהל).
POST   /api/keys/import-file      {clear?: bool = true} – העברת המפתחות מ-secrets.env למנהל האישורים של Windows
                                  וריקון הערכים בקובץ (מנהל).

הרשאות: רק המנהל מזין, מחליף, בודק ומוחק מפתחות (תוכנית האב: פעולות
רגישות – מנהל בלבד).
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException

from homelib.api.deps import current_user
from homelib.core import secrets
from homelib.storage.models import User

router = APIRouter(prefix="/api/keys")


def _admin(user: User) -> None:
    """ניהול מפתחות – למנהל בלבד."""
    if user.role != "admin":
        raise HTTPException(403, "ניהול מפתחות API – למנהל בלבד")


def _name(name: str) -> str:
    """השם הקנוני, או 404 לשם לא מוכר."""
    try:
        return secrets.canonical(name)
    except KeyError as e:
        raise HTTPException(404, f"מפתח לא מוכר: {name}") from e


def _file_info() -> dict:
    """מה יש בקובץ secrets.env: הנתיב, וכמה מפתחות מוכרים יש בו עם ערך שעוד לא הועבר למנהל האישורים של Windows."""
    path = secrets.secrets_file()
    count = sum(1 for n in secrets.KNOWN_KEYS
                if (d := secrets.describe(n))["in_file"] and not d["stored"])
    return {"path": str(path) if path else None, "with_values": count}


@router.get("")
def list_keys(user: User = Depends(current_user)) -> dict:
    """כל המפתחות המוכרים, לפי סדר התצוגה."""
    if user.role != "admin":
        return {"keys": [{"name": n, "label": secrets.KEYS[n].label, "group": secrets.KEYS[n].group,
                          "configured": bool(secrets.get_secret(n))} for n in secrets.KNOWN_KEYS]}
    return {"keys": [secrets.describe(n) for n in secrets.KNOWN_KEYS], "storage": secrets.storage_kind(),
            "file": _file_info()}


@router.put("/{name}")
def put_key(name: str, payload: dict = Body(...), user: User = Depends(current_user)) -> dict:
    """שמירה או החלפה של מפתח."""
    _admin(user)
    n = _name(name)
    try:
        where = secrets.set_secret(n, str(payload.get("value") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except secrets.SecretStoreError as e:
        raise HTTPException(500, str(e)) from e
    return {**secrets.describe(n), "saved_in": where}


@router.delete("/{name}")
def delete_key(name: str, user: User = Depends(current_user)) -> dict:
    """מחיקת מפתח ממנהל האישורים. מחזיר את התיאור אחרי המחיקה (אולי עדיין מוגדר מהסביבה / מהקובץ)."""
    _admin(user)
    n = _name(name)
    try:
        secrets.delete_secret(n)
    except secrets.SecretStoreError as e:
        raise HTTPException(500, str(e)) from e
    return secrets.describe(n)


@router.post("/import-file")
def import_file(payload: dict = Body(default={}), user: User = Depends(current_user)) -> dict:
    """העברת המפתחות מקובץ secrets.env למנהל האישורים של Windows."""
    _admin(user)
    try:
        return secrets.import_file(clear=bool(payload.get("clear", True)))
    except (ValueError, secrets.SecretStoreError, OSError) as e:
        raise HTTPException(400, str(e)) from e


@router.post("/{name}/test")
def test_key(name: str, payload: dict = Body(default={}), user: User = Depends(current_user)) -> dict:
    """בדיקת חיבור – עם value שנשלח (לפני שמירה) או עם המפתח השמור."""
    from homelib.providers.keycheck import check_key

    _admin(user)
    n = _name(name)
    if payload.get("value"):
        try:
            value = secrets.clean(str(payload["value"]))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    else:
        value = secrets.get_secret(n)
        if not value:
            raise HTTPException(400, "לא הוגדר מפתח – מדביקים מפתח ואז בודקים")
    return check_key(n, value)
