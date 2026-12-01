"""בדיקות "צילום עמוד": הכנת תמונה, שנה עברית, פירוק תשובת המודל, השוואה לספר
והחלה על הספר ועל העותק, טיוטות, ונקודות הקצה.

ה-AI מדומה: FakeReader מחזיר PageResult מוכן, ו-fake_post מחזיר תשובת Messages
API מוכנה – כך נבדקת כל הזרימה בלי רשת ובלי מפתח.
"""

from __future__ import annotations

import base64
import io
import json

import pytest
from sqlalchemy import select

from homelib.bootstrap import init_catalog
from homelib.core import books as bk
from homelib.core import drafts as dr
from homelib.core import page_scan as ps
from homelib.core.users import ensure_admin
from homelib.providers import ai as ai_mod
from homelib.providers.base import ProviderError
from homelib.providers.vision import (PageImageError, PageReader, PageResult, hebrew_year, parse_answer,
                                      prepare_image)
from homelib.providers.worker import LookupWorker
from homelib.storage.models import AiSuggestion, Book

ISBN = "9789650703479"


def _jpeg(w=2400, h=3200, color=(240, 240, 230)) -> bytes:
    """תמונה גדולה ("צילום טלפון") לבדיקות."""
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG")
    return buf.getvalue()


def _result(**over) -> PageResult:
    """תוצאת קריאה טיפוסית של עמוד קרדיטים בספר מתורגם."""
    fields = {
        "title": {"value": "תיק שקנאי", "evidence": "תיק שקנאי"},
        "original_title": {"value": "The Pelican Brief", "evidence": "The Pelican Brief"},
        "authors": {"value": ["ג'ון גרישם"], "evidence": "ג'ון גרישם"},
        "translators": {"value": ["אהרן אמיר"], "evidence": "תרגם מאנגלית: אהרן אמיר"},
        "editors": {"value": [{"name": "רינה ליטווין", "role": "עורך תרגום"}], "evidence": "עריכת תרגום: רינה ליטווין"},
        "year": {"value": 1994, "evidence": "© כל הזכויות שמורות לכנרת, 1994"},
        "edition": {"value": "מהדורה שנייה", "evidence": "מהדורה שנייה"},
        "printing_number": {"value": 3, "evidence": "10 9 8 7 6 5 4 3"},
        "print_year": {"value": 2019, "evidence": "הדפסה תשע\"ט"},
        "isbn13": {"value": ISBN, "evidence": "ISBN 978-965-07-0347-9"},
        "danacode": {"value": "32-12345", "evidence": "דאנאקוד: 32-12345"},
        "original_language": {"value": "en", "evidence": "מאנגלית"},
    }
    fields.update(over)
    return PageResult(fields={k: v for k, v in fields.items() if v is not None}, page_kind="copyright",
                      confidence=0.9, cost_usd=0.02, model="claude-sonnet-5-5")


class FakeReader:
    """קורא עמודים מדומה: מחזיר את RESULT ומונה קריאות."""

    calls = 0
    RESULT: PageResult = _result()

    def __init__(self, key, model):
        self.key, self.model = key, model

    def read(self, images, known=None):
        FakeReader.calls += 1
        assert images and all(i[:2] == b"\xff\xd8" for i in images)  # הוכנו כ-JPEG
        return FakeReader.RESULT


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """קטלוג חדש עם מפתח Claude מדומה (ממשתנה סביבה)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    FakeReader.calls = 0
    FakeReader.RESULT = _result()
    return init_catalog(tmp_path / "data")


# ---------------------------------------------------------------- עזרים

def test_hebrew_year():
    """שנה עברית → לועזית (שנה − 3760), עם או בלי ה' ובשני סוגי הגרשיים."""
    assert hebrew_year('הדפסה תשע"ט') == 2019
    assert hebrew_year("ה'תשפ״ג") == 2023
    assert hebrew_year('תש"ח') == 1948
    assert hebrew_year('תש"ן') == 1990
    assert hebrew_year("שנה 2005") is None
    assert hebrew_year(None) is None


def test_prepare_image():
    """תמונה גדולה מוקטנת ל-1568 ונשמרת כ-JPEG; קובץ שאינו תמונה או קטן מדי נדחה."""
    from PIL import Image
    out = prepare_image(_jpeg())
    img = Image.open(io.BytesIO(out))
    assert img.format == "JPEG" and max(img.size) == 1568
    with pytest.raises(PageImageError):
        prepare_image(b"not an image")
    with pytest.raises(PageImageError):
        prepare_image(_jpeg(100, 120))


