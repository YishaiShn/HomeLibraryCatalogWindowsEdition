"""מודול providers.ai – חיפוש פרטי ספר עם בינה מלאכותית (תוכנית האב, 5.5).

ברירת המחדל: Claude דרך Messages API, עם כלי החיפוש ברשת (web_search) –
כך כל ערך מגיע עם כתובת מקור שאפשר לבדוק. המודל מקבל את הברקוד / ISBN ואת
מה שהספקים החינמיים כבר מצאו, ומחזיר JSON עם השדות, מקור לכל שדה ורמת
ביטחון. ז'אנרים – רק מתוך רשימת הז'אנרים של הקטלוג (שנשלחת בבקשה).

עלות ותקרה
----------
כל בקשה נרשמת בטבלת settings ב-"ai.spent.<YYYY-MM>" (דולרים), לפי מחירי
המודל (PRICES, דולר למיליון טוקנים) ועוד $0.01 לכל חיפוש ברשת. לפני בקשה
נבדק שהסכום החודשי + הערכה לבקשה (ESTIMATE_USD) לא עובר את התקרה
("ai.monthly_cap_usd", ברירת מחדל 5$); אחרת BudgetExceeded – והבקשה לא
נשלחת. מחירים מ-https://platform.claude.com/docs/en/about-claude/pricing
(01/12/2026).

ההגדרות (settings): ai.enabled (ברירת מחדל: פעיל כשיש מפתח), ai.model
(ברירת מחדל claude-sonnet-5-5), ai.monthly_cap_usd, ai.max_searches.
המפתח: ANTHROPIC_API_KEY (core.secrets, מסך "מפתחות API").
ספקי AI חלופיים (OpenAI / Gemini) – עוד לא מחוברים.
"""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.request
from datetime import date
from typing import Any, Callable

from sqlalchemy.orm import Session

from homelib.providers.base import USER_AGENT, BookInfo, ProviderError

API = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-sonnet-5-5"
#: דולר למיליון טוקנים (קלט, פלט).
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}
SEARCH_USD = 0.01
ESTIMATE_USD = {"claude-haiku-5-5": 0.03, "claude-sonnet-5-5": 0.08, "claude-opus-5-5": 0.15}
DEFAULT_CAP_USD = 5.0


class BudgetExceeded(Exception):
    """הבקשה הייתה עוברת את תקרת העלות החודשית."""


# ---------------------------------------------------------------- עלות

def _setting(s: Session, key: str, default: Any = None) -> Any:
    """ערך מטבלת settings."""
    from homelib.storage.models import Setting

    row = s.get(Setting, key)
    return default if row is None or row.value is None else row.value


def _put(s: Session, key: str, value: Any) -> None:
    """כתיבה לטבלת settings."""
    from homelib.storage.models import Setting

    row = s.get(Setting, key)
    if row is None:
        s.add(Setting(key=key, value=value))
    else:
        row.value = value


def month_key(today: date | None = None) -> str:
    """המפתח של החודש הנוכחי בטבלת settings."""
    return f"ai.spent.{(today or date.today()):%Y-%m}"


def ai_settings(s: Session) -> dict:
    """ההגדרות של ה-AI והעלות החודשית עד עכשיו."""
    from homelib.core.secrets import get_secret

    has_key = bool(get_secret("ANTHROPIC_API_KEY"))
    model = _setting(s, "ai.model", DEFAULT_MODEL)
    return {"enabled": bool(_setting(s, "ai.enabled", has_key)) and has_key, "has_key": has_key,
            "model": model, "cap_usd": float(_setting(s, "ai.monthly_cap_usd", DEFAULT_CAP_USD)),
            "spent_usd": round(float(_setting(s, month_key(), 0.0)), 4),
            "estimate_usd": ESTIMATE_USD.get(model, 0.1), "max_searches": int(_setting(s, "ai.max_searches", 3))}


def check_budget(s: Session, n: int = 1) -> None:
    """זורקת BudgetExceeded אם n בקשות נוספות עלולות לעבור את התקרה החודשית."""
    st = ai_settings(s)
    if st["spent_usd"] + st["estimate_usd"] * n > st["cap_usd"]:
        raise BudgetExceeded(f"תקרת העלות החודשית ({st['cap_usd']:.2f}$) הייתה נעברת – "
                             f"הוצאו כבר {st['spent_usd']:.2f}$ החודש")


def record_cost(s: Session, usd: float) -> None:
    """מוסיפה עלות לסכום החודשי."""
    _put(s, month_key(), round(float(_setting(s, month_key(), 0.0)) + usd, 6))


def cost_of(model: str, usage: dict) -> float:
    """עלות בקשה לפי usage של התשובה (טוקנים + חיפושים)."""
    pin, pout = PRICES.get(model, PRICES[DEFAULT_MODEL])
    searches = (usage.get("server_tool_use") or {}).get("web_search_requests", 0)
    return (usage.get("input_tokens", 0) * pin + usage.get("output_tokens", 0) * pout) / 1e6 + searches * SEARCH_USD


