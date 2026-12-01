"""מודול api.drafts – סריקה, טיוטות, ייבוא ברקודים, עטיפות וחיפוש פרטים (שלב 5).

סריקה וטיוטות
--------------
POST /api/scan                         {code, owners?} – טיוטה חדשה מברקוד (העובד ברקע ממלא אותה)
GET  /api/drafts?job_id=               הטיוטות הפתוחות
POST /api/drafts/{id}/approve          {edits?} – יצירת הספר (או עותק נוסף); edits: שדות מתוקנים,
                                       cover_url, as_copy
POST /api/drafts/{id}/skip             דילוג
POST /api/drafts/{id}/retry            {force_ai?} – חיפוש חוזר (אפשר לכפות AI לטיוטה הזו)
POST /api/drafts/approve-high          {job_id?} – אישור גורף של כל הטיוטות בביטחון גבוה

ייבוא קובץ ברקודים
-------------------
POST /api/imports/preview              {filename, data (base64)} – ספירות והערכת עלות, בלי לשנות דבר
POST /api/imports                      {filename, data, owners?, duplicates, existing, free_only, use_ai}
GET  /api/imports                      כל הייבואים עם התקדמות
POST /api/imports/{id}/pause | resume  השהיה / המשך
GET  /api/imports/{id}/not-found.csv   הברקודים שלא נמצאו

הגדרות ספקים ו-AI
-----------------
GET  /api/lookup/settings              ספקים זמינים, הגדרות AI, עלות החודש
PUT  /api/lookup/settings              {ai_enabled?, model?, cap_usd?, max_searches?, scan_use_ai?} (מנהל)

ספר קיים
---------
POST /api/books/{id}/lookup            {use_ai?} – פרטים מהספקים (ו-AI) להשוואה מול הספר
GET  /api/books/{id}/cover-candidates  גלריית עטיפות: שמורות + מהספקים
POST /api/books/{id}/cover             {url} | {data (base64)} | {cover_id} – קביעת עטיפה
GET  /api/covers/{id}/file | /thumb    קובץ עטיפה / ממוזערת
"""

from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.api.deps import current_user, db, http_errors
from homelib.core import barcode_import as bi
from homelib.core import drafts as dr
from homelib.core.covers import CoverError, candidates, file_of, set_cover_from_bytes, set_cover_from_url
from homelib.core.genres import display_name
from homelib.core.secrets import get_secret
from homelib.providers import ai as ai_mod
from homelib.providers.base import ProviderError
from homelib.providers.registry import lookup_free
from homelib.storage.models import Book, Cover, Genre, ImportJob, ReviewItem, User

router = APIRouter(prefix="/api")


def _worker(request: Request):
    """העובד ברקע (providers.worker.LookupWorker)."""
    return request.app.state.lookup


def _draft(s: Session, draft_id: int) -> ReviewItem:
    """טיוטה פתוחה לפי מזהה, או 404."""
    item = s.get(ReviewItem, draft_id)
    if item is None or item.kind != dr.KIND:
        raise HTTPException(404, "הטיוטה לא נמצאה")
    return item


def _b64(payload: dict) -> bytes:
    """תוכן קובץ מ-base64 (או 400)."""
    try:
        return base64.b64decode(payload.get("data", ""), validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, "תוכן הקובץ לא תקין") from e


def _users(s: Session, ids) -> list[int] | None:
    """רשימת בעלים מהממשק (None = מי שסורק)."""
    if ids is None:
        return None
    return [int(i) for i in ids if s.get(User, int(i)) is not None]


# ---------------------------------------------------------------- סריקה וטיוטות