def test_parse_answer_cleans_fields():
    """פירוק התשובה: עורך כמחרוזת → {name, role}, שנה מטקסט עברי, ערכים לא סבירים נזרקים."""
    text = "```json\n" + json.dumps({
        "page_kind": "copyright", "confidence": 0.85, "notes": None,
        "fields": {"editors": {"value": ["דנה לוי", {"name": "אבי כהן", "role": "עורך לשון"}]},
                   "print_year": {"value": None, "evidence": 'הודפס בישראל תשפ"ב'},
                   "year": {"value": "© 2005"}, "printing_number": {"value": 0},
                   "language": {"value": "HE"}, "title": {"value": "  "}, "bogus": {"value": 1}}}) + "\n```"
    fields, kind, conf, _notes = parse_answer(text)
    assert kind == "copyright" and conf == 0.85
    assert fields["editors"]["value"] == [{"name": "דנה לוי", "role": "עורך"}, {"name": "אבי כהן", "role": "עורך לשון"}]
    assert fields["print_year"]["value"] == 2022
    assert fields["year"]["value"] == 2005
    assert fields["language"]["value"] == "he"
    assert "printing_number" not in fields and "title" not in fields and "bogus" not in fields


def test_page_reader_request_and_errors():
    """הבקשה ל-Claude כוללת את התמונות כבלוקים מסוג image; העלות מחושבת; 401 → auth."""
    sent = {}

    def post(url, headers, body, timeout):
        sent.update(json.loads(body))
        return 200, json.dumps({"content": [{"type": "text", "text": json.dumps(
            {"page_kind": "copyright", "confidence": 0.9, "fields": {"edition": {"value": "מהדורה ראשונה"}}})}],
            "usage": {"input_tokens": 3000, "output_tokens": 200}}).encode()

    res = PageReader("k", "claude-sonnet-5-5", post).read([prepare_image(_jpeg())], {"title": "x"})
    blocks = sent["messages"][0]["content"]
    assert blocks[0]["type"] == "image" and blocks[0]["source"]["media_type"] == "image/jpeg"
    assert "tools" not in sent  # בלי חיפוש ברשת
    assert res.value("edition") == "מהדורה ראשונה"
    assert res.cost_usd == pytest.approx((3000 * 2 + 200 * 10) / 1e6)
    with pytest.raises(ProviderError) as e:
        PageReader("k", post=lambda *a: (401, b"{}")).read([b"x"])
    assert e.value.auth


# ---------------------------------------------------------------- ספר קיים

def _book(s):
    """ספר עם שני עותקים, בלי פרטי מהדורה / הדפסה."""
    admin = ensure_admin(s)
    book, _c, _ = bk.create_book(s, admin, title="תיק שקנאי", authors=["ג'ון גרישם"], isbn=ISBN)
    bk.add_copy(s, admin, book)
    return admin, book


def test_read_compare_apply(env):
    """קריאה → השוואה (ריקים מסומנים) → החלה: שדות הספר לספר, ההדפסה לעותק."""
    with env.sessions() as s:
        admin, book = _book(s)
        res = ps.read_pages(s, [_jpeg()], ps.known_of(book), FakeReader)
        assert FakeReader.calls == 1
        assert ai_mod.ai_settings(s)["spent_usd"] == pytest.approx(0.02)
        cmp = ps.compare(s, book, res)
        rows = {r["field"]: r for r in cmp["rows"]}
        assert rows["title"]["same"] and not rows["title"]["checked"]
        assert rows["isbn13"]["same"]                       # אותו ISBN (גם עם מקפים)
        assert rows["printing_number"]["target"] == "copy" and rows["printing_number"]["checked"]
        assert rows["edition"]["checked"] and rows["translators"]["checked"]
        assert cmp["copy_id"] == book.copies[0].id
        values = {f: r["found"] for f, r in rows.items() if r["checked"]}
        values["original_language"] = "en"
        out = ps.apply(s, admin, book, values, book.copies[1].id, {f: r["evidence"] for f, r in rows.items()})
        assert set(out["applied"]) >= {"edition", "year", "printing_number", "print_year", "editors", "danacode"}
        assert book.edition == "מהדורה שנייה" and book.edition_num == 2 and book.year == 1994
        assert book.original_title == "The Pelican Brief" and book.original_language_code == "en"
        assert book.danacode == "32-12345"
        assert (book.copies[1].printing_number, book.copies[1].print_year) == (3, 2019)
        assert book.copies[0].printing_number is None
        people = ps.current_values(s, book, None)
        assert people["translators"] == ["אהרן אמיר"]
        assert people["editors"] == [{"name": "רינה ליטווין", "role": "עורך תרגום"}]
        sug = s.scalars(select(AiSuggestion).where(AiSuggestion.provider == "page")).all()
        assert any(x.field == "print_year" and "תשע" in (x.source_url or "") for x in sug)
        # אחרי ההחלה – אותה קריאה כבר זהה לספר, ושום דבר לא מסומן
        again = ps.compare(s, book, res, book.copies[1].id)
        assert not any(r["checked"] for r in again["rows"])


