"""מודול api.entities – סופרים, מתרגמים, עורכים והוצאות, ותור "לאישור".

נקודות קצה
----------
GET  /api/entities/{kind}?q=טקסט        השלמה אוטומטית (kind: author/translator/editor/publisher)
GET  /api/entities/{kind}/{code}         ישות אחת: שמות, פרטים וספרים
POST /api/entities/{kind}                ישות חדשה {name, language?} (כל בני הבית)
POST /api/entities/{kind}/{code}/names   שם נוסף {name, language?, primary?}
POST /api/entities/{kind}/merge          מיזוג {source, target} (מנהל)
GET  /api/entity-list/{kind}?q=&offset=  רשימה למסך הניהול (שם ראשי, שמות נוספים, מספר ספרים)
PATCH  /api/entities/{kind}/{code}/names/{id}  תיקון כתיב {name} או הפיכה לראשי {primary: true}
DELETE /api/entities/{kind}/{code}/names/{id}  מחיקת שם נוסף (לא האחרון, לא שם שבשימוש)
POST   /api/entities/{kind}/{code}/split       פיצול {name_ids} (מנהל)
DELETE /api/entities/{kind}/{code}             מחיקת ישות בלי ספרים (מנהל)
GET  /api/review                         הפריטים הפתוחים בתור, עם פרטי הספר
POST /api/review/{id}/resolve            אדם: {use: CODE} | {create: true} | {skip: true}
                                         ז'אנר לא מוכר: {use_genre: ID} | {create: true} | {skip: true}
                                         ספר כפול מהייבוא: {action: copy | ignore}
POST /api/review/create-all              ישות חדשה לכל שם שלא נמצא {role?}
"""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.api.deps import current_user, db, http_errors
from homelib.core import entities as ent
from homelib.core import review
from homelib.storage.models import Book, ReviewItem, User

router = APIRouter(prefix="/api")


def _kind(kind: str) -> ent.Kind:
    """מאמתת את סוג הישות בנתיב; סוג לא מוכר → 404."""
    if kind not in ent.KINDS:
        raise HTTPException(404, f"סוג לא מוכר: {kind}")
    return ent.KINDS[kind]


def _entity(s: Session, k: ent.Kind, code: str):
    """מחזירה ישות לפי מזהה (A-0012), או 404."""
    e = s.scalars(select(k.model).where(k.model.code == code)).first()
    if e is None:
        raise HTTPException(404, f"{code} לא נמצא")
    return e


def _names(e) -> list[dict]:
    """רשימת השמות של ישות לתשובת JSON."""
    return [{"id": n.id, "name": n.name, "language": n.language_code, "primary": n.is_primary} for n in e.names]


@router.get("/entities/{kind}")
def autocomplete(kind: str, q: str = "", limit: int = 10, user: User = Depends(current_user),
                 s: Session = Depends(db)) -> list[dict]:
    """השלמה אוטומטית: הישויות שאחד משמותיהן מתחיל במה שהוקלד.

    לכל תוצאה: code, השם שתאם (matched), שאר השמות (others, להצגה באפור),
    exact (התאמה מלאה) ומספר הספרים.
    """
    k = _kind(kind)
    return [{"code": m.entity.code, "matched": m.matched.name, "others": [n.name for n in m.others],
             "exact": m.exact, "books": ent.book_count(s, k, m.entity)}
            for m in ent.autocomplete(s, k, q, limit)]


@router.get("/entities/{kind}/{code}")
def entity_page(kind: str, code: str, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """דף ישות: מזהה, שמות, פרטים (תאריכים, מזהים חיצוניים, אייקון) והספרים שלה."""
    k = _kind(kind)
    e = _entity(s, k, code)
    fields = {f: getattr(e, f, None) for f in k.external_fields}
    books = [{"id": b.id, "code": b.code, "title": b.title, "year": b.year} for b in ent.books_of(s, k, e)]
    return {"code": e.code, "kind": kind, "names": _names(e), "fields": fields, "books": books}


@router.post("/entities/{kind}")
def create_entity(kind: str, payload: dict = Body(...), user: User = Depends(current_user),
                  s: Session = Depends(db)) -> dict:
    """ישות חדשה בשם שנשלח (גם אם קיים שם זהה – זו החלטה מפורשת של המשתמש)."""
    k = _kind(kind)
    try:
        e = ent.create_entity(s, user, k, payload["name"], payload.get("language"))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"code": e.code, "names": _names(e)}


@router.post("/entities/{kind}/{code}/names")
def add_name(kind: str, code: str, payload: dict = Body(...), user: User = Depends(current_user),
             s: Session = Depends(db)) -> dict:
    """שם נוסף לישות קיימת ("שם נוסף של...")."""
    k = _kind(kind)
    e = _entity(s, k, code)
    try:
        ent.add_name(s, user, k, e, payload["name"], payload.get("language"), bool(payload.get("primary")))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    s.flush()
    return {"code": e.code, "names": _names(e)}


