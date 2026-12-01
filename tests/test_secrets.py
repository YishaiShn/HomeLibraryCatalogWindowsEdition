"""בדיקות למודול homelib.core.secrets – סדר המקורות, פענוח הקובץ ושגיאות."""

import pytest

from homelib.core import secrets


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """מבודדת כל בדיקה: קובץ סודות זמני, בלי משתני סביבה ובלי מאגר סודות."""
    path = tmp_path / "secrets.env"
    monkeypatch.setenv("HOMELIB_SECRETS_FILE", str(path))
    for name in secrets.KNOWN_KEYS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(secrets, "_keychain_get", lambda name: None)
    secrets.reload()
    yield path
    secrets.reload()


def test_parse_file(_isolated):
    """הקובץ מפוענח נכון: הערות, export, מירכאות וערכים ריקים."""
    _isolated.write_text(
        "# הערה\n"
        "ANTHROPIC_API_KEY=sk-test\n"
        "export OPENAI_API_KEY='sk-abc'\n"
        'GOOGLE_BOOKS_API_KEY = "g-key"\n'
        "NLI_API_KEY=\n",
        encoding="utf-8",
    )
    assert secrets.get_secret("ANTHROPIC_API_KEY") == "sk-test"
    assert secrets.get_secret("OPENAI_API_KEY") == "sk-abc"
    assert secrets.get_secret("GOOGLE_BOOKS_API_KEY") == "g-key"
    assert secrets.get_secret("NLI_API_KEY") is None


def test_env_overrides_file(_isolated, monkeypatch):
    """משתנה סביבה גובר על הקובץ."""
    _isolated.write_text("ANTHROPIC_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    assert secrets.get_secret("ANTHROPIC_API_KEY") == "from-env"


def test_keychain_fallback(monkeypatch):
    """כשאין סביבה ואין קובץ – נקרא ממאגר הסודות (מנהל האישורים של Windows)."""
    monkeypatch.setattr(secrets, "_keychain_get", lambda name: "kc-value")
    assert secrets.get_secret("GEMINI_API_KEY") == "kc-value"


def test_missing_file_is_ok():
    """קובץ שלא קיים לא מפיל, והמפתח פשוט חסר."""
    assert secrets.get_secret("ANTHROPIC_API_KEY", "dflt") == "dflt"


def test_require_secret_raises():
    """require_secret זורקת שגיאה עם הסבר בעברית כשהמפתח חסר."""
    with pytest.raises(secrets.MissingSecretError, match="Claude"):
        secrets.require_secret("ANTHROPIC_API_KEY")


def test_status_hides_values(_isolated):
    """status מחזיר רק True/False ולא את הערכים עצמם."""
    _isolated.write_text("NLI_API_KEY=secret\n", encoding="utf-8")
    st = secrets.status()
    assert st["NLI_API_KEY"] is True
    assert st["ANTHROPIC_API_KEY"] is False
    assert "secret" not in repr(st)


def test_no_notion_key():
    """במהדורת Windows אין מפתח Notion – גם לא ככינוי."""
    assert "NOTION_TOKEN" not in secrets.KNOWN_KEYS
    with pytest.raises(KeyError):
        secrets.canonical("notion")
    with pytest.raises(KeyError):
        secrets.canonical("NOTION_TOKEN")


def test_windows_uses_credential_store(monkeypatch):
    """ב-Windows יש מאגר סודות (מנהל האישורים) – מפתח חדש לא נשאר בזיכרון בלבד."""
    monkeypatch.setattr(secrets.sys, "platform", "win32")
    assert secrets._has_keychain() and secrets.storage_kind() == "keychain"
    monkeypatch.setattr(secrets.sys, "platform", "linux")
    assert secrets.storage_kind() == "memory"
