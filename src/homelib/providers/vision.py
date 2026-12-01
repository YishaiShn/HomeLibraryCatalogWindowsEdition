"""מודול providers.vision – קריאת עמוד מתוך הספר עם בינה מלאכותית ("צילום עמוד").

מצלמים את עמוד הקרדיטים (העמוד עם ©, ה-ISBN, "מהדורה" ו"הדפסה" – בדרך כלל
מאחורי עמוד השער) ו/או את עמוד השער, והמודול שולח את התמונות ל-Claude
(Messages API, בלוקים מסוג image) ומקבל בחזרה את הנתונים שמודפסים בהם:
שנת ההוצאה, המהדורה, מספר ההדפסה ושנת ההדפסה, ISBN, דאנאקוד, שם מקורי
ושפת המקור, מתרגמים ועורכים, הוצאה, סדרה. לכל שדה חוזר גם "evidence" –
הטקסט כפי שהוא מודפס בעמוד ("הדפסה שלישית, 2019") – כדי שאפשר יהיה לבדוק
בעין לפני האישור.

בניגוד לחיפוש ה-AI ברשת (providers.ai) אין כאן חיפוש: המודל רק קורא את
התמונה. העלות (טוקנים בלבד) נרשמת באותה תקרה חודשית (ai.check_budget /
ai.record_cost), עם אותו מפתח (ANTHROPIC_API_KEY) ואותו מודל (ai.model).

מה עושים עם התוצאה – core.page_scan (השוואה לספר, החלה על הספר ועל העותק,
או טיוטה חדשה).

הכנת התמונה (prepare_image)
---------------------------
תמונה מהטלפון היא לרוב גדולה (12MP) ולעתים HEIC. לפני השליחה: סיבוב לפי
EXIF, המרה ל-RGB, הקטנה לצלע ארוכה של PAGE_SIDE פיקסלים (1568 – מעבר לזה
Claude מקטין בעצמו, כך שזה רק מבזבז טוקנים) ושמירה כ-JPEG. HEIC (תמונות
iPhone) נפתח בעזרת pillow-heif – במהדורת Windows היא תלות של החבילה ונארזת
עם האפליקציה; בסביבת Mac בלעדיה – המרה עם הכלי sips שמגיע עם המערכת.
"""

from __future__ import annotations

import base64
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from homelib.providers.ai import API, DEFAULT_MODEL, Poster, _json_object, _post, cost_of
from homelib.providers.base import USER_AGENT, ProviderError

#: הצלע הארוכה של תמונה שנשלחת (פיקסלים).
PAGE_SIDE = 1568
#: הצלע הקצרה המינימלית – מתחת לזה הטקסט לא קריא.
MIN_SIDE = 300
#: כמה תמונות לכל היותר בבקשה אחת (שער + קרדיטים + גב, למשל).
MAX_IMAGES = 4
#: גודל קובץ מקסימלי שמתקבל (לפני הקטנה).
MAX_BYTES = 30 * 1024 * 1024
#: הערכת עלות לבקשה (לבדיקת התקרה), לפי מודל.
ESTIMATE_USD = {"claude-haiku-5-5": 0.005, "claude-sonnet-5-5": 0.03, "claude-opus-5-5": 0.06}

#: השדות שהמודל מתבקש למלא, לפי הסדר.
PAGE_FIELDS = ("title", "subtitle", "original_title", "authors", "translators", "editors", "publisher",
               "year", "edition", "printing_number", "print_year", "isbn13", "danacode", "language",
               "original_language", "series", "series_number")
#: שדות שהם רשימות.
LIST_FIELDS = {"authors", "translators", "editors"}
#: שדות מספריים.
INT_FIELDS = {"year", "printing_number", "print_year"}


class PageImageError(ValueError):
    """הקובץ אינו תמונה שאפשר לקרוא (או קטן / גדול מדי)."""


# ---------------------------------------------------------------- הכנת תמונה

