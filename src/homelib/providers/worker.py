"""מודול providers.worker – עובד רקע שממלא טיוטות ועטיפות (שלב 5).

LookupWorker רץ בחוט רקע כל עוד האפליקציה פתוחה, ובכל סבב:
1. לוקח את הטיוטה הוותיקה ביותר במצב queued (או error עם פחות מ-5
   נסיונות), ומחפש לה פרטים: קודם הספקים החינמיים במקביל; אם לא נמצא –
   AI, אם מותר (בייבוא: לפי הבחירה בתחילת הייבוא; בסריקה: ההגדרה
   scan.use_ai) ואם התקציב החודשי מאפשר. ברקוד שאינו ISBN – ישר ל-AI
   (הספקים החינמיים מחפשים רק לפי ISBN).
2. כשאין טיוטות – מוריד עטיפה אחת שממתינה (cover_pending – כתובות עטיפה
   שהגיעו עם קטלוג שהועבר מגרסת ה-Mac, במקור מ-Notion), לאט, כדי לא להעמיס.
   זו הורדת קובץ בלבד; אין במהדורת Windows שום סנכרון עם Notion.
3. ייבוא שכל הטיוטות שלו טופלו מסומן "done".

המצב נשמר במסד (סטטוס של כל טיוטה), ולכן ייבוא שנעצר באמצע (סגירת
האפליקציה / ניתוק) ממשיך מאותה נקודה בפעם הבאה.
"""

from __future__ import annotations

import threading
from typing import Callable

from sqlalchemy import select

from homelib.core import drafts as dr
from homelib.core.genres import display_name
from homelib.core.review import _close
from homelib.core.secrets import get_secret
from homelib.providers import ai as ai_mod
from homelib.providers.base import ProviderError
from homelib.providers.registry import free_providers, lookup_free
from homelib.storage.models import Book, Genre, ImportJob, ReviewItem, utcnow

MAX_ATTEMPTS = 5


