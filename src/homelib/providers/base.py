"""מודול providers.base – ממשק אחיד לספקי מידע על ספרים (תוכנית האב, 5.2–5.3).

כל ספק (Open Library, Google Books, הספרייה הלאומית, AI) מחזיר BookInfo –
אותם שדות בדיוק, כדי שאפשר יהיה לשלב כמה ספקים ולהציג לכל שדה מאיפה הגיע.

כאן גם עזר HTTP משותף (get_json) – urllib מהספרייה הסטנדרטית, עם זמן קצוב,
User-Agent מזהה, ושגיאה אחידה (ProviderError) שמבדילה בין "לא נמצא",
"המפתח נדחה" ו"אין חיבור".
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from homelib import __version__

USER_AGENT = f"HomeLibrary/{__version__} (home book catalog; local app)"
TIMEOUT = 12.0

#: השדות של ספר שספק יכול למלא (לפי שמות העמודות של books / הטופס).
INFO_FIELDS = ("title", "subtitle", "authors", "translators", "editors", "publisher", "year", "pages",
               "language", "isbn13", "edition", "summary", "genres", "series")


@dataclass
class BookInfo:
    """מה שספק מצא על ספר אחד.

    Attributes:
        source: שם הספק ("openlibrary", "googlebooks", "nli", "ai").
        title / subtitle / publisher / summary / edition / series: טקסט.
        authors / translators / editors: שמות, לפי הסדר.
        year / pages: מספרים.
        language: קוד ISO 639-1 ("he", "en"), כשידוע.
        isbn13: ה-ISBN כפי שהספק מכיר אותו.
        genres: קטגוריות כפי שהספק נותן אותן (המיפוי לעץ – אחר כך).
        covers: כתובות של תמונות עטיפה, מהגדולה לקטנה.
        url: דף הספר אצל הספק (מקור לבדיקה).
        confidence: 0–1 – כמה הספק בטוח שזה הספר הנכון.
        sources: לכל שדה – כתובת מקור (בעיקר ב-AI).
        cost_usd: עלות הבקשה (AI), אחרת 0.
    """

    source: str
    title: str | None = None
    subtitle: str | None = None
    authors: list[str] = field(default_factory=list)
    translators: list[str] = field(default_factory=list)
    editors: list[str] = field(default_factory=list)
    publisher: str | None = None
    year: int | None = None
    pages: int | None = None
    language: str | None = None
    isbn13: str | None = None
    edition: str | None = None
    summary: str | None = None
    genres: list[str] = field(default_factory=list)
    series: str | None = None
    covers: list[str] = field(default_factory=list)
    url: str | None = None
    confidence: float = 0.8
    sources: dict[str, str] = field(default_factory=dict)
    cost_usd: float = 0.0

    def as_dict(self) -> dict:
        """המילון לשמירה במטמון ובטיוטה."""
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "BookInfo":
        """בחזרה ממילון (מהמטמון); שדות לא מוכרים מושמטים."""
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    def empty(self) -> bool:
        """אין אפילו שם – לא נחשב "נמצא"."""
        return not self.title


class ProviderError(Exception):
    """שגיאה מספק.

    Attributes:
        offline: אין חיבור / השרת לא זמין – כדאי לנסות שוב אחר כך.
        auth: המפתח חסר או נדחה.
    """

    def __init__(self, message: str, offline: bool = False, auth: bool = False):
        super().__init__(message)
        self.offline, self.auth = offline, auth


Fetcher = Callable[[str, dict[str, str], float], tuple[int, bytes]]


def default_fetch(url: str, headers: dict[str, str], timeout: float) -> tuple[int, bytes]:
    """בקשת GET; מחזירה (קוד HTTP, גוף). שגיאות רשת → ProviderError(offline=True)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as e:
        raise ProviderError(f"אין חיבור: {e}", offline=True) from e


def get_json(url: str, headers: dict[str, str] | None = None, *, fetch: Fetcher = default_fetch,
             timeout: float = TIMEOUT) -> Any:
    """GET שמחזירה JSON. 404 → None; 401/403 → ProviderError(auth); 429/5xx → offline."""
    status, body = fetch(url, headers or {}, timeout)
    if status == 404:
        return None
    if status in (401, 403):
        raise ProviderError("המפתח נדחה או חסר", auth=True)
    if status == 429 or status >= 500:
        raise ProviderError(f"השירות לא זמין כרגע (HTTP {status})", offline=True)
    if status >= 400:
        raise ProviderError(f"HTTP {status}")
    try:
        return json.loads(body.decode("utf-8") or "null")
    except (ValueError, UnicodeDecodeError) as e:
        raise ProviderError("תשובה לא תקינה") from e


def qs(params: dict[str, Any]) -> str:
    """פרמטרים לכתובת (מקודדים)."""
    return urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})


def year_of(text: Any) -> int | None:
    """שנה מתוך מחרוזת תאריך חופשית ("2005", "March 2005", "c1999", "תשס\"ה 2005")."""
    import re

    if text is None:
        return None
    m = re.search(r"(1[5-9]\d\d|20\d\d)", str(text))
    return int(m.group(1)) if m else None


class Provider:
    """ספק מידע. כל ספק מממש lookup_isbn.

    Attributes:
        name: מזהה קצר.
        label: שם בעברית לתצוגה.
        key_name: שם המפתח ב-core.secrets (None = לא צריך מפתח).
        key_required: True – בלי מפתח הספק לא פועל.
        free: True – לא עולה כסף.
    """

    name = "base"
    label = "ספק"
    key_name: str | None = None
    key_required = False
    free = True

    def __init__(self, key: str | None = None, fetch: Fetcher = default_fetch):
        self.key, self.fetch = key, fetch

    def available(self) -> bool:
        """האם אפשר להשתמש בספק (יש מפתח, אם הוא נדרש)."""
        return bool(self.key) or not self.key_required

    def lookup_isbn(self, isbn13: str) -> BookInfo | None:
        """מחפשת ספר לפי ISBN-13. None = לא נמצא."""
        raise NotImplementedError