@router.post("/scan")
def scan(payload: dict = Body(...), user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """ברקוד מהסורק → טיוטה. קוד לא תקין → 400 (הממשק מציג ומחכה לסריקה הבאה)."""
    try:
        item = dr.create_draft(s, user, str(payload.get("code", "")), owners=_users(s, payload.get("owners")))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return dr.draft_dict(s, item)


@router.get("/drafts")
def drafts(job_id: int | None = None, user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """הטיוטות הפתוחות, מהחדשה לישנה."""
    return [dr.draft_dict(s, i) for i in reversed(dr.open_drafts(s, job_id))]


@router.post("/drafts/{draft_id}/approve")
def approve(draft_id: int, request: Request, payload: dict = Body(default={}), user: User = Depends(current_user),
            s: Session = Depends(db)) -> dict:
    """יצירת ספר מהטיוטה (או עותק נוסף לספר קיים)."""
    item = _draft(s, draft_id)
    try:
        book, outcome = dr.approve_draft(s, user, item, payload.get("edits") or {},
                                         paths=request.app.state.catalog.paths, fetch=_worker(request).fetch)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"book_id": book.id, "code": book.code, "outcome": outcome}


@router.post("/drafts/{draft_id}/skip")
def skip(draft_id: int, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """דילוג על טיוטה."""
    try:
        dr.skip_draft(s, user, _draft(s, draft_id))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"ok": True}


@router.post("/drafts/{draft_id}/retry")
def retry(draft_id: int, payload: dict = Body(default={}), user: User = Depends(current_user),
          s: Session = Depends(db)) -> dict:
    """חיפוש חוזר לטיוטה; force_ai – גם AI (אם מוגדר ויש תקציב)."""
    item = _draft(s, draft_id)
    if item.status != "pending":
        raise HTTPException(400, "הטיוטה כבר טופלה")
    dr._update(item, status="queued", attempts=0, force_ai=bool(payload.get("force_ai")))
    return dr.draft_dict(s, item)


@router.post("/drafts/approve-high")
def approve_high(request: Request, payload: dict = Body(default={}), user: User = Depends(current_user),
                 s: Session = Depends(db)) -> dict:
    """אישור גורף של הטיוטות בביטחון גבוה."""
    try:
        n = dr.approve_all_high(s, user, payload.get("job_id"), paths=request.app.state.catalog.paths,
                                fetch=_worker(request).fetch)
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return {"approved": n}


# ---------------------------------------------------------------- ייבוא קובץ ברקודים

@router.post("/imports/preview")
def import_preview(payload: dict = Body(...), user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """תצוגה מקדימה: ספירות, שורות לא תקינות (עד 50), והערכת עלות AI."""
    est = ai_mod.ai_settings(s)["estimate_usd"]
    res = bi.analyze(s, payload.get("filename", "codes.txt"), _b64(payload), est)
    res["invalid_rows"] = [r for r in res.pop("rows") if r["status"] == "invalid"][:50]
    res["ai"] = ai_mod.ai_settings(s)
    return res


@router.post("/imports")
def import_start(payload: dict = Body(...), user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """התחלת ייבוא (העובד ברקע ממלא את הטיוטות)."""
    try:
        job = bi.start_job(s, user, payload.get("filename", "codes.txt"), _b64(payload),
                           owners=_users(s, payload.get("owners")), duplicates=payload.get("duplicates", "skip"),
                           existing=payload.get("existing", "skip"), free_only=bool(payload.get("free_only")),
                           use_ai=bool(payload.get("use_ai", True)))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    return bi.job_summary(s, job)


@router.get("/imports")
def imports(user: User = Depends(current_user), s: Session = Depends(db)) -> list[dict]:
    """כל הייבואים, מהחדש לישן."""
    return [bi.job_summary(s, j) for j in s.scalars(select(ImportJob).order_by(ImportJob.id.desc()))]


@router.post("/imports/{job_id}/{action}")
def import_action(job_id: int, action: str, user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """השהיה (pause) או המשך (resume) של ייבוא."""
    job = s.get(ImportJob, job_id)
    if job is None:
        raise HTTPException(404, "הייבוא לא נמצא")
    if action not in ("pause", "resume"):
        raise HTTPException(400, "פעולה לא מוכרת")
    if job.status != "done":
        job.status = "paused" if action == "pause" else "running"
    return bi.job_summary(s, job)


@router.get("/imports/{job_id}/not-found.csv")
def import_not_found(job_id: int, user: User = Depends(current_user), s: Session = Depends(db)) -> Response:
    """הברקודים שלא נמצאו (CSV, UTF-8 עם BOM)."""
    job = s.get(ImportJob, job_id)
    if job is None:
        raise HTTPException(404, "הייבוא לא נמצא")
    return Response(bi.not_found_csv(s, job), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="not-found-{job_id}.csv"'})


# ---------------------------------------------------------------- הגדרות

@router.get("/lookup/settings")
def lookup_settings(user: User = Depends(current_user), s: Session = Depends(db)) -> dict:
    """אילו ספקים זמינים (לפי המפתחות), הגדרות AI ועלות החודש."""
    from homelib.providers.registry import free_providers

    return {"providers": [{"name": p.name, "label": p.label} for p in free_providers()],
            "missing": [n for n, k in (("nli", "NLI_API_KEY"),) if not get_secret(k)],
            "ai": ai_mod.ai_settings(s), "scan_use_ai": bool(ai_mod._setting(s, "scan.use_ai", True)),
            "models": list(ai_mod.PRICES)}


@router.put("/lookup/settings")
def put_lookup_settings(payload: dict = Body(...), user: User = Depends(current_user),
                        s: Session = Depends(db)) -> dict:
    """שמירת הגדרות AI (מנהל)."""
    if user.role != "admin":
        raise HTTPException(403, "הגדרות AI – למנהל בלבד")
    if "ai_enabled" in payload:
        ai_mod._put(s, "ai.enabled", bool(payload["ai_enabled"]))
    if payload.get("model") in ai_mod.PRICES:
        ai_mod._put(s, "ai.model", payload["model"])
    if "cap_usd" in payload:
        ai_mod._put(s, "ai.monthly_cap_usd", max(0.0, min(500.0, float(payload["cap_usd"]))))
    if "max_searches" in payload:
        ai_mod._put(s, "ai.max_searches", max(1, min(10, int(payload["max_searches"]))))
    if "scan_use_ai" in payload:
        ai_mod._put(s, "scan.use_ai", bool(payload["scan_use_ai"]))
    s.flush()
    return lookup_settings(user, s)


# ---------------------------------------------------------------- ספר קיים

@router.post("/books/{book_id}/lookup")
def book_lookup(book_id: int, request: Request, payload: dict = Body(default={}), user: User = Depends(current_user),
                s: Session = Depends(db)) -> dict:
    """חיפוש פרטים לספר קיים: הספקים החינמיים (לפי ISBN), ו-AI אם ביקשו.

    Returns:
        {"fields": {שדה: {value, source, alts}}, "covers", "sources", "errors", "cost_usd"}.
    """
    book = s.get(Book, book_id)
    if book is None:
        raise HTTPException(404, "הספר לא נמצא")
    infos, errors, _off = (lookup_free(s, book.isbn13, _worker(request).providers()) if book.isbn13
                           else ([], [], False))
    cost = 0.0
    if payload.get("use_ai"):
        st = ai_mod.ai_settings(s)
        if not st["enabled"]:
            raise HTTPException(400, "AI לא מופעל או שאין מפתח Claude")
        try:
            ai_mod.check_budget(s)
            prov = ai_mod.ClaudeProvider(get_secret("ANTHROPIC_API_KEY"), st["model"], st["max_searches"])
            known = {"title": book.title, "isbn": book.isbn13, "barcode": book.barcode}
            info = prov.lookup(book.isbn13 or book.barcode or book.title, "isbn" if book.isbn13 else "barcode",
                               known, [display_name(g, "he") for g in s.scalars(select(Genre))])
            ai_mod.record_cost(s, info.cost_usd)
            cost = info.cost_usd
            if not info.empty():
                infos.append(info)
                _record_ai(s, book, info)
        except (ai_mod.BudgetExceeded, ProviderError) as e:
            errors.append(str(e))
    merged = dr.merge(s, infos)
    return {**merged, "errors": errors, "cost_usd": round(cost, 4)}


def _record_ai(s: Session, book: Book, info) -> None:
    """הצעות AI לספר קיים נשמרות ב-ai_suggestions (שדה, ערך, מקור, ביטחון) לתיעוד."""
    from homelib.storage.models import AiSuggestion

    for f in dr.FIELDS:
        v = getattr(info, f, None)
        if v not in (None, "", []):
            s.add(AiSuggestion(book_id=book.id, field=f, value=v, source_url=info.sources.get(f) or info.url,
                               confidence=info.confidence, provider=info.source))


@router.get("/books/{book_id}/cover-candidates")
def cover_candidates(book_id: int, request: Request, user: User = Depends(current_user),
                     s: Session = Depends(db)) -> list[dict]:
    """גלריית עטיפות לספר."""
    book = s.get(Book, book_id)
    if book is None:
        raise HTTPException(404, "הספר לא נמצא")
    return candidates(s, book, _worker(request).providers())


@router.post("/books/{book_id}/cover")
def set_cover(book_id: int, request: Request, payload: dict = Body(...), user: User = Depends(current_user),
              s: Session = Depends(db)) -> dict:
    """קביעת עטיפה: מכתובת, מקובץ שהועלה, או מעטיפה שכבר שמורה."""
    from homelib.core.users import require

    book = s.get(Book, book_id)
    if book is None:
        raise HTTPException(404, "הספר לא נמצא")
    paths = request.app.state.catalog.paths
    try:
        require(user, "book.edit")
        if payload.get("cover_id"):
            c = s.get(Cover, int(payload["cover_id"]))
            if c is None or c.book_id != book.id:
                raise HTTPException(404, "העטיפה לא נמצאה")
            book.cover_id = c.id
            from homelib.core.books import mark_changed
            mark_changed(s, book)
        elif payload.get("url"):
            c = set_cover_from_url(s, paths, book, payload["url"], source=payload.get("source"),
                                   fetch=_worker(request).fetch)
        else:
            c = set_cover_from_bytes(s, paths, book, _b64(payload))
    except HTTPException:
        raise
    except CoverError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    s.flush()
    return {"cover_id": book.cover_id}


@router.get("/covers/{cover_id}/{kind}")
def cover_file(cover_id: int, kind: str, request: Request, s: Session = Depends(db)) -> FileResponse:
    """קובץ עטיפה (file) או ממוזערת (thumb). בלי אסימון – כמו /api/books/{id}/cover."""
    c = s.get(Cover, cover_id)
    if c is None or kind not in ("file", "thumb"):
        raise HTTPException(404, "לא נמצא")
    rel = c.thumb_path if kind == "thumb" and c.thumb_path else c.file_path
    try:
        path = file_of(request.app.state.catalog.paths, rel)
    except CoverError as e:
        raise HTTPException(404, str(e)) from e
    if not path.is_file():
        raise HTTPException(404, "הקובץ חסר")
    return FileResponse(path, media_type="image/jpeg")
