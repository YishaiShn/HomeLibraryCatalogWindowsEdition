"""מודול core.normalize – נרמול של ISBN, ברקוד, מהדורה ושמות.

תפקיד המודול
------------
אותו ספר או אותו סופר מגיעים בצורות כתיבה שונות: ISBN עם מקפים או בלי,
ISBN-10 או ISBN-13, "מהדורה ראשונה" או "1st ed.", "ג'ון גרישם" עם גרש
רגיל או עם גרש עברי. כדי לזהות כפילויות ולחפש נכון, כל ערך כזה מומר
לצורה אחידה אחת. המודול הזה הוא המקום היחיד שבו כללי ההמרה מוגדרים.

כל הפונקציות כאן טהורות: הן לא ניגשות למסד ולא משנות דבר – רק מקבלות
מחרוזת ומחזירות ערך מנורמל.

סיכום הכללים (תוכנית האב, סעיפים 4.8 ו-5.6)
--------------------------------------------
- ISBN נשמר תמיד כ-13 ספרות. ISBN-10 תקין מומר ל-13 (קידומת 978 וספרת
  ביקורת חדשה). ערך עם ספרת ביקורת שגויה אינו ISBN.
- סריקה שמתחילה ב-978/979 ותקינה = ISBN (והיא גם הברקוד); כל ערך אחר =
  ברקוד בלבד.
- מהדורה מומרת למספר: ספרות, מספרים סודרים בעברית ובאנגלית, או אותיות
  עבריות עם גרש ("מהדורה ב'" = 2).
- שם מנורמל: בלי ניקוד וסימנים דיאקריטיים, אותיות סופיות כרגילות, בלי
  פיסוק, באותיות קטנות, ורווח יחיד בין מילים.
"""

from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------- ISBN וברקוד

_DIGITS_X = re.compile(r"[^0-9Xx]")


def _isbn10_check(first9: str) -> str:
    """מחשבת את ספרת הביקורת של ISBN-10 מתוך 9 הספרות הראשונות.

    שקלול 10..2, שארית מ-11; תוצאה 10 נכתבת "X".
    """
    total = sum((10 - i) * int(d) for i, d in enumerate(first9))
    r = (11 - total % 11) % 11
    return "X" if r == 10 else str(r)


def _ean13_check(first12: str) -> str:
    """מחשבת את ספרת הביקורת של EAN-13 / ISBN-13 מתוך 12 הספרות הראשונות.

    שקלול לסירוגין 1 ו-3, והספרה שמשלימה לכפולה של 10.
    """
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(first12))
    return str((10 - total % 10) % 10)


def is_valid_isbn10(s: str) -> bool:
    """בודקת שמחרוזת נקייה (9 ספרות + ספרה או X) היא ISBN-10 עם ספרת ביקורת נכונה."""
    return bool(re.fullmatch(r"\d{9}[\dX]", s)) and _isbn10_check(s[:9]) == s[9]


def is_valid_ean13(s: str) -> bool:
    """בודקת שמחרוזת של 13 ספרות היא EAN-13 עם ספרת ביקורת נכונה."""
    return bool(re.fullmatch(r"\d{13}", s)) and _ean13_check(s[:12]) == s[12]


def isbn10_to_13(s: str) -> str:
    """ממירה ISBN-10 תקין ל-ISBN-13: קידומת 978 + 9 הספרות + ספרת ביקורת חדשה.

    Example:
        isbn10_to_13("0306406152") → "9780306406157"
    """
    core = "978" + s[:9]
    return core + _ean13_check(core)


def clean_code(raw: str | None) -> str:
    """משאירה רק ספרות ו-X (באות גדולה). "978-965-07-1234-5" → "9789650712345"."""
    return _DIGITS_X.sub("", raw or "").upper()


def normalize_isbn(raw: str | None) -> str | None:
    """מנרמלת ISBN לצורת 13 ספרות.

    Args:
        raw: ISBN כפי שהוקלד או נסרק – עם מקפים, רווחים או בלי.

    Returns:
        str | None: ISBN-13 תקין, או None אם הקלט אינו ISBN-10 תקין ואינו
        ISBN-13 תקין שמתחיל ב-978/979.
    """
    s = clean_code(raw)
    if len(s) == 10 and is_valid_isbn10(s):
        return isbn10_to_13(s)
    if len(s) == 13 and s[:3] in ("978", "979") and is_valid_ean13(s):
        return s
    return None


def normalize_barcode(raw: str | None) -> str | None:
    """משאירה בברקוד ספרות בלבד; מחזירה None אם לא נשארה אף ספרה."""
    s = re.sub(r"\D", "", raw or "")
    return s or None


def classify_scan(raw: str | None) -> tuple[str | None, str | None]:
    """מחליטה אם ערך שנסרק או הוקלד הוא ISBN או ברקוד אחר.

    Args:
        raw: הערך מהסורק או מההקלדה.

    Returns:
        (isbn13, barcode):
        - ISBN תקין (כולל ISBN-10 שהומר) → (isbn13, isbn13) – ב-ISBN, הברקוד
          המודפס על הספר הוא ה-ISBN עצמו;
        - אחרת → (None, ברקוד בספרות בלבד), או (None, None) לקלט ריק.
    """
    isbn = normalize_isbn(raw)
    if isbn:
        return isbn, isbn
    return None, normalize_barcode(raw)


