"""מודול providers.openlibrary – Open Library (חינמי, בלי מפתח).

בקשה: https://openlibrary.org/api/books?bibkeys=ISBN:<isbn>&format=json&jscmd=data
מחזירה שם, כותר משנה, מחברים, הוצאות, תאריך הוצאה, מספר עמודים, נושאים
וכתובות עטיפה. עטיפה לפי ISBN אפשר לבקש גם ישירות:
https://covers.openlibrary.org/b/isbn/<isbn>-L.jpg?default=false
(404 כשאין – בלי תמונת "אין עטיפה" אפורה).
"""

from __future__ import annotations

from homelib.providers.base import BookInfo, Provider, get_json, qs, year_of

API = "https://openlibrary.org/api/books"


class OpenLibrary(Provider):
    """ספק Open Library."""

    name = "openlibrary"
    label = "Open Library"

    def lookup_isbn(self, isbn13: str) -> BookInfo | None:
        """ספר לפי ISBN, או None."""
        data = get_json(f"{API}?{qs({'bibkeys': f'ISBN:{isbn13}', 'format': 'json', 'jscmd': 'data'})}",
                        fetch=self.fetch)
        rec = (data or {}).get(f"ISBN:{isbn13}")
        if not rec:
            return None
        cover = rec.get("cover") or {}
        covers = [c for c in (cover.get("large"), cover.get("medium")) if c]
        covers.append(f"https://covers.openlibrary.org/b/isbn/{isbn13}-L.jpg?default=false")
        pages = rec.get("number_of_pages")
        return BookInfo(
            source=self.name, title=rec.get("title"), subtitle=rec.get("subtitle"),
            authors=[a["name"] for a in rec.get("authors", []) if a.get("name")],
            publisher=next((p["name"] for p in rec.get("publishers", []) if p.get("name")), None),
            year=year_of(rec.get("publish_date")), pages=int(pages) if pages else None, isbn13=isbn13,
            genres=[s["name"] for s in rec.get("subjects", [])[:8] if s.get("name")],
            covers=list(dict.fromkeys(covers)), url=rec.get("url"), confidence=0.85)