def _open_heic(data: bytes):
    """פותחת HEIC/HEIF: pillow-heif (ב-Windows – תמיד מותקנת), אחרת sips (רק במק). None = אי אפשר."""
    from PIL import Image

    try:
        import pillow_heif  # type: ignore[import-not-found]

        pillow_heif.register_heif_opener()
        return Image.open(io.BytesIO(data))
    except ImportError:
        pass
    if sys.platform != "darwin" or not shutil.which("sips"):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "page.heic", Path(tmp) / "page.jpg"
        src.write_bytes(data)
        r = subprocess.run(["sips", "-s", "format", "jpeg", str(src), "--out", str(dst)],
                           capture_output=True, timeout=60, check=False)
        if r.returncode != 0 or not dst.exists():
            return None
        return Image.open(io.BytesIO(dst.read_bytes()))


def _is_heic(data: bytes) -> bool:
    """האם הבתים הם קובץ HEIC/HEIF (לפי ה-ftyp שבתחילת הקובץ)."""
    return data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim")


def prepare_image(data: bytes) -> bytes:
    """מכינה תמונת עמוד לשליחה: סיבוב לפי EXIF, RGB, הקטנה ל-PAGE_SIDE, JPEG.

    Args:
        data: הקובץ כפי שהועלה (JPEG / PNG / WebP / HEIC...).

    Returns:
        בתים של JPEG.

    Raises:
        PageImageError: לא תמונה, HEIC שאי אפשר לפתוח, קטנה מדי או גדולה מדי.
    """
    if len(data) > MAX_BYTES:
        raise PageImageError("התמונה גדולה מדי (עד 30MB)")
    try:
        from PIL import Image, ImageOps
    except ImportError as e:  # pragma: no cover
        raise PageImageError("חסרה הספרייה Pillow (uv pip install -e .)") from e
    img = None
    if _is_heic(data):
        img = _open_heic(data)
        if img is None:
            raise PageImageError("אי אפשר לפתוח HEIC כאן – שמרו את התמונה כ-JPEG (או התקינו pillow-heif)")
    try:
        img = img or Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        img.load()
    except Exception as e:  # noqa: BLE001 - כל כשל בפתיחה = לא תמונה
        raise PageImageError("הקובץ אינו תמונה") from e
    if min(img.size) < MIN_SIDE:
        raise PageImageError("התמונה קטנה מדי – הטקסט לא יהיה קריא")
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, "white")
        rgba = img.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[-1])
        img = bg
    img = img.convert("RGB")
    img.thumbnail((PAGE_SIDE, PAGE_SIDE))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue()


# ---------------------------------------------------------------- שנה עברית

_GEMATRIA = {"א": 1, "ב": 2, "ג": 3, "ד": 4, "ה": 5, "ו": 6, "ז": 7, "ח": 8, "ט": 9, "י": 10, "כ": 20, "ך": 20,
             "ל": 30, "מ": 40, "ם": 40, "נ": 50, "ן": 50, "ס": 60, "ע": 70, "פ": 80, "ף": 80, "צ": 90, "ץ": 90,
             "ק": 100, "ר": 200, "ש": 300, "ת": 400}
_HEB_YEAR = re.compile(r"(?<![א-ת])(?:ה['׳]?)?(ת[רשת][א-צ]?[\"״][א-ת])(?![א-ת])")


def hebrew_year(text: str | None) -> int | None:
    """שנה לועזית מתוך שנה עברית בטקסט ("תשע\"ט" / "ה'תשפ\"ג") – None אם אין.

    השנה העברית מתחילה בסתיו, ולכן תשע"ט = ספטמבר 2018 עד ספטמבר 2019. ספרים
    מציינים בדרך כלל את השנה העברית שרובה חופפת לשנה הלועזית, ולכן ההמרה היא
    שנה עברית − 3760 (תשע"ט = 5779 → 2019). רק שנים 5600–5899 (1840–2139)
    מזוהות, כדי לא לבלבל עם מילים רגילות.
    """
    if not text:
        return None
    m = _HEB_YEAR.search(text)
    if not m:
        return None
    total = sum(_GEMATRIA.get(ch, 0) for ch in m.group(1))
    return 5000 + total - 3760


# ---------------------------------------------------------------- התוצאה

