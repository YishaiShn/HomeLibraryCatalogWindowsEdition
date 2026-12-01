"""מודול providers.keycheck – "בדיקת חיבור" למפתח API: האם השירות מקבל אותו.

לכל מפתח מוכר (core.secrets.KEYS) יש בקשה קלה אחת, שלא עולה כסף ולא משנה
דבר אצל השירות:
- Claude      – GET https://api.anthropic.com/v1/models
- OpenAI      – GET https://api.openai.com/v1/models
- Gemini      – GET https://generativelanguage.googleapis.com/v1beta/models
- Google Books – חיפוש ISBN אחד ב-https://www.googleapis.com/books/v1/volumes
- הספרייה הלאומית – חיפוש אחד ב-https://api.nli.org.il/openlibrary/search
  (שם המפתח חייב להיות בכתובת – כך ה-API שלהם בנוי)

המפתח נשלח בכותרת (חוץ מהספרייה הלאומית) ולא נרשם בשום מקום. התוצאה היא
{"ok": bool, "message": "..."} בעברית: תקין / המפתח נדחה / אין הרשאה / אין
חיבור לאינטרנט.

בלי ספריות חיצוניות – urllib מהספרייה הסטנדרטית.
"""

from __future__ import annotations

import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from homelib.core.secrets import KEYS, canonical

TIMEOUT = 15.0

#: (method, url, headers) לכל מפתח; הפונקציה מקבלת את המפתח.
_REQUESTS: dict[str, Callable[[str], tuple[str, dict[str, str]]]] = {
    "ANTHROPIC_API_KEY": lambda k: ("https://api.anthropic.com/v1/models?limit=1",
                                    {"x-api-key": k, "anthropic-version": "2023-06-01"}),
    "OPENAI_API_KEY": lambda k: ("https://api.openai.com/v1/models", {"Authorization": f"Bearer {k}"}),
    "GEMINI_API_KEY": lambda k: ("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                                 {"x-goog-api-key": k}),
    "GOOGLE_BOOKS_API_KEY": lambda k: ("https://www.googleapis.com/books/v1/volumes?q=isbn:9780385504201&maxResults=1",
                                       {"x-goog-api-key": k}),
    "NLI_API_KEY": lambda k: ("https://api.nli.org.il/openlibrary/search?" + urllib.parse.urlencode(
        {"api_key": k, "query": "title,contains,ירושלים", "result_page": 1, "output_format": "json"}), {}),
}

Opener = Callable[[urllib.request.Request, float], int]


def _default_open(req: urllib.request.Request, timeout: float) -> int:
    """שולחת את הבקשה ומחזירה את קוד ה-HTTP (גם לשגיאות 4xx/5xx)."""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return res.status
    except urllib.error.HTTPError as e:
        return e.code


def check_key(name: str, value: str, opener: Opener = _default_open) -> dict:
    """בודקת שהשירות מקבל את המפתח.

    Args:
        name: שם המפתח (או כינוי).
        value: המפתח לבדיקה.
        opener: שולח הבקשות (בבדיקות – מדומה שמחזיר קוד HTTP).

    Returns:
        dict: ok, message (בעברית), status (קוד HTTP, או 0 כשלא הייתה תשובה).
    """
    name = canonical(name)
    label = KEYS[name].label
    url, headers = _REQUESTS[name](value)
    req = urllib.request.Request(url, method="GET", headers={"Accept": "application/json",
                                                             "User-Agent": "HomeLibrary", **headers})
    try:
        code = opener(req, TIMEOUT)
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError):
        return {"ok": False, "status": 0, "message": f"אין חיבור ל-{label} – בדקו את החיבור לאינטרנט ונסו שוב"}
    if 200 <= code < 300:
        return {"ok": True, "status": code, "message": f"{label} קיבל את המפתח – החיבור תקין"}
    if code in (400, 401) or (code == 403 and name in ("NLI_API_KEY", "GEMINI_API_KEY", "GOOGLE_BOOKS_API_KEY")):
        return {"ok": False, "status": code, "message": f"{label} דחה את המפתח – כנראה הוא שגוי, בוטל או הועתק חלקית"}
    if code == 403:
        return {"ok": False, "status": code, "message": f"המפתח מוכר ל-{label}, אבל אין לו הרשאה לפעולה הזו"}
    if code == 429:
        return {"ok": True, "status": code, "message": f"{label} קיבל את המפתח, אבל כרגע יש יותר מדי בקשות – נסו שוב מאוחר יותר"}
    return {"ok": False, "status": code, "message": f"{label} החזיר שגיאה {code} – נסו שוב מאוחר יותר"}
