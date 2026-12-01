"""מודול api.export – ייצוא הטבלה ל-CSV / Excel (תוכנית האב, סעיף 6.2).

נקודות קצה
----------
GET  /api/export/columns     העמודות שאפשר לייצא (מחירים רק לפרופיל מורשה)
POST /api/export             הקובץ עצמו (הורדה). גוף הבקשה:
                             {format: "csv"|"xlsx", mode: "user"|"unified", profile_id,
                              only_owned, columns: [...] | null (= הכול),
                              params: [{key, value} | {key, low, high}] (עד 3), include_ids}
POST /api/export?save=1      שומר את הקובץ בתיקיית ההורדות של המשתמש (ב-Windows: התיקייה "הורדות")
                             ומחזיר {path, filename, rows} – לחלון האפליקציה
                             (pywebview), שבו הורדה רגילה מהדפדפן לא תמיד עובדת.

שם הקובץ ב-Unicode (פרופיל, תאריך ופרמטרים) נשלח ב-Content-Disposition
לפי RFC 5987 (filename*=UTF-8''...), עם חלופה ASCII ל-filename.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from homelib.config import downloads_dir
from homelib.api.deps import current_user, db, http_errors
from homelib.core import export as ex
from homelib.storage.models import User

router = APIRouter(prefix="/api")


def _request(payload: dict) -> ex.ExportRequest:
    """גוף הבקשה מהממשק → ExportRequest (פרמטרים בלי ערך מושמטים)."""
    params = []
    for p in payload.get("params") or []:
        if not p.get("key"):
            continue
        if not any(str(p.get(k) or "").strip() for k in ("value", "low", "high")):
            continue
        params.append(ex.ExportParam(p["key"], p.get("value") or None, p.get("low") or None, p.get("high") or None))
    return ex.ExportRequest(fmt=payload.get("format", "xlsx"), mode=payload.get("mode", "user"),
                            profile_id=payload.get("profile_id"), only_owned=bool(payload.get("only_owned")),
                            columns=payload.get("columns") or None, params=params,
                            include_ids=bool(payload.get("include_ids")))


def _unique(folder: Path, filename: str) -> Path:
    """נתיב פנוי בתיקייה: "שם.xlsx", ואם קיים – "שם (2).xlsx" וכן הלאה."""
    target = folder / filename
    stem, suffix, n = target.stem, target.suffix, 2
    while target.exists():
        target = folder / f"{stem} ({n}){suffix}"
        n += 1
    return target


@router.get("/export/columns")
def columns(user: User = Depends(current_user)) -> list[dict]:
    """העמודות לחלון הייצוא."""
    return ex.available_columns(user)


@router.post("/export", response_model=None)
def export(payload: dict = Body(...), save: bool = False, user: User = Depends(current_user),
           s: Session = Depends(db)) -> Response | dict:
    """מייצא את הטבלה. בלי save – מחזיר את הקובץ; עם save=1 – שומר בתיקיית ההורדות (config.downloads_dir)."""
    try:
        res = ex.build_export(s, user, _request(payload))
    except Exception as exc:  # noqa: BLE001
        raise http_errors(exc) from exc
    if save:
        try:
            folder = downloads_dir()
        except OSError as e:
            raise HTTPException(400, "לא נמצאה תיקיית הורדות") from e
        target = _unique(folder, res.filename)
        target.write_bytes(res.content)
        return {"path": str(target), "filename": target.name, "rows": res.rows}
    ascii_name = "library-export." + res.filename.rsplit(".", 1)[-1]
    disposition = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(res.filename)}"
    return Response(res.content, media_type=res.mime,
                    headers={"Content-Disposition": disposition, "X-Export-Rows": str(res.rows),
                             "X-Export-Filename": quote(res.filename)})