def test_apply_validation(env):
    """שפה לא מוכרת, ISBN לא תקין ושם ריק – נדחים עם הודעה; עורך כ"שם (תפקיד)" מפוענח."""
    with env.sessions() as s:
        admin, book = _book(s)
        with pytest.raises(ValueError, match="שפה"):
            ps.apply(s, admin, book, {"original_language": "xx"})
        with pytest.raises(ValueError, match="ISBN"):
            ps.apply(s, admin, book, {"isbn13": "9789650703470"})
        with pytest.raises(ValueError):
            ps.apply(s, admin, book, {"title": ""})
        ps.apply(s, admin, book, {"editors": ["דנה לוי (עורך לשון)", "אבי"]})
        assert ps.current_values(s, book, None)["editors"] == [{"name": "דנה לוי", "role": "עורך לשון"},
                                                               {"name": "אבי", "role": "עורך"}]


def test_budget_and_key(env, monkeypatch):
    """בלי מפתח – הודעה ברורה; תקרה שנגמרה – BudgetExceeded בלי קריאה."""
    with env.sessions() as s:
        ai_mod._put(s, "ai.monthly_cap_usd", 0.01)
        with pytest.raises(ai_mod.BudgetExceeded):
            ps.read_pages(s, [_jpeg()], None, FakeReader)
        assert FakeReader.calls == 0
        monkeypatch.delenv("ANTHROPIC_API_KEY")
        monkeypatch.setattr("homelib.core.secrets.get_secret", lambda name: None)
        with pytest.raises(ValueError, match="מפתח"):
            ps.read_pages(s, [_jpeg()], None, FakeReader)


# ---------------------------------------------------------------- טיוטות

def test_page_fields_survive_lookup_and_go_to_copy(env):
    """טיוטה לפי ISBN + צילום עמוד: הספקים לא דורסים את שדות העמוד, והאישור
    יוצר ספר עם שם מקורי ועורך עם תפקיד, ועותק עם פרטי ההדפסה."""
    with env.sessions() as s:
        admin = ensure_admin(s)
        item = ps.create_page_draft(s, admin, _result())
        assert item.payload["status"] == "queued" and item.payload["code"] == ISBN
        s.commit()
    worker = LookupWorker(env, providers=lambda: [], ai_factory=lambda *a: pytest.fail("AI לא אמור לרוץ"))
    worker.run_until_idle()
    with env.sessions() as s:
        item = dr.open_drafts(s)[0]
        p = item.payload
        assert p["status"] == "ready" and p["fields"]["title"]["source"] == "page"
        assert p["fields"]["editors"]["value"] == ["רינה ליטווין (עורך תרגום)"]
        book, outcome = dr.approve_draft(s, ensure_admin(s), item)
        assert outcome == "created"
        assert book.original_title == "The Pelican Brief" and book.danacode == "32-12345"
        assert book.edition_num == 2 and book.isbn13 == ISBN
        assert (book.copies[0].printing_number, book.copies[0].print_year) == (3, 2019)
        assert ps.current_values(s, book, None)["editors"][0]["role"] == "עורך תרגום"


def test_page_draft_without_isbn_and_existing_book(env):
    """בלי ISBN – טיוטת "page" מוכנה; ספר קיים – הטיוטה מציעה עותק נוסף עם פרטי ההדפסה."""
    with env.sessions() as s:
        admin, book = _book(s)
        no_isbn = ps.create_page_draft(s, admin, _result(isbn13=None, title={"value": "ספר בלי ברקוד"}))
        assert no_isbn.payload["kind"] == "page" and no_isbn.payload["status"] == "ready"
        assert no_isbn.payload["confidence"] == "high"
        new_book, outcome = dr.approve_draft(s, admin, no_isbn)
        assert outcome == "created" and new_book.title == "ספר בלי ברקוד"
        exists = ps.create_page_draft(s, admin, _result())
        assert exists.payload["status"] == "exists"
        b, outcome = dr.approve_draft(s, admin, exists)
        assert outcome == "copy_added" and b.id == book.id
        assert (b.copies[-1].printing_number, b.copies[-1].print_year) == (3, 2019)
        with pytest.raises(ValueError):
            ps.create_page_draft(s, admin, _result(isbn13=None, title=None))


