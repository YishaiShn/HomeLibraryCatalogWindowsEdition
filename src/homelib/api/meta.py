"""מודול api.meta – פרופילים וכניסה, העדפות תצוגה, שפות, ז'אנרים וסטטיסטיקה.

נקודות קצה
----------
GET  /api/profiles            רשימת הפרופילים למסך הכניסה (שם, צבע, האם יש PIN)
POST /api/login               כניסה לפרופיל {user_id, pin?} → {token, user}
POST /api/logout              יציאה (ביטול האסימון)
GET  /api/me                  הפרופיל הפעיל וההרשאות שלו
GET  /api/prefs               העדפות התצוגה של הפרופיל (עמודות, מיון, תצוגות שמורות)
PUT  /api/prefs               שמירת ההעדפות (JSON חופשי שהממשק מגדיר)
GET  /api/languages           כל השפות, ולכל אחת האם מוצגת לפרופיל
GET  /api/genres              כל הז'אנרים (שטוח, עם אב, צבע ומספר ספרים)
POST /api/genres              ז'אנר חדש {name, parent_id?} (genre.add – כל בני הבית)
PATCH /api/genres/{id}        {name?, color?, parent_id?} (מנהל)
POST /api/genres/merge        {source, target} (מנהל)
DELETE /api/genres/{id}       ז'אנר בלי ספרים (מנהל)
GET  /api/users               כל הפרופילים (לתצוגה "לפי בעלים")
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from homelib.api.deps import current_user, db, http_errors, issue_token, revoke_token, _token_from
from homelib.core import genres as gen
from homelib.core.genres import display_name
from homelib.core.languages import visible_languages
from homelib.core.users import ALL_ACTIONS, can, check_pin
from homelib.storage.models import BookGenre, Genre, Language, Setting, User

router = APIRouter(prefix="/api")


def _user_json(u: User) -> dict:
    """פרופיל לתשובת JSON – בלי גיבוב ה-PIN."""
    return {"id": u.id, "name": u.name, "role": u.role, "color": u.color, "has_pin": bool(u.pin_hash)}


@router.get("/profiles")
def profiles(s: Session = Depends(db)) -> list[dict]:
    """הפרופילים הפעילים, למסך בחירת הפרופיל (לא דורש כניסה)."""
    return [_user_json(u) for u in s.scalars(select(User).where(User.is_active).order_by(User.id))]


@router.post("/login")
def login(payload: dict = Body(...), s: Session = Depends(db)) -> dict:
    """כניסה לפרופיל. גוף הבקשה: {"user_id": 1, "pin": "1234"} (pin רק אם הוגדר).

    Raises:
        HTTPException 401: פרופיל לא קיים / מושבת, או PIN שגוי.
    """
    user = s.get(User, payload.get("user_id"))
    if user is None or not user.is_active:
        raise HTTPException(401, "פרופיל לא נמצא")
    if not check_pin(user, payload.get("pin")):
        raise HTTPException(401, "קוד PIN שגוי")
    return {"token": issue_token(user), "user": _user_json(user)}


@router.post("/logout")
def logout(request: Request) -> dict:
    """מבטלת את האסימון של הבקשה (החלפת פרופיל)."""
    token = _token_from(request)
    if token:
        revoke_token(token)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    """הפרופיל הפעיל, ורשימת הפעולות שמותרות לו (הממשק מסתיר כפתורים לפיה)."""
    return {**_user_json(user), "can": sorted(a for a in ALL_ACTIONS if can(user, a))}


@router.get("/prefs")
def get_prefs(user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """העדפות התצוגה של הפרופיל; {} אם עוד לא נשמרו."""
    row = s.get(Setting, f"prefs:{user.id}")
    return row.value if row and isinstance(row.value, dict) else {}


@router.put("/prefs")
def put_prefs(payload: dict = Body(...), user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """שומרת את העדפות התצוגה של הפרופיל (מחליפה את הקודמות)."""
    row = s.get(Setting, f"prefs:{user.id}")
    if row is None:
        s.add(Setting(key=f"prefs:{user.id}", value=payload))
    else:
        row.value = payload
    return {"ok": True}


@router.get("/languages")
def languages(user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """כל השפות לפי הסדר; visible = האם מוצגת לפרופיל כברירת מחדל."""
    shown = {l.code for l in visible_languages(s, user)}
    return [{"code": l.code, "name_he": l.name_he, "name_native": l.name_native, "direction": l.direction,
             "visible": l.code in shown} for l in s.scalars(select(Language).order_by(Language.sort_order))]


@router.get("/genres")
def genres(user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """כל הז'אנרים: מזהה, שם עברי, שם אנגלי, אב, צבע, סדר ומספר ספרים."""
    counts = dict(s.execute(select(BookGenre.genre_id, func.count()).group_by(BookGenre.genre_id)).all())
    out = []
    for g in s.scalars(select(Genre).order_by(Genre.sort_order, Genre.id)):
        out.append({"id": g.id, "code": g.code, "name": display_name(g, "he"), "name_en": display_name(g, "en"),
                    "parent_id": g.parent_id, "color": g.color, "count": counts.get(g.id, 0)})
    return out


@router.get("/users")
def users(user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """כל הפרופילים (גם מושבתים), לתצוגת "לפי בעלים" ולשמות הבעלים בטבלה."""
    return [_user_json(u) | {"is_active": u.is_active} for u in s.scalars(select(User).order_by(User.id))]


def _genre(s: Session, genre_id: int | None) -> Genre | None:
    """ז'אנר לפי מזהה (None → None), או 404."""
    if genre_id is None:
        return None
    g = s.get(Genre, genre_id)
    if g is None:
        raise HTTPException(404, "הז'אנר לא נמצא")
    return g


@router.post("/genres")
def create_genre(payload: dict = Body(...), user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """ז'אנר חדש בשם שנשלח, מתחת לאב (אופציונלי). שם קיים → 409."""
    from homelib.core.users import require
    try:
        require(user, "genre.add")
        if gen.find_genre(s, payload["name"]):
            raise HTTPException(409, "ז'אנר בשם הזה כבר קיים")
        g = gen.create_genre(s, payload["name"].strip(), payload.get("name_en"), _genre(s, payload.get("parent_id")))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"id": g.id, "code": g.code}


@router.patch("/genres/{genre_id}")
def patch_genre(genre_id: int, payload: dict = Body(...), user: User = Depends(current_user),
                s: Session = Depends(db)) -> dict:
    """שינוי שם, צבע או אב של ז'אנר (מנהל)."""
    g = _genre(s, genre_id)
    try:
        if payload.get("name"):
            gen.rename_genre(s, user, g, payload["name"].strip())
        if "color" in payload:
            gen.set_color(s, user, g, payload["color"] or None)
        if "parent_id" in payload:
            gen.move_genre(s, user, g, _genre(s, payload["parent_id"]))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}


@router.post("/genres/merge")
def merge_genres(payload: dict = Body(...), user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """מיזוג ז'אנר source לתוך target (מנהל)."""
    try:
        gen.merge_genres(s, user, _genre(s, payload.get("source")), _genre(s, payload.get("target")))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}


@router.delete("/genres/{genre_id}")
def delete_genre(genre_id: int, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """מחיקת ז'אנר בלי ספרים (מנהל); ז'אנר עם ספרים → 400."""
    try:
        gen.delete_genre(s, user, _genre(s, genre_id))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}
