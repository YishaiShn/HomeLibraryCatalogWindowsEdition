"""מודול core.legacy – ניקוי שאריות של סנכרון Notion מקטלוג שהגיע מגרסת ה-Mac.

רקע
----
במהדורת Windows אין שום סנכרון עם Notion. מבנה מסד הנתונים נשאר זהה לזה של
גרסת ה-Mac (אותן מיגרציות), כדי שאפשר יהיה להעביר את library.db מה-Mac
ל-Windows כמו שהוא (homelib import-catalog). הטבלאות notion_links,
sync_outbox ו-sync_conflicts נשארות במבנה, אבל ריקות ולא בשימוש.

detach_notion() רצה בכל פתיחה של קטלוג (bootstrap.init_catalog) והיא בטוחה
להרצה חוזרת – בקטלוג שנוצר ב-Windows היא לא עושה כלום. בקטלוג שהועבר מה-Mac:
- מוחקת את הקישורים ספר↔עמוד, את התור היוצא ואת ההתנגשויות הפתוחות;
- מוחקת את הגדרות Notion (notion.*) מטבלת settings;
- סוגרת בתור "לאישור" פריטים שיש להם משמעות רק עם Notion
  (notion_trashed – עמוד שהועבר לפח ב-Notion). פריטים אחרים – שמות שלא
  זוהו, ז'אנרים לא מוכרים וספרים כפולים מהייבוא – נשארים, ואפשר לטפל בהם
  במסך "לאישור" גם בלי Notion.

שום ספר, עותק או נתון אישי לא נמחק.
"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from homelib.storage.models import NotionLink, ReviewItem, Setting, SyncConflict, SyncOutbox, utcnow

#: סוגי פריטים בתור "לאישור" שאין להם משמעות בלי Notion.
NOTION_ONLY_KINDS = ("notion_trashed",)


def detach_notion(session: Session) -> dict[str, int]:
    """מנתקת את הקטלוג מ-Notion: מוחקת קישורים, תורים והגדרות, וסוגרת פריטים רלוונטיים.

    Args:
        session: Session פתוח; הקריאה לא עושה commit (מי שקרא אחראי לזה).

    Returns:
        dict: כמה רשומות טופלו מכל סוג – links, outbox, conflicts, settings,
        review_closed. בקטלוג שנוצר ב-Windows הכול 0.
    """
    counts = {
        "links": session.execute(delete(NotionLink)).rowcount or 0,
        "outbox": session.execute(delete(SyncOutbox)).rowcount or 0,
        "conflicts": session.execute(delete(SyncConflict)).rowcount or 0,
        "settings": session.execute(delete(Setting).where(Setting.key.like("notion.%"))).rowcount or 0,
        "review_closed": 0,
    }
    for item in session.scalars(select(ReviewItem).where(ReviewItem.status == "pending",
                                                         ReviewItem.kind.in_(NOTION_ONLY_KINDS))):
        item.status = "skipped"
        item.resolved_at = utcnow()
        counts["review_closed"] += 1
    session.flush()
    return counts
