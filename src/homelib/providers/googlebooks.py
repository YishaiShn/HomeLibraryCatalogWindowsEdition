"""מודול providers.googlebooks – Google Books (חינמי; מפתח מגדיל את המכסה).

בקשה: https://www.googleapis.com/books/v1/volumes?q=isbn:<isbn>[&key=...]
Google מחזיר לפעמים ספרים "דומים" כשאין התאמה מדויקת, ולכן נבדק שה-ISBN
של התוצאה הוא באמת ה-ISBN שחיפשנו.
"""

from __future__ import annotations

from homelib.core.normalize import normalize_isbn
from homelib.providers.base import BookInfo, Provider, get_json, qs, year_of

API = "https://www.googleapis.com/books/v1/volumes"


def _bigger(url: str) -> str:
    """כתובת תמונה של Google בגרסה גדולה יותר ובחיבור מאובטח."""
    url = url.replace("http://", "https://").replace("&edge=curl", "")
    return url.replace("zoom=1", "zoom=0") if "zoom=1" in url else url


class GoogleBooks(Provider):
    """ספק Google Books."""

    name = "googlebooks"
    label = "Google Books"
    key_name = "GOOGLE_BOOKS_API_KEY"

    def lookup_isbn(self, isbn13: str) -> BookInfo | None:
        """ספר לפי ISBN, או None (גם כשהתוצאה היא ספר אחר)."""
        data = get_json(f"{API}?{qs({'q': f'isbn:{isbn13}', 'maxResults': 3, 'key': self.key})}", fetch=self.fetch)
        for item in (data or {}).get("items", []):
            v = item.get("volumeInfo", {})
            ids = {normalize_isbn(i.get("identifier", "")) for i in v.get("industryIdentifiers", [])}
            if isbn13 not in ids:
                continue
            img = v.get("imageLinks") or {}
            covers = [_bigger(img[k]) for k in ("extraLarge", "large", "medium", "thumbnail") if img.get(k)]
            lang = (v.get("language") or "")[:2] or None
            return BookInfo(
                source=self.name, title=v.get("title"), subtitle=v.get("subtitle"), authors=v.get("authors", []),
                publisher=v.get("publisher"), year=year_of(v.get("publishedDate")), pages=v.get("pageCount") or None,
                language="he" if lang == "iw" else lang, isbn13=isbn13, summary=v.get("description"),
                genres=v.get("categories", []), covers=covers, url=v.get("infoLink"), confidence=0.85)
        return None