@dataclass
class PageResult:
    """מה שנקרא מהעמוד.

    Attributes:
        fields: לכל שדה שנמצא – {"value": ..., "evidence": "הטקסט כפי שמודפס"}.
            editors – רשימת {"name", "role"}; שאר הרשימות – מחרוזות.
        page_kind: "copyright" (עמוד קרדיטים) / "title" (עמוד שער) / "other".
        confidence: 0–1 – כמה הקריאה ודאית (תמונה מטושטשת → נמוך).
        notes: הערה קצרה מהמודל (למשל "חלק מהעמוד חתוך").
        cost_usd: עלות הבקשה.
        model: המודל שקרא.
    """

    fields: dict[str, dict] = field(default_factory=dict)
    page_kind: str | None = None
    confidence: float = 0.0
    notes: str | None = None
    cost_usd: float = 0.0
    model: str | None = None

    def as_dict(self) -> dict:
        """מילון לתשובת API ולשמירה בטיוטה."""
        return asdict(self)

    def value(self, name: str) -> Any:
        """הערך של שדה (None אם לא נמצא)."""
        return (self.fields.get(name) or {}).get("value")

    def empty(self) -> bool:
        """לא נמצא אף שדה."""
        return not self.fields


PROMPT = """These are photos of pages from a physical book in a home library in Israel – usually the copyright /
credits page (the page with ©, ISBN, edition and printing details) and/or the title page.
{known}
Read ONLY what is printed in the images; do not guess and do not use outside knowledge.

Conventions to watch for (Hebrew books):
- "מהדורה ראשונה/שנייה..." or "מהדורה 2" = the edition. Copy it as printed.
- "הדפסה שלישית" / "הדפסה 3" / "דפוס" = the printing number. A printer's key line such as "10 9 8 7 6 5 4 3 2 1"
  or "2019 2018 2017": the LOWEST number in the number row is the printing; in a year row, the lowest year is the
  print year.
- The year the edition was published is usually the © year next to the publisher or the Hebrew edition
  (e.g. "© כל הזכויות שמורות לכנרת, 2005"). The original foreign copyright (© 1992 by the author) is NOT that
  year – it belongs to the original work.
- Hebrew years (תשע"ט, ה'תשפ"ג): convert to the Gregorian year = Hebrew year − 3760 (תשע"ט = 5779 → 2019), and
  keep the Hebrew text in "evidence".
- "תורגם מאנגלית" / "מאנגלית:" + name = translator and original language; "שם המקור:" / "Original title:" = the
  original title, written exactly as printed (often in Latin letters).
- "עריכה:", "עריכה ספרותית:", "עריכת תרגום:", "עריכה לשונית:" = editors with roles
  עורך / עורך ספרותי / עורך תרגום / עורך לשון. Designers, typesetters and cover artists are NOT editors.
- "דאנאקוד" / "Danacode" (e.g. 32-12345) = danacode. If several ISBNs are printed, pick the one for this binding
  when it is marked, otherwise the first one.
- If the print year is not stated separately, leave print_year null (do not copy the edition year).

Answer with ONE JSON object and nothing else:
{{"page_kind": "copyright" | "title" | "other",
  "fields": {{
    "title": {{"value": "...", "evidence": "text as printed"}},
    "subtitle": ..., "original_title": ..., "authors": {{"value": ["..."], "evidence": "..."}},
    "translators": {{"value": ["..."], "evidence": "..."}},
    "editors": {{"value": [{{"name": "...", "role": "עורך ספרותי"}}], "evidence": "..."}},
    "publisher": ..., "year": {{"value": 2005, "evidence": "..."}}, "edition": ..., "printing_number": ...,
    "print_year": ..., "isbn13": ..., "danacode": ..., "language": {{"value": "he", "evidence": "..."}},
    "original_language": {{"value": "en", "evidence": "..."}}, "series": ..., "series_number": ...}},
  "confidence": 0.0-1.0,
  "notes": "one short sentence in Hebrew if something was unreadable or ambiguous, else null"}}
Leave out any field that is not printed in the images. Languages are ISO 639-1 codes. Names and titles exactly as
printed (Hebrew in Hebrew). If the images are not book pages or nothing is readable, return {{"fields": {{}}}}."""