@router.post("/entities/{kind}/merge")
def merge(kind: str, payload: dict = Body(...), user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """מיזוג ישות source לתוך target (מנהל בלבד): {"source": "A-0002", "target": "A-0001"}."""
    k = _kind(kind)
    src, dst = _entity(s, k, payload.get("source", "")), _entity(s, k, payload.get("target", ""))
    try:
        ent.merge_entities(s, user, k, src, dst)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"code": dst.code, "names": _names(dst)}


@router.get("/review")
def review_list(kind: str | None = None, user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """הפריטים הפתוחים בתור "לאישור", עם הכותר והמזהה של הספר הקשור."""
    out = []
    for it in review.pending(s, kind):
        p = dict(it.payload)
        p.pop("row", None)
        book = s.get(Book, p["book_id"]) if "book_id" in p else None
        out.append({"id": it.id, "kind": it.kind, "payload": p,
                    "book": {"id": book.id, "code": book.code, "title": book.title} if book else None})
    return out


@router.post("/review/{item_id}/resolve")
def review_resolve(item_id: int, payload: dict = Body(...), user: User = Depends(current_user),
                   s: Session = Depends(db)) -> dict:
    """פתרון פריט בתור, לפי סוגו (ראו תיעוד המודול).

    פריטים פתוחים אחרים עם אותו שם בדיוק (אדם / ז'אנר) נפתרים יחד איתו.
    """
    item = s.get(ReviewItem, item_id)
    if item is None or item.status != "pending":
        raise HTTPException(404, "הפריט לא נמצא או כבר טופל")
    code = None
    try:
        if item.kind in ("person_unknown", "person_ambiguous"):
            e = review.resolve_person(s, user, item, use=payload.get("use"), create=bool(payload.get("create")),
                                      skip=bool(payload.get("skip")))
            code = e.code if e else None
        elif item.kind == "genre_unknown":
            g = review.resolve_genre_item(s, user, item, use_genre=payload.get("use_genre"),
                                      create=bool(payload.get("create")), skip=bool(payload.get("skip")))
            code = g.code if g else None
        elif item.kind == "notion_duplicate":
            review.resolve_duplicate(s, user, item, payload.get("action", ""))
        else:
            raise ValueError("לפריט מהסוג הזה אין עדיין פעולה")
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True, "code": code, "pending": len(review.pending(s))}


@router.post("/review/create-all")
def review_create_all(payload: dict = Body(default={}), user: User = Depends(current_user),
                      s: Session = Depends(db)) -> dict:
    """ישות חדשה לכל שם שלא נמצא (שמות זהים = ישות אחת). {"role": "author"} מגביל לסוג."""
    try:
        n = review.create_all_unknown(s, user, payload.get("role"))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"created": n, "pending": len(review.pending(s))}


@router.get("/entity-list/{kind}")
def entity_list(kind: str, q: str = "", offset: int = 0, limit: int = 200, user: User = Depends(current_user),
                s: Session = Depends(db)) -> dict:
    """רשימת הישויות למסך הניהול, עם סינון לפי שם ודפדוף (offset/limit)."""
    total, items = ent.list_entities(s, _kind(kind), q, limit, offset)
    return {"total": total, "items": items}


@router.patch("/entities/{kind}/{code}/names/{name_id}")
def edit_name(kind: str, code: str, name_id: int, payload: dict = Body(...), user: User = Depends(current_user),
              s: Session = Depends(db)) -> dict:
    """תיקון כתיב של שם ({"name": "..."}) ו/או הפיכתו לשם הראשי ({"primary": true})."""
    k = _kind(kind)
    e = _entity(s, k, code)
    try:
        if payload.get("name"):
            ent.rename_name(s, user, k, e, name_id, payload["name"])
        if payload.get("primary"):
            ent.set_primary_name(s, user, k, e, name_id)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"code": e.code, "names": _names(e)}


@router.delete("/entities/{kind}/{code}/names/{name_id}")
def delete_name(kind: str, code: str, name_id: int, user: User = Depends(current_user),
                s: Session = Depends(db)) -> dict:
    """מחיקת שם נוסף של ישות."""
    k = _kind(kind)
    e = _entity(s, k, code)
    try:
        ent.remove_name(s, user, k, e, name_id)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"code": e.code, "names": _names(e)}


@router.post("/entities/{kind}/{code}/split")
def split(kind: str, code: str, payload: dict = Body(...), user: User = Depends(current_user),
          s: Session = Depends(db)) -> dict:
    """פיצול ישות (מנהל): השמות ב-name_ids, והספרים שקושרו דרכם, עוברים לישות חדשה."""
    k = _kind(kind)
    e = _entity(s, k, code)
    try:
        new = ent.split_entity(s, user, k, e, payload.get("name_ids", []))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"code": new.code, "names": _names(new)}


@router.delete("/entities/{kind}/{code}")
def delete_entity(kind: str, code: str, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """מחיקת ישות בלי ספרים (מנהל). ישות עם ספרים → 409."""
    k = _kind(kind)
    try:
        ent.delete_entity(s, user, k, _entity(s, k, code))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}