def test_apply_to_ready_draft_keeps_alternatives(env):
    """טיוטה מוכנה מספק: שדה שונה מהעמוד גובר, והערך מהספק נשאר חלופה."""
    with env.sessions() as s:
        admin = ensure_admin(s)
        item = dr.create_draft(s, admin, ISBN)
        dr._update(item, status="ready", confidence="medium",
                   fields={"title": {"value": "תיק השקנאי", "source": "nli", "alts": []}})
        ps.apply_to_draft(item, _result())
        f = item.payload["fields"]["title"]
        assert f["value"] == "תיק שקנאי" and f["source"] == "page"
        assert f["alts"][0] == {"value": "תיק השקנאי", "source": "nli"}
        assert item.payload["confidence"] == "high" and item.payload["cost_usd"] == pytest.approx(0.02)


# ---------------------------------------------------------------- API

def test_api_page_scan(env):
    """API: קריאה לספר, השוואה לעותק אחר, החלה, עריכת עותק, טיוטה חדשה ושגיאות."""
    from fastapi.testclient import TestClient

    from homelib.api.app import create_app

    with env.sessions() as s:
        _admin, book = _book(s)
        book_id, copy2 = book.id, book.copies[1].id
        s.commit()
    worker = LookupWorker(env, providers=lambda: [])
    client = TestClient(create_app(env, lookup_worker=worker, page_reader=FakeReader))
    client.headers["Authorization"] = "Bearer " + client.post("/api/login", json={"user_id": 1}).json()["token"]
    img = base64.b64encode(_jpeg()).decode()
    assert client.post(f"/api/books/{book_id}/page-scan", json={"images": []}).status_code == 400
    assert client.post(f"/api/books/{book_id}/page-scan",
                       json={"images": [base64.b64encode(b"xx").decode()]}).status_code == 400
    r = client.post(f"/api/books/{book_id}/page-scan", json={"images": [f"data:image/jpeg;base64,{img}"]}).json()
    assert r["cost_usd"] == 0.02 and r["result"]["page_kind"] == "copyright"
    cmp = client.post(f"/api/books/{book_id}/page-scan/compare", json={"result": r["result"], "copy_id": copy2}).json()
    assert cmp["copy_id"] == copy2
    out = client.post(f"/api/books/{book_id}/page-scan/apply",
                      json={"values": {"print_year": 2019, "printing_number": 3, "edition": "מהדורה שנייה"},
                            "copy_id": copy2}).json()
    assert out["copy_id"] == copy2 and out["book"]["edition"] == "מהדורה שנייה"
    copies = {c["id"]: c for c in out["book"]["copy_list"]}
    assert copies[copy2]["printing_number"] == 3
    bad = client.post(f"/api/books/{book_id}/page-scan/apply", json={"values": {"isbn13": "123"}})
    assert bad.status_code == 400
    pc = client.patch(f"/api/copies/{copy2}", json={"print_year": "2020", "condition": "טוב"}).json()
    assert pc["print_year"] == 2020 and pc["condition"] == "טוב"
    assert client.patch(f"/api/copies/{copy2}", json={"print_year": 99}).status_code == 400
    FakeReader.RESULT = _result(isbn13=None, title={"value": "ספר חדש מצילום"})
    d = client.post("/api/page-scan/new-draft", json={"images": [img]}).json()
    assert d["kind"] == "page" and d["fields"]["title"]["value"] == "ספר חדש מצילום"
    FakeReader.RESULT = PageResult(fields={}, notes="התמונה מטושטשת", cost_usd=0.01)
    assert client.post(f"/api/drafts/{d['id']}/page-scan", json={"images": [img]}).status_code == 422
    with env.sessions() as s:
        assert ai_mod.ai_settings(s)["spent_usd"] == pytest.approx(0.05)   # גם קריאה שלא מצאה נספרת
        assert s.get(Book, book_id).copies[1].print_year == 2020