# ---------------------------------------------------------------- הבקשה

PROMPT = """You are helping catalog a physical book in a home library in Israel.
Identify the exact edition with this {kind}: {code}.
What free catalogs already found (may be partial or wrong): {known}

Search the web (prefer the publisher's site, Israeli bookstores such as Steimatzky / Tzomet Sfarim / Booknet,
the National Library of Israel, Open Library, Google Books). Then answer with ONE JSON object and nothing else:
{{"found": true/false,
  "title": "...", "subtitle": null, "authors": ["..."], "translators": [], "editors": [],
  "publisher": "...", "year": 2005, "edition": null, "pages": 320, "language": "he",
  "series": null, "summary": "two or three sentences in the book's language, in your own words",
  "genres": ["names ONLY from this list: {genres}"],
  "sources": {{"title": "https://...", "authors": "https://...", "publisher": "https://..."}},
  "confidence": 0.0-1.0}}
Write names and titles exactly as printed in the book (Hebrew books in Hebrew). Use null when unsure.
If you cannot identify this exact {kind}, return {{"found": false}}."""


Poster = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]


def _post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
    """POST; מחזירה (קוד, גוף). רשת → ProviderError(offline)."""
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as e:
        raise ProviderError(f"אין חיבור: {e}", offline=True) from e


def _json_object(text: str) -> dict | None:
    """האובייקט JSON הראשון בטקסט (גם בתוך ```json ... ```)."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


class ClaudeProvider:
    """חיפוש עם Claude + web_search.

    Args:
        key: ANTHROPIC_API_KEY.
        model: מזהה המודל.
        max_searches: כמה חיפושים ברשת לכל היותר בבקשה.
        post: פונקציית HTTP (בבדיקות – מדומה).
    """

    name = "ai"
    label = "Claude"
    free = False

    def __init__(self, key: str, model: str = DEFAULT_MODEL, max_searches: int = 3, post: Poster = _post):
        self.key, self.model, self.max_searches, self.post = key, model, max_searches, post

    def lookup(self, code: str, kind: str, known: dict, genres: list[str]) -> BookInfo:
        """מחפשת ספר. מחזירה תמיד BookInfo עם cost_usd (כדי שהעלות תירשם);
        כשהספר לא זוהה – בלי title (BookInfo.empty())."""
        prompt = PROMPT.format(kind="ISBN" if kind == "isbn" else "barcode", code=code,
                               known=json.dumps(known, ensure_ascii=False) if known else "nothing",
                               genres=", ".join(genres))
        body = json.dumps({"model": self.model, "max_tokens": 1500,
                           "tools": [{"type": "web_search_20250305", "name": "web_search",
                                      "max_uses": self.max_searches}],
                           "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
        status, raw = self.post(API, {"x-api-key": self.key, "anthropic-version": "2023-06-01",
                                      "content-type": "application/json", "User-Agent": USER_AGENT}, body, 120.0)
        try:
            res = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            res = {}
        if status in (401, 403):
            raise ProviderError("מפתח Claude נדחה", auth=True)
        if status == 429 or status >= 500:
            raise ProviderError(f"Claude לא זמין כרגע (HTTP {status})", offline=True)
        if status >= 400:
            raise ProviderError((res.get("error") or {}).get("message") or f"HTTP {status}")
        cost = cost_of(self.model, res.get("usage") or {})
        text = "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text")
        citations = [c.get("url") for b in res.get("content", []) if b.get("type") == "text"
                     for c in b.get("citations") or [] if c.get("url")]
        data = _json_object(text) or {}
        if not data.get("found") or not data.get("title"):
            return BookInfo(source=self.name, cost_usd=cost, confidence=0.0)
        allowed = set(genres)
        sources = {k: v for k, v in (data.get("sources") or {}).items() if isinstance(v, str)}
        if citations and "title" not in sources:
            sources["title"] = citations[0]

        def num(v):
            try:
                return int(v) if v not in (None, "") else None
            except (TypeError, ValueError):
                return None

        return BookInfo(
            source=self.name, title=data.get("title"), subtitle=data.get("subtitle"),
            authors=[a for a in data.get("authors") or [] if a], translators=data.get("translators") or [],
            editors=data.get("editors") or [], publisher=data.get("publisher"), year=num(data.get("year")),
            pages=num(data.get("pages")), language=(data.get("language") or None),
            isbn13=code if kind == "isbn" else None, edition=data.get("edition"), summary=data.get("summary"),
            genres=[g for g in data.get("genres") or [] if g in allowed], series=data.get("series"),
            url=sources.get("title"), confidence=float(data.get("confidence") or 0.5), sources=sources,
            cost_usd=cost)