# ---------------------------------------------------------------- מהדורה

_HE_ORDINALS = {
    "ראשונה": 1, "שניה": 2, "שנייה": 2, "שלישית": 3, "רביעית": 4, "חמישית": 5,
    "שישית": 6, "שביעית": 7, "שמינית": 8, "תשיעית": 9, "עשירית": 10,
}
_EN_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
}
_GEMATRIA = {"א": 1, "ב": 2, "ג": 3, "ד": 4, "ה": 5, "ו": 6, "ז": 7, "ח": 8, "ט": 9, "י": 10,
             "כ": 20, "ל": 30, "מ": 40, "נ": 50, "ס": 60, "ע": 70, "פ": 80, "צ": 90, "ק": 100}


def normalize_edition(raw: str | None) -> int | None:
    """ממירה תיאור מהדורה למספר.

    סדר הבדיקות:
    1. ספרות כלשהן בטקסט: "מהד' 3", "1st ed." → 3, 1.
    2. מספר סודר כמילה בעברית או באנגלית: "מהדורה ראשונה", "Second edition".
    3. אותיות עבריות כמספר, רק עם גרש או גרשיים, או כאות בודדת:
       "מהדורה ב'" → 2, "מהד' י\"א" → 11. הדרישה לגרש מונעת ממילה רגילה
       קצרה ("גל") להיחשב מספר.

    Args:
        raw: המהדורה כפי שנכתבה בספר או במקור המידע.

    Returns:
        int | None: מספר המהדורה (חיובי), או None אם לא זוהה מספר
        (למשל "מהדורה מתוקנת").
    """
    if not raw:
        return None
    s = strip_marks(raw).lower()
    m = re.search(r"\d+", s)
    if m:
        n = int(m.group())
        return n if n > 0 else None
    for word, n in {**_HE_ORDINALS, **_EN_ORDINALS}.items():
        if re.search(rf"(?<![\w]){word}(?![\w])", s):
            return n
    # מילה עברית, כולל גרשיים באמצע (י"א) וגרש בסוף (ב')
    tokens = re.findall(r"[א-ת]+(?:['\"׳״][א-ת]+)*['\"׳״]*", raw)
    for tok in reversed(tokens):
        letters = re.sub(r"['\"׳״]", "", tok)
        if letters.startswith("מהד"):
            continue
        marked = letters != tok  # יש גרש/גרשיים → מספר עברי
        if (marked or len(letters) == 1) and 1 <= len(letters) <= 3 and all(ch in _GEMATRIA for ch in letters):
            return sum(_GEMATRIA[ch] for ch in letters)
    return None


# ---------------------------------------------------------------- שמות

_FINALS = str.maketrans("ךםןףץ", "כמנפצ")
_PUNCT = re.compile(r"[\"'`׳״.,\-־–—:;!?()\[\]{}/\\|]+")


def strip_marks(s: str) -> str:
    """מסירה ניקוד, טעמים וסימנים דיאקריטיים: "שָׁלוֹם" → "שלום", "é" → "e".

    מפרקת כל תו לצורת NFKD ומשמיטה את הסימנים המצורפים (combining).
    """
    return "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))


def normalize_name(s: str | None) -> str:
    """מחזירה צורה אחידה של שם, להשוואה ולחיפוש (נשמרת בעמודות *_norm).

    השלבים: הסרת ניקוד וסימנים; אותיות סופיות ← רגילות (ם→מ); אותיות
    קטנות; כל פיסוק (גרש, גרשיים, מקף, מקף עברי, נקודה, פסיק, סוגריים...)
    ← רווח; רווח יחיד בין מילים.

    Example:
        normalize_name("ג׳וֹן גְּרִישַׁם") == normalize_name("ג'ון גרישם") == "ג ונ גרישמ"

    Args:
        s: השם המקורי.

    Returns:
        str: הצורה המנורמלת; מחרוזת ריקה עבור None או מחרוזת ריקה.
    """
    if not s:
        return ""
    s = strip_marks(s).translate(_FINALS).lower()
    s = _PUNCT.sub(" ", s)
    return " ".join(s.split())


def guess_language(s: str | None) -> str | None:
    """מציעה שפה לשם לפי הכתב שבו הוא כתוב.

    סופרת אותיות לפי טווחי Unicode: עברית → he, ערבית → ar, קירילית → ru,
    לטינית → en. הכתב עם הכי הרבה אותיות קובע. זו רק הצעה: יידיש נכתבת
    באותיות עבריות ותזוהה כעברית, וצרפתית/גרמנית יזוהו כאנגלית.

    Returns:
        str | None: קוד שפה, או None אם אין בשם אותיות מוכרות.
    """
    if not s:
        return None
    counts = {"he": 0, "ar": 0, "ru": 0, "en": 0}
    for ch in s:
        o = ord(ch)
        if 0x0590 <= o <= 0x05FF:
            counts["he"] += 1
        elif 0x0600 <= o <= 0x06FF:
            counts["ar"] += 1
        elif 0x0400 <= o <= 0x04FF:
            counts["ru"] += 1
        elif ch.isalpha() and o < 0x0250:
            counts["en"] += 1
    best = max(counts, key=counts.get)
    return best if counts[best] else None
