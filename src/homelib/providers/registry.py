"""מודול providers.registry – שאילתה מקבילה לכל הספקים החינמיים, עם מטמון.

lookup_free(session, isbn13) שואלת במקביל (ThreadPoolExecutor) את כל הספקים
שזמינים (יש להם מפתח, אם צריך), עם זמן קצוב לכל ספק. כל תשובה – גם "לא
נמצא" – נשמרת בטבלת provider_cache ל-30 יום, כדי שסריקה חוזרת או ייבוא
חוזר לא ישאלו שוב. שגיאות (אין חיבור / מפתח נדחה) לא נשמרות במטמון.

סדר הספקים (לבחירת ערך כשיש כמה): ל-ISBN ישראלי (978-965) – הספרייה
הלאומית ראשונה; אחרת Google Books, Open Library ואז הספרייה הלאומית.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core.secrets import get_secret
from homelib.providers.base import BookInfo, Fetcher, Provider, ProviderError, default_fetch
from homelib.providers.googlebooks import GoogleBooks
from homelib.providers.nli import NLI
from homelib.providers.openlibrary import OpenLibrary
from homelib.storage.models import ProviderCache, utcnow

CACHE_DAYS = 30
TIMEOUT = 15.0


def free_providers(fetch: Fetcher = default_fetch) -> list[Provider]:
    """כל הספקים החינמיים שאפשר להפעיל עכשיו (לפי המפתחות השמורים)."""
    out: list[Provider] = []
    for cls in (NLI, GoogleBooks, OpenLibrary):
        p = cls(get_secret(cls.key_name) if cls.key_name else None, fetch)
        if p.available():
            out.append(p)
    return out


def ordered(isbn13: str, providers: list[Provider]) -> list[Provider]:
    """הספקים לפי סדר העדיפות ל-ISBN הזה."""
    pref = ["nli", "googlebooks", "openlibrary"] if isbn13.startswith("978965") else ["googlebooks", "openlibrary", "nli"]
    return sorted(providers, key=lambda p: pref.index(p.name) if p.name in pref else 99)


def _cached(session: Session, provider: str, isbn13: str) -> tuple[bool, BookInfo | None]:
    """(נמצא במטמון?, הערך). רשומה ישנה מ-30 יום לא נחשבת."""
    row = session.scalars(select(ProviderCache).where(ProviderCache.provider == provider,
                                                      ProviderCache.query == isbn13)).first()
    if row is None:
        return False, None
    fetched = row.fetched_at if row.fetched_at.tzinfo else row.fetched_at.replace(tzinfo=utcnow().tzinfo)
    if utcnow() - fetched > timedelta(days=CACHE_DAYS):
        return False, None
    return True, BookInfo.from_dict(row.payload) if row.payload else None


def _store(session: Session, provider: str, isbn13: str, info: BookInfo | None) -> None:
    """שומרת תשובה במטמון (מחליפה רשומה קודמת)."""
    row = session.scalars(select(ProviderCache).where(ProviderCache.provider == provider,
                                                      ProviderCache.query == isbn13)).first()
    if row is None:
        row = ProviderCache(provider=provider, query=isbn13)
        session.add(row)
    row.payload, row.fetched_at = (info.as_dict() if info else None), utcnow()


def lookup_free(session: Session, isbn13: str, providers: list[Provider] | None = None,
                use_cache: bool = True) -> tuple[list[BookInfo], list[str], bool]:
    """שואלת את הספקים החינמיים במקביל.

    Returns:
        (infos, errors, offline): infos לפי סדר העדיפות (רק מה שנמצא), errors –
        הודעות לפי ספק, offline – כל הספקים שנכשלו נכשלו בגלל רשת (כדאי לנסות שוב).
    """
    providers = ordered(isbn13, providers if providers is not None else free_providers())
    results: dict[str, BookInfo | None] = {}
    todo: list[Provider] = []
    for p in providers:
        hit, info = _cached(session, p.name, isbn13) if use_cache else (False, None)
        if hit:
            results[p.name] = info
        else:
            todo.append(p)
    errors: list[str] = []
    offline_all = bool(todo)
    if todo:
        with ThreadPoolExecutor(max_workers=len(todo)) as ex:
            futures = {ex.submit(p.lookup_isbn, isbn13): p for p in todo}
            done, pending = wait(futures, timeout=TIMEOUT)
            for f in pending:
                errors.append(f"{futures[f].label}: לא ענה בזמן")
                f.cancel()
            for f in done:
                p = futures[f]
                try:
                    info = f.result()
                    results[p.name] = info if info and not info.empty() else None
                    _store(session, p.name, isbn13, results[p.name])
                    offline_all = False
                except ProviderError as e:
                    errors.append(f"{p.label}: {e}")
                    offline_all = offline_all and e.offline
                except Exception as e:  # noqa: BLE001 – ספק אחד לא מפיל את החיפוש
                    errors.append(f"{p.label}: {e}")
                    offline_all = False
    infos = [results[p.name] for p in providers if results.get(p.name)]
    return infos, errors, offline_all and not infos
