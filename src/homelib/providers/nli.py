"""מודול providers.nli – הספרייה הלאומית (Search API, מפתח אישי).

בקשה:
    https://api.nli.org.il/openlibrary/search?api_key=<KEY>&query=any,contains,<isbn>&output_format=json
(תחביר השאילתה: שדה,התאמה,ערך – תיעוד:
https://www.nli.org.il/en/research-and-teach/open-library/search-api).

התשובה היא רשימת רשומות בסגנון JSON-LD עם שדות Dublin Core – מפתחות כמו
"http://purl.org/dc/elements/1.1/title" שערכם רשימה של {"@value": ...}.
התיעוד לא מפרט את מבנה התשובה, ולכן הפענוח סובלני: מזהה שדה לפי סוף שם
המפתח (title / creator / publisher / date / language / format / identifier /
thumbnail), וערך שהוא מחרוזת או {"@value"} או {"@id"}. כשהמבנה יתברר
מול מפתח אמיתי – מספיק לעדכן את _values.

הספרייה הלאומית חזקה במיוחד לספרים בעברית, ולכן היא ראשונה ל-ISBN
ישראלי (978-965).
"""

from __future__ import annotations

import re
from typing import Any

from homelib.core.normalize import normalize_isbn
from homelib.providers.base import BookInfo, Provider, get_json, qs, year_of

API = "https://api.nli.org.il/openlibrary/search"
_LANG = {"heb": "he", "eng": "en", "ara": "ar", "yid": "yi", "rus": "ru", "fre": "fr", "fra": "fr",
         "spa": "es", "ger": "de", "deu": "de", "lat": "la"}


def _values(rec: dict, name: str) -> list[str]:
    """כל הערכים של שדה Dublin Core ברשומה (לפי סוף שם המפתח)."""
    out: list[str] = []
    for key, val in rec.items():
        tail = re.split(r"[/:#]", key)[-1].lower()
        if tail != name:
            continue
        for v in val if isinstance(val, list) else [val]:
            if isinstance(v, dict):
                v = v.get("@value") or v.get("@id")
            if v:
                out.append(str(v).strip())
    return out


def _people(values: list[str]) -> list[str]:
    """שמות אנשים מ-creator: בלי תאריכים ובלי תפקיד ("כהן, משה, 1950- מחבר" → "משה כהן")."""
    out = []
    for v in values:
        v = re.sub(r"\$\$.*", "", v)
        v = re.sub(r",?\s*\d{4}-?(\d{4})?.*$", "", v).strip(" ,.")
        if "," in v:
            last, first = [x.strip() for x in v.split(",", 1)]
            v = f"{first} {last}".strip()
        if v and v not in out:
            out.append(v)
    return out


def _records(data: Any) -> list[dict]:
    """רשימת הרשומות מהתשובה (רשימה ישירה, או בתוך @graph / results)."""
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for k in ("@graph", "results", "records", "items"):
            if isinstance(data.get(k), list):
                return [r for r in data[k] if isinstance(r, dict)]
    return []


class NLI(Provider):
    """ספק הספרייה הלאומית."""

    name = "nli"
    label = "הספרייה הלאומית"
    key_name = "NLI_API_KEY"
    key_required = True

    def lookup_isbn(self, isbn13: str) -> BookInfo | None:
        """ספר לפי ISBN, או None."""
        data = get_json(f"{API}?{qs({'api_key': self.key, 'query': f'any,contains,{isbn13}', 'output_format': 'json'})}",
                        fetch=self.fetch)
        for rec in _records(data):
            ids = {normalize_isbn(re.sub(r"[^0-9Xx]", "", i)) for i in _values(rec, "identifier")}
            if ids and isbn13 not in ids:
                continue
            title = next(iter(_values(rec, "title")), None)
            if not title:
                continue
            title = re.sub(r"\s*/\s*$", "", title.split(" / ")[0]).strip()
            main, _, sub = title.partition(" : ")
            lang = next(iter(_values(rec, "language")), "")[:3].lower()
            pages = next((int(m.group(1)) for f in _values(rec, "format")
                          if (m := re.search(r"(\d+)\s*(עמ|p\b|pages)", f))), None)
            rid = rec.get("@id") or next(iter(_values(rec, "recordid")), None)
            return BookInfo(
                source=self.name, title=main.strip(), subtitle=sub.strip() or None,
                authors=_people(_values(rec, "creator")),
                publisher=next(iter(_values(rec, "publisher")), None),
                year=year_of(next(iter(_values(rec, "date")), None)), pages=pages,
                language=_LANG.get(lang), isbn13=isbn13,
                genres=_values(rec, "subject")[:8], covers=_values(rec, "thumbnail")[:2],
                url=rid if isinstance(rid, str) and rid.startswith("http") else None, confidence=0.9)
        return None