class LookupWorker:
    """העובד ברקע.

    Args:
        catalog: הקטלוג הפתוח (sessions + paths).
        providers: פונקציה שמחזירה את רשימת הספקים החינמיים (בבדיקות – מדומים).
        ai_factory: פונקציה (key, model, max_searches) → ספק AI (בבדיקות – מדומה).
        fetch: פונקציית הורדה לעטיפות (בבדיקות – מדומה).
    """

    def __init__(self, catalog, providers: Callable[[], list] | None = None,
                 ai_factory: Callable | None = None, fetch: Callable | None = None):
        self.catalog = catalog
        self.providers = providers or free_providers
        self.ai_factory = ai_factory or (lambda key, model, n: ai_mod.ClaudeProvider(key, model, n))
        self.fetch = fetch
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.last_error: str | None = None

    # ------------------------------------------------------------ בחירת עבודה
    def _next_draft(self, s) -> ReviewItem | None:
        """הטיוטה הבאה לטיפול (מדלגת על ייבוא מושהה)."""
        paused = {j.id for j in s.scalars(select(ImportJob).where(ImportJob.status == "paused"))}
        for item in dr.open_drafts(s):
            p = item.payload
            if p.get("job_id") in paused:
                continue
            if p.get("status") == "queued" or (p.get("status") == "error" and p.get("attempts", 0) < MAX_ATTEMPTS):
                return item
        return None

    def _allow_ai(self, s, p: dict) -> bool:
        """האם מותר AI לטיוטה הזו (לפי הייבוא או הגדרת הסריקה, וההגדרות הכלליות)."""
        st = ai_mod.ai_settings(s)
        if not st["enabled"]:
            return False
        if p.get("force_ai"):
            return True
        if (p.get("page_fields") or {}).get("title"):
            return False   # כבר יש שם מצילום העמוד – לא משלמים על חיפוש AI
        if p.get("job_id"):
            job = s.get(ImportJob, p["job_id"])
            opts = (job.options or {}) if job else {}
            return bool(opts.get("use_ai")) and not opts.get("free_only")
        return bool(ai_mod._setting(s, "scan.use_ai", True))

    # ------------------------------------------------------------ טיוטה אחת
    def process_one(self) -> bool:
        """מטפלת בטיוטה אחת (או בעטיפה אחת). מחזירה True אם הייתה עבודה."""
        with self._lock, self.catalog.sessions() as s:
            item = self._next_draft(s)
            if item is None:
                did = self._one_cover(s)
                self._finish_jobs(s)
                s.commit()
                return did
            p = item.payload
            infos, errors, offline = [], [], False
            if p.get("kind") == "isbn":
                infos, errors, offline = lookup_free(s, p["isbn13"], self.providers())
            known = dr.merge(s, infos)["fields"] if infos else {}
            ai_used, cost = p.get("ai_used", False), float(p.get("cost_usd", 0.0))
            if not infos and not offline and self._allow_ai(s, p):
                try:
                    ai_mod.check_budget(s)
                    st = ai_mod.ai_settings(s)
                    provider = self.ai_factory(get_secret("ANTHROPIC_API_KEY"), st["model"], st["max_searches"])
                    genres = [display_name(g, "he") for g in s.scalars(select(Genre))]
                    info = provider.lookup(p["code"], p.get("kind"), {k: v["value"] for k, v in known.items()}, genres)
                    ai_mod.record_cost(s, info.cost_usd)
                    ai_used, cost = True, cost + info.cost_usd
                    if not info.empty():
                        infos = [info]
                except ai_mod.BudgetExceeded as e:
                    errors.append(str(e))
                except ProviderError as e:
                    errors.append(f"AI: {e}")
                    offline = offline or e.offline
            if infos:
                dr.apply_lookup(item, dr.merge(s, infos), "ready")
            elif (p.get("page_fields") or {}).get("title"):
                # הספקים לא מצאו, אבל יש פרטים מצילום העמוד – הטיוטה מוכנה איתם
                dr.apply_lookup(item, {**dr.merge(s, []), "confidence": p.get("confidence") or "medium"}, "ready")
            elif offline:
                dr._update(item, status="error", attempts=p.get("attempts", 0) + 1)
            else:
                dr._update(item, status="not_found")
            dr._update(item, errors=errors, ai_used=ai_used, cost_usd=round(cost, 4))
            s.commit()
            return True

    def _one_cover(self, s) -> bool:
        """מורידה עטיפה אחת שממתינה (cover_pending). מחזירה True אם הייתה כזו."""
        from homelib.core.covers import CoverError, set_cover_from_url

        item = s.scalars(select(ReviewItem).where(ReviewItem.kind == "cover_pending",
                                                  ReviewItem.status == "pending").order_by(ReviewItem.id)).first()
        if item is None:
            return False
        book = s.get(Book, item.payload.get("book_id"))
        try:
            if book is not None and item.payload.get("url"):
                set_cover_from_url(s, self.catalog.paths, book, item.payload["url"], source="notion",
                                   make_main=book.cover_id is None, fetch=self.fetch)
            _close(item, "resolved")
        except CoverError as e:
            tries = item.payload.get("attempts", 0) + 1
            item.payload = {**item.payload, "attempts": tries, "error": str(e)}
            if tries >= 3:
                _close(item, "skipped")
        return True

    def _finish_jobs(self, s) -> None:
        """מסמנת "done" ייבוא שאין לו עוד טיוטות בהמתנה."""
        for job in s.scalars(select(ImportJob).where(ImportJob.status == "running")):
            waiting = [d for d in dr.open_drafts(s, job.id) if d.payload.get("status") in ("queued", "error")
                       and d.payload.get("attempts", 0) < MAX_ATTEMPTS]
            if not waiting:
                job.status, job.finished_at = "done", utcnow()

    # ------------------------------------------------------------ חוט רקע
    def _loop(self) -> None:
        """סבב כל שנייה כשיש עבודה, וכל 5 שניות כשאין (עטיפות – אחת ל-5 שניות)."""
        while not self._stop.is_set():
            try:
                busy = self.process_one()
                self.last_error = None
            except Exception as e:  # noqa: BLE001 – העובד ממשיך
                busy, self.last_error = False, str(e)
            self._stop.wait(1.0 if busy else 5.0)

    def start(self) -> None:
        """מפעילה את חוט הרקע (פעם אחת)."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="lookup-worker", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """עוצרת את חוט הרקע."""
        self._stop.set()

    def run_until_idle(self, limit: int = 1000) -> int:
        """מריצה עד שאין עבודה (לבדיקות ולשורת הפקודה). מחזירה כמה פריטים טופלו."""
        n = 0
        while n < limit and self.process_one():
            n += 1
        return n

