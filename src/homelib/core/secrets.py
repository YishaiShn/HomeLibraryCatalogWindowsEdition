r"""מודול core.secrets – מפתחות API: רשימת המפתחות המוכרים, קריאה, שמירה ומחיקה.

מהדורת Windows: אין סנכרון עם Notion, ולכן גם אין מפתח Notion.

מה נשמר כאן
------------
מפתחות לשירותים חיצוניים – בינה מלאכותית (Claude / OpenAI / Gemini) וספקי
מידע על ספרים (Google Books, הספרייה הלאומית). הרשימה המלאה, עם שם בעברית,
הסבר וכתובת להשגת המפתח – ב-KEYS. KNOWN_KEYS הם שמות המפתחות (אותם שמות
כמו בקובץ secrets.env.example).

איפה המפתחות נשמרים
--------------------
מסך "מפתחות API" באפליקציה (api/keys.py) שומר כל מפתח רק במאגר הסודות של
מערכת ההפעלה:
- ב-Windows: מנהל האישורים של Windows (Credential Manager ← Windows
  Credentials), ברשומה "HomeLibrary" + שם המפתח. הרשומה מוצפנת עם חשבון
  המשתמש של Windows (DPAPI) ונגישה רק לו.
- ב-Mac (להרצת פיתוח): ה-Keychain.
המפתח לא נשמר במסד הנתונים, לא בקבצים בתיקיית הנתונים, לא בגיבויים ולא
בייצוא, ואף נקודת קצה לא מחזירה אותו – רק "מוגדר / לא מוגדר" וארבעת התווים
האחרונים.

הגישה היא דרך הספרייה keyring (ב-Windows: WinVaultKeyring), כך שהמפתח לא
מופיע בשורת פקודה של תהליך אחר.

בקוד ובממשק המקור הזה נקרא "keychain" (שם פנימי קבוע, משותף לשתי
המהדורות); בטקסט שמוצג למשתמש הוא "מנהל האישורים של Windows".

סדר העדיפויות בקריאה
---------------------
1. משתנה סביבה – בשם המפתח (ANTHROPIC_API_KEY), או HOMELIB_SECRET_<שם>.
   לבדיקות ולהרצה זמנית; גובר על הכול.
2. מנהל האישורים – מה שהוזן במסך "מפתחות API" (או ב-homelib keys set).
3. קובץ secrets.env של סביבת הפיתוח (ברירת מחדל
   %USERPROFILE%\Dropbox\HomeLibraryCatalog\secrets.env, או HOMELIB_SECRETS_FILE).
   הקובץ הוא טקסט גלוי, ולכן יש במסך כפתור שמעביר את המפתחות ממנו למנהל
   האישורים ומרוקן אותם בקובץ. באפליקציה הארוזה הקובץ לא נקרא בכלל.

כשאין מאגר סודות (למשל בבדיקות בלינוקס) מפתח שנשמר נשאר בזיכרון בלבד עד
סגירת האפליקציה, ו-set_secret מחזירה "memory" כדי שהממשק יזהיר.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SERVICE = "HomeLibrary"


@dataclass(frozen=True)
class KeySpec:
    """תיאור של מפתח מוכר – לממשק ולהודעות שגיאה.

    Attributes:
        name: שם המפתח (גם שם משתנה הסביבה והחשבון במאגר הסודות).
        label: שם קצר בעברית שמוצג במסך.
        group: קבוצה במסך: "ai" / "books".
        purpose: למה המפתח משמש באפליקציה.
        url: איפה מקבלים מפתח.
        how: הוראות קצרות להשגת המפתח.
        placeholder: איך מפתח כזה נראה בדרך כלל (רמז בשדה ההזנה).
        optional: True כשהשירות עובד גם בלי מפתח (במגבלות).
    """

    name: str
    label: str
    group: str
    purpose: str
    url: str
    how: str
    placeholder: str = ""
    optional: bool = True


KEYS: dict[str, KeySpec] = {k.name: k for k in (
    KeySpec("ANTHROPIC_API_KEY", "Claude (Anthropic)", "ai",
            "חיפוש מידע על ספרים עם בינה מלאכותית (ברירת המחדל), השלמת פרטים בייבוא ברקודים וחילוץ פרטים מקבלות.",
            "https://console.anthropic.com/settings/keys",
            "נכנסים ל-Anthropic Console ← API Keys ← Create Key, ומעתיקים את המפתח.", "sk-ant-…"),
    KeySpec("OPENAI_API_KEY", "OpenAI", "ai",
            "ספק בינה מלאכותית חלופי (אופציונלי).",
            "https://platform.openai.com/api-keys",
            "נכנסים ל-OpenAI Platform ← API keys ← Create new secret key.", "sk-…"),
    KeySpec("GEMINI_API_KEY", "Gemini (Google)", "ai",
            "ספק בינה מלאכותית חלופי (אופציונלי).",
            "https://aistudio.google.com/apikey",
            "נכנסים ל-Google AI Studio ← Get API key ← Create API key.", "AIza…"),
    KeySpec("GOOGLE_BOOKS_API_KEY", "Google Books", "books",
            "חיפוש פרטי ספר לפי ISBN. עובד גם בלי מפתח, אבל עם מכסה יומית נמוכה.",
            "https://console.cloud.google.com/apis/credentials",
            "ב-Google Cloud Console: מפעילים את Books API, ואז APIs & Services ← Credentials ← Create credentials ← API key.",
            "AIza…"),
    KeySpec("NLI_API_KEY", "הספרייה הלאומית", "books",
            "חיפוש בקטלוג הספרייה הלאומית (Search API).",
            "https://www.nli.org.il/en/research-and-teach/open-library/search-api",
            "נרשמים למערכת ה-API של הספרייה הלאומית ומקבלים מפתח אישי.", ""),
)}

#: שמות כל המפתחות המוכרים, לפי סדר התצוגה.
KNOWN_KEYS: tuple[str, ...] = tuple(KEYS)

#: שמות קודמים → השם הקנוני (במהדורת Windows אין כינויים).
ALIASES: dict[str, str] = {}

#: שמות חשבון ישנים שעדיין נקראים (השם הקנוני → הישן). במהדורת Windows אין.
_LEGACY_ACCOUNTS: dict[str, str] = {}

_memory: dict[str, str] = {}
_file_cache: dict[str, str] | None = None
_file_cache_key: tuple[str, float] | None = None


class MissingSecretError(RuntimeError):
    """מפתח שנדרש לפעולה לא הוגדר. ההודעה בעברית ומפנה למסך "מפתחות API"."""

    def __init__(self, name: str):
        spec = KEYS.get(name)
        label = spec.label if spec else name
        super().__init__(f"לא הוגדר מפתח {label}. מזינים אותו במסך \"מפתחות API\" (מנהל).")
        self.name = name


class SecretStoreError(RuntimeError):
    """השמירה או המחיקה במאגר הסודות נכשלה."""


# ---------------------------------------------------------------- שמות

def canonical(name: str) -> str:
    """השם הקנוני של מפתח (שם מוכר; כינויים – ALIASES).

    Raises:
        KeyError: שם שאינו ברשימת המפתחות המוכרים.
    """
    n = ALIASES.get(name, name)
    if n not in KEYS:
        raise KeyError(f"מפתח לא מוכר: {name}")
    return n


# ---------------------------------------------------------------- מאגר הסודות

#: מערכות הפעלה שיש בהן מאגר סודות שהאפליקציה משתמשת בו.
_VAULT_PLATFORMS = ("win32", "darwin")

#: שם המאגר בטקסט למשתמש (הודעות שגיאה).
STORE_LABEL = "מנהל האישורים של Windows" if sys.platform == "win32" else "Keychain"


def _has_keychain() -> bool:
    """האם יש מאגר סודות: מנהל האישורים ב-Windows (או Keychain במק). אחרת – זיכרון בלבד."""
    return sys.platform in _VAULT_PLATFORMS


def _keychain_get(account: str) -> str | None:
    """קריאה ממאגר הסודות; None כשאין פריט או כשאין מאגר הסודות."""
    if not _has_keychain():
        return None
    try:
        import keyring
        return keyring.get_password(SERVICE, account) or None
    except Exception:  # מאגר הסודות נעול / לא זמין – כמו שאין ערך
        return None


def _keychain_set(account: str, value: str) -> None:
    """שמירה (או החלפה) במאגר הסודות.

    Raises:
        SecretStoreError: מאגר הסודות סירב.
    """
    try:
        import keyring
        keyring.set_password(SERVICE, account, value)
    except Exception as e:
        raise SecretStoreError(f"השמירה ב{STORE_LABEL} נכשלה: {e}") from e


def _keychain_delete(account: str) -> None:
    """מחיקה ממאגר הסודות; פריט שלא קיים – לא שגיאה."""
    try:
        import keyring
        from keyring.errors import PasswordDeleteError
        try:
            keyring.delete_password(SERVICE, account)
        except PasswordDeleteError:
            pass
    except Exception as e:
        raise SecretStoreError(f"המחיקה מ{STORE_LABEL} נכשלה: {e}") from e


def storage_kind() -> str:
    """איפה נשמר מפתח חדש: "keychain" (מנהל האישורים של Windows / Keychain), אחרת "memory"."""
    return "keychain" if _has_keychain() else "memory"


# ---------------------------------------------------------------- קובץ secrets.env

def secrets_file() -> Path | None:
    """הנתיב לקובץ secrets.env, או None באפליקציה הארוזה (שם הקובץ לא נקרא)."""
    env = os.environ.get("HOMELIB_SECRETS_FILE")
    if env:
        return Path(env).expanduser()
    if getattr(sys, "frozen", False):
        return None
    return Path.home() / "Dropbox" / "HomeLibraryCatalog" / "secrets.env"


_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def _parse(text: str) -> dict[str, str]:
    """מפענחת קובץ בסגנון .env: שורות NAME=value, הערות (#), export ומירכאות.

    ערך ריק לא נכלל בתוצאה.
    """
    out: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            continue
        value = m.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if value:
            out[m.group(1)] = value
    return out


def _file_values() -> dict[str, str]:
    """הערכים מהקובץ (נקרא מחדש רק כשהקובץ השתנה)."""
    global _file_cache, _file_cache_key
    path = secrets_file()
    if path is None or not path.is_file():
        _file_cache, _file_cache_key = {}, None
        return {}
    key = (str(path), path.stat().st_mtime)
    if _file_cache is None or _file_cache_key != key:
        try:
            _file_cache = _parse(path.read_text(encoding="utf-8"))
        except OSError:
            _file_cache = {}
        _file_cache_key = key
    return _file_cache


def reload() -> None:
    """שוכחת את מה שנקרא מהקובץ ואת המפתחות שבזיכרון (לבדיקות)."""
    global _file_cache, _file_cache_key
    _file_cache, _file_cache_key = None, None
    _memory.clear()


# ---------------------------------------------------------------- קריאה

def _env_value(name: str) -> str | None:
    """הערך ממשתני הסביבה: NAME, או HOMELIB_SECRET_<NAME / כינוי>."""
    names = [name, f"HOMELIB_SECRET_{name}"]
    names += [f"HOMELIB_SECRET_{alias.upper()}" for alias, target in ALIASES.items() if target == name]
    for n in names:
        v = (os.environ.get(n) or "").strip()
        if v:
            return v
    return None


def _stored_value(name: str) -> str | None:
    """הערך ממאגר הסודות (כולל שם חשבון ישן) או מהזיכרון."""
    if name in _memory:
        return _memory[name]
    v = _keychain_get(name)
    if v is None and name in _LEGACY_ACCOUNTS:
        v = _keychain_get(_LEGACY_ACCOUNTS[name])
    return v


def lookup(name: str) -> tuple[str | None, str | None]:
    """הערך והמקור שלו: ("…", "env" / "keychain" / "memory" / "file") או (None, None)."""
    name = canonical(name)
    v = _env_value(name)
    if v:
        return v, "env"
    v = _stored_value(name)
    if v:
        return v, "memory" if name in _memory else "keychain"
    v = _file_values().get(name)
    if v:
        return v, "file"
    return None, None


def get_secret(name: str, default: str | None = None) -> str | None:
    """המפתח בשם name, או default אם לא הוגדר."""
    return lookup(name)[0] or default


def require_secret(name: str) -> str:
    """כמו get_secret, אבל מפתח חסר הוא שגיאה.

    Raises:
        MissingSecretError: עם הסבר בעברית ושם השירות.
    """
    v = get_secret(name)
    if not v:
        raise MissingSecretError(canonical(name))
    return v


def status() -> dict[str, bool]:
    """לכל מפתח מוכר – האם הוגדר (בלי הערכים עצמם)."""
    return {n: bool(get_secret(n)) for n in KNOWN_KEYS}


def mask(value: str) -> str:
    """רמז מוסתר למפתח: ארבעת התווים האחרונים בלבד (••••abcd).

    מפתח קצר מ-12 תווים מוצג כולו מוסתר – כדי לא לחשוף חלק גדול ממנו.
    """
    return "••••" + value[-4:] if len(value) >= 12 else "••••"


def describe(name: str) -> dict:
    """תיאור מפתח לממשק – בלי הערך עצמו.

    Returns:
        dict: name, label, group, purpose, url, how, placeholder, optional,
        configured, source (env / keychain / memory / file / None), hint
        (••••abcd), in_file (יש ערך בקובץ secrets.env), stored (יש ערך
        במאגר הסודות/בזיכרון – גם אם משתנה סביבה גובר עליו).
    """
    spec = KEYS[canonical(name)]
    value, source = lookup(spec.name)
    return {"name": spec.name, "label": spec.label, "group": spec.group, "purpose": spec.purpose,
            "url": spec.url, "how": spec.how, "placeholder": spec.placeholder, "optional": spec.optional,
            "configured": bool(value), "source": source, "hint": mask(value) if value else None,
            "in_file": bool(_file_values().get(spec.name)), "stored": bool(_stored_value(spec.name))}


# ---------------------------------------------------------------- שמירה ומחיקה

def clean(value: str) -> str:
    """מנקה מפתח שהודבק: רווחים, מירכאות ושורה חדשה בקצוות.

    Raises:
        ValueError: ריק, או יש בו רווח / שורה חדשה באמצע (כנראה הודבק משהו אחר).
    """
    v = (value or "").strip().strip("\"'").strip()
    if not v:
        raise ValueError("המפתח ריק")
    if re.search(r"\s", v):
        raise ValueError("במפתח יש רווח או שורה חדשה – כנראה הודבק יותר מהמפתח עצמו")
    if len(v) > 500:
        raise ValueError("המפתח ארוך מדי")
    return v


def set_secret(name: str, value: str) -> str:
    """שומרת (או מחליפה) מפתח. מחזירה איפה נשמר: "keychain" או "memory".

    Raises:
        KeyError: שם לא מוכר.
        ValueError: ערך לא תקין (ראו clean).
        SecretStoreError: מאגר הסודות סירב.
    """
    name, value = canonical(name), clean(value)
    if not _has_keychain():
        _memory[name] = value
        return "memory"
    _keychain_set(name, value)
    _memory.pop(name, None)
    if name in _LEGACY_ACCOUNTS:
        _keychain_delete(_LEGACY_ACCOUNTS[name])
    return "keychain"


def delete_secret(name: str) -> None:
    """מוחקת מפתח ממאגר הסודות ומהזיכרון (לא נוגעת במשתני סביבה ובקובץ).

    Raises:
        SecretStoreError: מאגר הסודות סירב.
    """
    name = canonical(name)
    _memory.pop(name, None)
    if _has_keychain():
        _keychain_delete(name)
        if name in _LEGACY_ACCOUNTS:
            _keychain_delete(_LEGACY_ACCOUNTS[name])


def import_file(clear: bool = True) -> dict:
    """מעבירה את המפתחות מקובץ secrets.env למאגר הסודות.

    Args:
        clear: אחרי שמירה מוצלחת – מרוקנת את הערכים בקובץ (השורה נשארת עם
            "NAME=" וכל ההערות נשמרות), כדי שהמפתחות לא יישארו כטקסט גלוי
            בדיסק.

    Returns:
        dict: imported (שמות שהועברו), skipped (שמות לא מוכרים בקובץ),
        saved_in ("keychain" / "memory"), cleared (האם הקובץ רוקן), file.
    """
    path = secrets_file()
    values = _file_values()
    imported = [n for n in KNOWN_KEYS if values.get(n)]
    skipped = sorted(n for n in values if n not in KEYS)
    saved_in = storage_kind()
    for n in imported:
        set_secret(n, values[n])
    cleared = False
    if clear and imported and path is not None and saved_in == "keychain":
        _clear_file_values(path, set(imported))
        cleared = True
    return {"imported": imported, "skipped": skipped, "saved_in": saved_in, "cleared": cleared,
            "file": str(path) if path else None}


def _clear_file_values(path: Path, names: set[str]) -> None:
    """מרוקנת בקובץ את הערכים של names (NAME=value → NAME=), בלי לגעת בשאר."""
    global _file_cache, _file_cache_key
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    out = []
    for line in lines:
        m = _LINE.match(line)
        if m and m.group(1) in names and not line.lstrip().startswith("#"):
            prefix = "export " if line.lstrip().startswith("export") else ""
            line = f"{prefix}{m.group(1)}=" + ("\n" if line.endswith("\n") else "")
        out.append(line)
    path.write_text("".join(out), encoding="utf-8")
    _file_cache, _file_cache_key = None, None
