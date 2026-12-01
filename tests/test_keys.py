"""בדיקות למודול "מפתחות API": core.secrets (מאגר סודות מדומה), api/keys ו-providers/keycheck.

הבדיקות לא נוגעות במאגר האמיתי (מנהל האישורים של Windows): _has_keychain מוחלף ב-True, ושלוש
פונקציות הגישה (_keychain_get/_set/_delete) מוחלפות במילון בזיכרון.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from homelib.api.app import create_app
from homelib.bootstrap import init_catalog
from homelib.core import secrets
from homelib.core.users import create_user, ensure_admin
from homelib.providers import keycheck

SECRET = "sk-ant-api03-TOPSECRET-0123456789abcd"


@pytest.fixture()
def keychain(tmp_path, monkeypatch):
    """מאגר סודות מדומה (מילון), קובץ secrets.env זמני ובלי משתני סביבה."""
    store: dict[str, str] = {}
    monkeypatch.setenv("HOMELIB_SECRETS_FILE", str(tmp_path / "secrets.env"))
    for n in secrets.KNOWN_KEYS:
        monkeypatch.delenv(n, raising=False)
        monkeypatch.delenv(f"HOMELIB_SECRET_{n}", raising=False)
    monkeypatch.setattr(secrets, "_has_keychain", lambda: True)
    monkeypatch.setattr(secrets, "_keychain_get", lambda a: store.get(a))
    monkeypatch.setattr(secrets, "_keychain_set", lambda a, v: store.__setitem__(a, v))
    monkeypatch.setattr(secrets, "_keychain_delete", lambda a: store.pop(a, None))
    secrets.reload()
    yield store
    secrets.reload()


@pytest.fixture()
def client(tmp_path, keychain):
    """לקוח מחובר כמנהל, ועוד פרופיל "דנה" (חברת בית)."""
    catalog = init_catalog(tmp_path / "data")
    with catalog.sessions() as s:
        create_user(s, ensure_admin(s), "דנה")
        s.commit()
    c = TestClient(create_app(catalog))
    c.headers["Authorization"] = "Bearer " + c.post("/api/login", json={"user_id": 1}).json()["token"]
    c.catalog = catalog
    return c


def _login(c: TestClient, name: str) -> TestClient:
    """לקוח נוסף מחובר לפרופיל בשם name."""
    other = TestClient(c.app)
    uid = next(p["id"] for p in other.get("/api/profiles").json() if p["name"] == name)
    other.headers["Authorization"] = "Bearer " + other.post("/api/login", json={"user_id": uid}).json()["token"]
    return other


# ---------------------------------------------------------------- core.secrets

def test_set_get_delete_keychain(keychain):
    """שמירה הולכת למאגר הסודות בשם המפתח, נקראת ממנו ונמחקת."""
    assert secrets.set_secret("ANTHROPIC_API_KEY", f"  {SECRET}\n") == "keychain"
    assert keychain == {"ANTHROPIC_API_KEY": SECRET}
    assert secrets.lookup("ANTHROPIC_API_KEY") == (SECRET, "keychain")
    secrets.delete_secret("ANTHROPIC_API_KEY")
    assert secrets.get_secret("ANTHROPIC_API_KEY") is None and keychain == {}


def test_priority_env_keychain_file(keychain, monkeypatch):
    """סביבה > מנהל האישורים > קובץ: מה שהוזן באפליקציה גובר על secrets.env."""
    secrets.secrets_file().write_text("GEMINI_API_KEY=from-file\n", encoding="utf-8")
    assert secrets.lookup("GEMINI_API_KEY") == ("from-file", "file")
    secrets.set_secret("GEMINI_API_KEY", "from-keychain")
    assert secrets.lookup("GEMINI_API_KEY") == ("from-keychain", "keychain")
    monkeypatch.setenv("GEMINI_API_KEY", "from-env")
    assert secrets.lookup("GEMINI_API_KEY") == ("from-env", "env")


def test_clean_and_unknown(keychain):
    """ערך ריק / עם רווח באמצע נדחה; שם לא מוכר נדחה."""
    for bad in ("", "   ", "abc def", "abc\ndef"):
        with pytest.raises(ValueError):
            secrets.set_secret("NLI_API_KEY", bad)
    with pytest.raises(KeyError):
        secrets.set_secret("SOMETHING_ELSE", "x")
    assert secrets.clean('"quoted-key"') == "quoted-key"


def test_mask_and_describe_hide_value(keychain):
    """התיאור לא כולל את המפתח – רק ארבעה תווים אחרונים, ולמפתח קצר אף לא אותם."""
    secrets.set_secret("ANTHROPIC_API_KEY", SECRET)
    d = secrets.describe("ANTHROPIC_API_KEY")
    assert d["configured"] and d["hint"] == "••••abcd" and d["source"] == "keychain"
    assert SECRET not in repr(d) and "TOPSECRET" not in repr(d)
    assert secrets.mask("short") == "••••"


def test_memory_without_keychain(keychain, monkeypatch):
    """בלי מאגר סודות (לא Windows) – נשמר בזיכרון ומדווח "memory"."""
    monkeypatch.setattr(secrets, "_has_keychain", lambda: False)
    assert secrets.set_secret("OPENAI_API_KEY", "sk-proj-123") == "memory"
    assert secrets.lookup("OPENAI_API_KEY") == ("sk-proj-123", "memory") and keychain == {}


def test_import_file_moves_and_clears(keychain):
    """העברה מ-secrets.env למאגר הסודות: הערכים עוברים, השורות וההערות נשארות, הערכים מרוקנים."""
    f = secrets.secrets_file()
    f.write_text("# הערה\nANTHROPIC_API_KEY=sk-a\nexport GEMINI_API_KEY='AIza_b'\nNLI_API_KEY=\nNOTION_TOKEN=ntn_x\n",
                 encoding="utf-8")
    r = secrets.import_file()
    assert r["imported"] == ["ANTHROPIC_API_KEY", "GEMINI_API_KEY"] and r["skipped"] == ["NOTION_TOKEN"]
    assert r["cleared"] and keychain == {"ANTHROPIC_API_KEY": "sk-a", "GEMINI_API_KEY": "AIza_b"}
    assert f.read_text(encoding="utf-8") == "# הערה\nANTHROPIC_API_KEY=\nexport GEMINI_API_KEY=\nNLI_API_KEY=\nNOTION_TOKEN=ntn_x\n"
    assert secrets.lookup("GEMINI_API_KEY") == ("AIza_b", "keychain")


def test_missing_secret_message(keychain):
    """require_secret – הודעה בעברית עם שם השירות ומסך "מפתחות API"."""
    with pytest.raises(secrets.MissingSecretError, match="Google Books.*מפתחות API"):
        secrets.require_secret("GOOGLE_BOOKS_API_KEY")


# ---------------------------------------------------------------- API

def test_api_list_put_delete(client, keychain):
    """רשימה, שמירה ומחיקה דרך ה-API; המפתח לא מוחזר ולא נשמר במסד."""
    keys = client.get("/api/keys").json()
    assert [k["name"] for k in keys["keys"]] == list(secrets.KNOWN_KEYS)
    assert keys["storage"] == "keychain" and not any(k["configured"] for k in keys["keys"])

    r = client.put("/api/keys/ANTHROPIC_API_KEY", json={"value": SECRET})
    assert r.status_code == 200 and r.json()["saved_in"] == "keychain" and r.json()["hint"] == "••••abcd"
    assert keychain["ANTHROPIC_API_KEY"] == SECRET
    listed = client.get("/api/keys")
    assert "TOPSECRET" not in listed.text and "TOPSECRET" not in r.text
    for f in client.catalog.paths.root.rglob("*"):
        if f.is_file():
            assert b"TOPSECRET" not in f.read_bytes(), f"המפתח נמצא בקובץ {f}"

    assert client.put("/api/keys/ANTHROPIC_API_KEY", json={"value": "a b"}).status_code == 400
    assert client.put("/api/keys/NOPE", json={"value": "x"}).status_code == 404
    d = client.delete("/api/keys/ANTHROPIC_API_KEY").json()
    assert not d["configured"] and keychain == {}


def test_api_member_sees_only_status(client, keychain):
    """מי שאינו מנהל רואה רק "מוגדר / לא", ולא יכול לשנות או לבדוק."""
    client.put("/api/keys/GOOGLE_BOOKS_API_KEY", json={"value": "AIza1234567890abcdef"})
    dana = _login(client, "דנה")
    keys = dana.get("/api/keys").json()
    gb = next(k for k in keys["keys"] if k["name"] == "GOOGLE_BOOKS_API_KEY")
    assert gb == {"name": "GOOGLE_BOOKS_API_KEY", "label": "Google Books", "group": "books", "configured": True}
    assert "storage" not in keys
    assert dana.put("/api/keys/GOOGLE_BOOKS_API_KEY", json={"value": "x"}).status_code == 403
    assert dana.delete("/api/keys/GOOGLE_BOOKS_API_KEY").status_code == 403
    assert dana.post("/api/keys/GOOGLE_BOOKS_API_KEY/test").status_code == 403
    assert dana.post("/api/keys/import-file").status_code == 403


def test_api_test_and_import(client, keychain, monkeypatch):
    """בדיקת חיבור (עם מפתח שמור או לפני שמירה) והעברה מהקובץ."""
    seen = []
    monkeypatch.setattr(keycheck, "check_key", lambda n, v: seen.append((n, v)) or {"ok": True, "message": "תקין"})
    assert client.post("/api/keys/NLI_API_KEY/test").status_code == 400
    assert client.post("/api/keys/NLI_API_KEY/test", json={"value": " nli-candidate "}).json()["ok"]
    client.put("/api/keys/NLI_API_KEY", json={"value": "nli-stored"})
    client.post("/api/keys/NLI_API_KEY/test")
    assert seen == [("NLI_API_KEY", "nli-candidate"), ("NLI_API_KEY", "nli-stored")]

    secrets.secrets_file().write_text("OPENAI_API_KEY=sk-from-file\n", encoding="utf-8")
    assert client.get("/api/keys").json()["file"]["with_values"] == 1
    r = client.post("/api/keys/import-file", json={}).json()
    assert r["imported"] == ["OPENAI_API_KEY"] and r["cleared"]
    assert client.get("/api/keys").json()["file"]["with_values"] == 0


def test_no_notion_endpoints(client):
    """במהדורת Windows אין נקודות קצה של סנכרון Notion, ואין מפתח Notion."""
    assert client.get("/api/sync/status").status_code == 404
    assert client.put("/api/keys/NOTION_TOKEN", json={"value": "ntn_abcdefghijklmnop"}).status_code == 404
    assert all(k["group"] != "notion" for k in client.get("/api/keys").json()["keys"])


# ---------------------------------------------------------------- keycheck

@pytest.mark.parametrize("code,ok,word", [(200, True, "תקין"), (401, False, "דחה"), (400, False, "דחה"),
                                          (403, False, "הרשאה"), (429, True, "יותר מדי"), (503, False, "503")])
def test_keycheck_codes(code, ok, word):
    """קודי HTTP → הודעה בעברית; המפתח נשלח בכותרת ולא בכתובת."""
    reqs = []
    r = keycheck.check_key("ANTHROPIC_API_KEY", SECRET, opener=lambda req, t: reqs.append(req) or code)
    assert r["ok"] is ok and word in r["message"]
    assert SECRET not in reqs[0].full_url and reqs[0].get_header("X-api-key") == SECRET


def test_keycheck_offline_and_every_key():
    """בלי רשת – "אין חיבור"; ולכל מפתח מוכר יש בדיקה."""
    def boom(req, t):
        raise OSError("down")
    assert "אין חיבור" in keycheck.check_key("GEMINI_API_KEY", "x", opener=boom)["message"]
    for n in secrets.KNOWN_KEYS:
        assert keycheck.check_key(n, "k", opener=lambda req, t: 200)["ok"]
