"""מודול api.stats – סטטיסטיקות קריאה (תוכנית האב, סעיף 4.11).

נקודות קצה
----------
GET /api/reading-stats?profile_id=   סיכום לכל פרופיל (מנהל רואה את כולם, אחר – רק
                                     את עצמו) ופירוט לפרופיל אחד: לפי שנה, לפי
                                     ז'אנר, המהירים והאיטיים ביותר. פרופיל של מישהו
                                     אחר – למנהל בלבד.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from homelib.api.deps import current_user, db
from homelib.core import stats as st
from homelib.storage.models import User

router = APIRouter(prefix="/api")


@router.get("/reading-stats")
def reading_stats(profile_id: int | None = None, user: User = Depends(current_user),
                  s: Session = Depends(db)) -> dict:
    """סיכום לפרופילים ופירוט לפרופיל שנבחר (ברירת מחדל: הפרופיל הפעיל)."""
    target = user if profile_id in (None, user.id) else s.get(User, profile_id)
    if target is None:
        raise HTTPException(404, "הפרופיל לא נמצא")
    if target.id != user.id and user.role != "admin":
        raise HTTPException(403, "סטטיסטיקה של פרופיל אחר – למנהל בלבד")
    return {"profiles": st.profile_summaries(s, user), "detail": st.profile_detail(s, target)}