def _clean_int(v: Any) -> int | None:
    """מספר שלם מערך חופשי ("3", "שלישית" לא נתמך → None)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    m = re.search(r"\d+", str(v or ""))
    return int(m.group(0)) if m else None


def _clean(name: str, raw: Any) -> dict | None:
    """מנקה שדה אחד מתשובת המודל. None = לזרוק את השדה."""
    if not isinstance(raw, dict):
        raw = {"value": raw}
    value, evidence = raw.get("value"), raw.get("evidence")
    evidence = str(evidence).strip()[:300] if evidence else None
    if name in LIST_FIELDS:
        items = value if isinstance(value, list) else [value] if value else []
        if name == "editors":
            out = []
            for it in items:
                if isinstance(it, dict) and str(it.get("name") or "").strip():
                    out.append({"name": str(it["name"]).strip(), "role": str(it.get("role") or "עורך").strip()})
                elif isinstance(it, str) and it.strip():
                    out.append({"name": it.strip(), "role": "עורך"})
            value = out
        else:
            value = [str(x).strip() for x in items if isinstance(x, str) and x.strip()]
        return {"value": value, "evidence": evidence} if value else None
    if name in INT_FIELDS:
        n = _clean_int(value)
        if n is None and name in ("year", "print_year"):
            n = hebrew_year(evidence)
        if n is None:
            return None
        if name in ("year", "print_year") and not 1450 <= n <= 2100:
            return None
        if name == "printing_number" and not 1 <= n <= 500:
            return None
        return {"value": n, "evidence": evidence}
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    value = str(value).strip()
    if name in ("language", "original_language"):
        value = value.lower()[:3]
    return {"value": value, "evidence": evidence}


def parse_answer(text: str) -> tuple[dict[str, dict], str | None, float, str | None]:
    """מפרקת את תשובת המודל ל-(fields, page_kind, confidence, notes)."""
    data = _json_object(text) or {}
    fields = {}
    for name in PAGE_FIELDS:
        raw = (data.get("fields") or {}).get(name)
        if raw is None:
            continue
        cleaned = _clean(name, raw)
        if cleaned:
            fields[name] = cleaned
    try:
        conf = max(0.0, min(1.0, float(data.get("confidence") or 0.0)))
    except (TypeError, ValueError):
        conf = 0.0
    notes = data.get("notes") if isinstance(data.get("notes"), str) else None
    return fields, data.get("page_kind"), conf, notes


class PageReader:
    """קורא עמודי ספר עם Claude (תמונות → שדות).

    Args:
        key: ANTHROPIC_API_KEY.
        model: מזהה המודל (ההגדרה ai.model).
        post: פונקציית HTTP (בבדיקות – מדומה).
    """

    name = "page"
    label = "צילום עמוד"

    def __init__(self, key: str, model: str = DEFAULT_MODEL, post: Poster = _post):
        self.key, self.model, self.post = key, model, post

    def read(self, images: list[bytes], known: dict | None = None) -> PageResult:
        """שולחת את התמונות ומחזירה מה שנקרא. תמיד עם cost_usd (כדי שהעלות תירשם).

        Args:
            images: תמונות שכבר עברו prepare_image (JPEG), 1 עד MAX_IMAGES.
            known: מה שכבר ידוע על הספר (שם, ISBN) – עוזר למודל לזהות את העמוד,
                אבל הוא מתבקש לא להעתיק משם.

        Raises:
            ValueError: אין תמונות / יותר מדי.
            ProviderError: מפתח נדחה (auth), אין חיבור או עומס (offline), שגיאה אחרת.
        """
        if not images:
            raise ValueError("לא נבחרה תמונה")
        if len(images) > MAX_IMAGES:
            raise ValueError(f"עד {MAX_IMAGES} תמונות בכל פעם")
        known_txt = (f"For reference only, the catalog already has: {json.dumps(known, ensure_ascii=False)}."
                     if known else "")
        content: list[dict] = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                             "data": base64.b64encode(img).decode("ascii")}}
                               for img in images]
        content.append({"type": "text", "text": PROMPT.format(known=known_txt)})
        body = json.dumps({"model": self.model, "max_tokens": 1500,
                           "messages": [{"role": "user", "content": content}]}).encode("utf-8")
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
        fields, kind, conf, notes = parse_answer(text)
        return PageResult(fields=fields, page_kind=kind, confidence=conf, notes=notes, cost_usd=cost,
                          model=self.model)


__all__ = ["MAX_IMAGES", "PAGE_FIELDS", "PageImageError", "PageReader", "PageResult", "hebrew_year",
           "parse_answer", "prepare_image"]
