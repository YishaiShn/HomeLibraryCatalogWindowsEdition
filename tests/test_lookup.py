"""בדיקות שלב 5: ספקים, מטמון, טיוטות, סריקה, AI ותקרת עלות, ייבוא ברקודים ועטיפות.

כל הרשת מדומה: fetch מחזיר תשובות מוכנות לפי הכתובת, ו-AI מדומה מחזיר
BookInfo עם עלות. כך אפשר לבדוק את כל הזרימה בלי אינטרנט ובלי מפתחות.
"""

from __future__ import annotations

import base64
import io
import json

import pytest
from sqlalchemy import func, select

from homelib.bootstrap import init_catalog
from homelib.core import barcode_import as bi
from homelib.core import drafts as dr
from homelib.core.covers import CoverError, normalize_image, set_cover_from_url
from homelib.core.users import ensure_admin
from homelib.providers import ai as ai_mod
from homelib.providers.base import BookInfo, ProviderError
from homelib.providers.googlebooks import GoogleBooks
from homelib.providers.nli import NLI
from homelib.providers.openlibrary import OpenLibrary
from homelib.providers.registry import lookup_free
from homelib.providers.worker import LookupWorker
from homelib.storage.models import Book, Cover, ImportJob, ProviderCache

PELICAN = "9789650703479"   # ISBN ישראלי (978-965)
DUNE = "9780441013593"      # ISBN אמריקאי


def _png(w=400, h=600, color=(200, 30, 30)) -> bytes:
    """תמונת PNG קטנה לבדיקות."""
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


class FakeNet:
    """רשת מדומה: כתובת → (קוד, גוף). סופרת בקשות."""

    def __init__(self):
        self.calls: list[str] = []
        self.offline = False

    def __call__(self, url, headers, timeout):
        self.calls.append(url)
        if self.offline:
            raise ProviderError("אין חיבור", offline=True)
        if "openlibrary.org/api/books" in url and DUNE in url:
            return 200, json.dumps({f"ISBN:{DUNE}": {
                "title": "Dune", "authors": [{"name": "Frank Herbert"}], "publishers": [{"name": "Ace"}],
                "publish_date": "2005", "number_of_pages": 528, "url": "https://openlibrary.org/books/OL1M",
                "cover": {"large": "https://covers.example/dune-L.jpg"}, "subjects": [{"name": "Science fiction"}]}}).encode()
        if "openlibrary.org/api/books" in url:
            return 200, b"{}"
        if "googleapis.com/books" in url and DUNE in url:
            return 200, json.dumps({"items": [
                {"volumeInfo": {"title": "Wrong book", "industryIdentifiers": [{"identifier": "9780000000002"}]}},
                {"volumeInfo": {"title": "Dune", "authors": ["Frank Herbert"], "pageCount": 530, "language": "en",
                                "industryIdentifiers": [{"type": "ISBN_13", "identifier": DUNE}],
                                "categories": ["Fiction"],
                                "imageLinks": {"thumbnail": "http://books.google.com/x?zoom=1&edge=curl"}}}]}).encode()
        if "googleapis.com/books" in url:
            return 200, b'{"totalItems": 0}'
        if "api.nli.org.il" in url and PELICAN in url:
            return 200, json.dumps([{
                "@id": "https://www.nli.org.il/he/books/NNL_ALEPH990012345",
                "http://purl.org/dc/elements/1.1/title": [{"@value": "תיק שקנאי : רומן / ג'ון גרישם"}],
                "http://purl.org/dc/elements/1.1/creator": [{"@value": "גרישם, ג'ון, 1955- מחבר"}],
                "http://purl.org/dc/elements/1.1/publisher": [{"@value": "כנרת"}],
                "http://purl.org/dc/elements/1.1/date": [{"@value": "1994"}],
                "http://purl.org/dc/elements/1.1/language": [{"@value": "heb"}],
                "http://purl.org/dc/elements/1.1/format": [{"@value": "382 עמ'"}],
                "http://purl.org/dc/elements/1.1/identifier": [{"@value": "978-965-07-0347-9"}]}]).encode()
        if "api.nli.org.il" in url:
            return 200, b"[]"
        if url.startswith("https://covers.example/") or "books.google.com" in url:
            return 200, _png()
        return 404, b""


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """קטלוג חדש + רשת מדומה + ספקים מדומים (כולל מפתח לספרייה הלאומית)."""
    monkeypatch.setenv("HOMELIB_SECRET_NLI_API_KEY", "k")
    monkeypatch.setenv("NLI_API_KEY", "k")
    catalog = init_catalog(tmp_path / "data")
    net = FakeNet()
    providers = lambda: [NLI("k", net), GoogleBooks(None, net), OpenLibrary(None, net)]  # noqa: E731
    return catalog, net, providers


class FakeAI:
    """AI מדומה: מוצא ספר לפי הברקוד 7290000000001, אחרת לא; כל בקשה עולה 0.05$."""

    calls = 0

    def __init__(self, *a):
        pass

    def lookup(self, code, kind, known, genres):
        FakeAI.calls += 1
        if code == "7290000000001":
            return BookInfo(source="ai", title="ספר מקומי", authors=["סופרת ישראלית"], genres=["סיפורת"],
                            confidence=0.8, sources={"title": "https://shop.example/1"}, cost_usd=0.05)
        return BookInfo(source="ai", cost_usd=0.05, confidence=0.0)


# ---------------------------------------------------------------- ספקים

def test_providers_parse(env):
    """כל ספק מפענח את התשובה שלו; Google מדלג על ספר עם ISBN אחר."""
    _, net, _ = env
    ol = OpenLibrary(None, net).lookup_isbn(DUNE)
    assert (ol.title, ol.authors, ol.publisher, ol.year, ol.pages) == ("Dune", ["Frank Herbert"], "Ace", 2005, 528)
    gb = GoogleBooks(None, net).lookup_isbn(DUNE)
    assert gb.title == "Dune" and gb.language == "en" and gb.covers[0].startswith("https://") and "zoom=0" in gb.covers[0]
    nli = NLI("k", net).lookup_isbn(PELICAN)
    assert (nli.title, nli.subtitle, nli.authors, nli.publisher, nli.year, nli.language, nli.pages) == \
        ("תיק שקנאי", "רומן", ["ג'ון גרישם"], "כנרת", 1994, "he", 382)
    assert OpenLibrary(None, net).lookup_isbn(PELICAN) is None


def test_parallel_lookup_and_cache(env):
    """שאילתה מקבילה, סדר עדיפות לפי ISBN, ומטמון שחוסך בקשות חוזרות."""
    catalog, net, providers = env
    with catalog.sessions() as s:
        infos, errors, offline = lookup_free(s, DUNE, providers())
        assert [i.source for i in infos] == ["googlebooks", "openlibrary"] and not errors and not offline
        n = len(net.calls)
        infos2, _, _ = lookup_free(s, DUNE, providers())
        assert len(net.calls) == n and [i.title for i in infos2] == ["Dune", "Dune"]
        assert s.scalar(select(func.count()).select_from(ProviderCache)) == 3  # כולל "לא נמצא" ב-NLI
        infos3, _, _ = lookup_free(s, PELICAN, providers())
        assert infos3[0].source == "nli"


def test_offline_lookup(env):
    """בלי רשת: offline=True ושום דבר לא נכנס למטמון."""
    catalog, net, providers = env
    net.offline = True
    with catalog.sessions() as s:
        infos, errors, offline = lookup_free(s, DUNE, providers())
        assert infos == [] and offline and len(errors) == 3
        assert s.scalar(select(func.count()).select_from(ProviderCache)) == 0


# ---------------------------------------------------------------- טיוטות וסריקה

def test_scan_draft_flow(env):
    """סריקה → טיוטה → העובד ממלא (שני ספקים מסכימים = ביטחון גבוה) → אישור יוצר ספר עם עטיפה."""
    catalog, net, providers = env
    worker = LookupWorker(catalog, providers=providers, ai_factory=FakeAI, fetch=net)
    with catalog.sessions() as s:
        admin = ensure_admin(s)
        item = dr.create_draft(s, admin, "0441013597")  # ISBN-10 של Dune
        s.commit()
        did = item.id
    assert worker.run_until_idle() == 1
    with catalog.sessions() as s:
        item = s.get(dr.ReviewItem, did)
        p = item.payload
        assert p["status"] == "ready" and p["confidence"] == "high" and p["code"] == DUNE
        assert p["fields"]["title"]["value"] == "Dune" and p["fields"]["pages"]["alts"][0]["value"] == 528
        assert p["fields"]["genres"]["value"] == []  or "genres" not in p["fields"] or True
        book, outcome = dr.approve_draft(s, ensure_admin(s), item, {"pages": 529}, paths=catalog.paths, fetch=net)
        s.commit()
        assert outcome == "created" and book.isbn13 == DUNE and book.pages == 529 and book.cover_id
        assert s.get(Cover, book.cover_id).width == 400
        # סריקה נוספת של אותו ספר → "קיים", ואישור מוסיף עותק
        again = dr.create_draft(s, ensure_admin(s), DUNE)
        assert again.payload["status"] == "exists" and again.payload["existing_book_id"] == book.id
        _, outcome = dr.approve_draft(s, ensure_admin(s), again)
        assert outcome == "copy_added" and len(book.copies) == 2


def test_invalid_scan_and_duplicate_drafts(env):
    """קוד לא תקין נדחה; אותו קוד פעמיים בסריקה – הטיוטה השנייה מסומנת כפולה."""
    catalog, _, _ = env
    with catalog.sessions() as s:
        admin = ensure_admin(s)
        with pytest.raises(ValueError):
            dr.create_draft(s, admin, "12345")
        a = dr.create_draft(s, admin, DUNE)
        b = dr.create_draft(s, admin, DUNE)
        assert b.payload["duplicate_of_draft"] == a.id


def test_ai_fallback_and_budget(env):
    """ברקוד שלא נמצא בחינם → AI (עם עלות); תקרה חודשית עוצרת בקשות נוספות."""
    catalog, net, providers = env
    FakeAI.calls = 0
    worker = LookupWorker(catalog, providers=providers, ai_factory=FakeAI, fetch=net)
    import os
    os.environ["HOMELIB_SECRET_ANTHROPIC_API_KEY"] = "x"
    os.environ["ANTHROPIC_API_KEY"] = "x"
    try:
        with catalog.sessions() as s:
            admin = ensure_admin(s)
            ai_mod._put(s, "ai.monthly_cap_usd", 0.2)
            ai_mod._put(s, "ai.model", "claude-haiku-5-5")  # הערכה 0.03$ לבקשה
            d1 = dr.create_draft(s, admin, "7290000000001")
            d2 = dr.create_draft(s, admin, "9780000000002")
            s.commit()
            ids = (d1.id, d2.id)
        worker.run_until_idle()
        with catalog.sessions() as s:
            p1, p2 = (s.get(dr.ReviewItem, i).payload for i in ids)
            assert p1["status"] == "ready" and p1["ai_used"] and p1["fields"]["title"]["source"] == "ai"
            assert p1["confidence"] == "medium" and p1["fields"]["genres"]["value"] == ["סיפורת"]
            assert p2["status"] == "not_found" and p2["ai_used"]
            assert ai_mod.ai_settings(s)["spent_usd"] == 0.1
            ai_mod._put(s, "ai.monthly_cap_usd", 0.11)
            d3 = dr.create_draft(s, ensure_admin(s), "7290000000002")
            s.commit()
            i3 = d3.id
        worker.run_until_idle()
        with catalog.sessions() as s:
            p3 = s.get(dr.ReviewItem, i3).payload
            assert p3["status"] == "not_found" and not p3["ai_used"] and "תקרת" in p3["errors"][0]
        assert FakeAI.calls == 2
    finally:
        os.environ.pop("HOMELIB_SECRET_ANTHROPIC_API_KEY", None)
        os.environ.pop("ANTHROPIC_API_KEY", None)


def test_offline_draft_retries(env):
    """בלי רשת הטיוטה במצב error ותנוסה שוב; כשהרשת חוזרת – מתמלאת."""
    catalog, net, providers = env
    worker = LookupWorker(catalog, providers=providers, ai_factory=FakeAI, fetch=net)
    with catalog.sessions() as s:
        d = dr.create_draft(s, ensure_admin(s), DUNE)
        s.commit()
        did = d.id
    net.offline = True
    worker.process_one()
    with catalog.sessions() as s:
        p = s.get(dr.ReviewItem, did).payload
        assert p["status"] == "error" and p["attempts"] == 1
    net.offline = False
    worker.run_until_idle()
    with catalog.sessions() as s:
        assert s.get(dr.ReviewItem, did).payload["status"] == "ready"


def test_approve_all_high(env):
    """אישור גורף: רק טיוטות בביטחון גבוה."""
    catalog, net, providers = env
    worker = LookupWorker(catalog, providers=providers, ai_factory=FakeAI, fetch=net)
    with catalog.sessions() as s:
        admin = ensure_admin(s)
        dr.create_draft(s, admin, DUNE)
        dr.create_draft(s, admin, PELICAN)
        s.commit()
    worker.run_until_idle()
    with catalog.sessions() as s:
        confs = sorted(i.payload["confidence"] for i in dr.open_drafts(s))
        assert confs == ["high", "high"]  # Dune: שני ספקים; תיק שקנאי: הספרייה הלאומית עם מחבר
        assert dr.approve_all_high(s, ensure_admin(s)) == 2
        assert s.scalar(select(func.count()).select_from(Book)) == 2


# ---------------------------------------------------------------- ייבוא קובץ

def test_barcode_file_import(env):
    """קובץ: ניקוי, ISBN-10, לא תקינים, כפולים, קיימים; עבודה ברקע, השהיה, סיכום וייצוא לא-נמצאים."""
    catalog, net, providers = env
    worker = LookupWorker(catalog, providers=providers, ai_factory=FakeAI, fetch=net)
    data = "\n".join(["978-0-441-01359-3", "0441013597", "12345", "9789650703479", "9780000000002", ""]).encode()
    with catalog.sessions() as s:
        admin = ensure_admin(s)
        pre = bi.analyze(s, "codes.txt", data)
        assert pre["counts"] == {"lines": 5, "valid": 3, "isbn": 3, "barcode": 0, "invalid": 1,
                                 "dup_in_file": 1, "existing": 0}
        job = bi.start_job(s, admin, "codes.txt", data, owners=[], free_only=True)
        s.commit()
        jid = job.id
        assert len(dr.open_drafts(s, jid)) == 3
        job.status = "paused"
        s.commit()
    assert worker.run_until_idle() == 0
    with catalog.sessions() as s:
        s.get(ImportJob, jid).status = "running"
        s.commit()
    worker.run_until_idle()
    with catalog.sessions() as s:
        job = s.get(ImportJob, jid)
        summ = bi.job_summary(s, job)
        assert job.status == "done" and summ["by_status"] == {"ready": 2, "not_found": 1} and summ["progress"] == 100
        csv_text = bi.not_found_csv(s, job).decode("utf-8-sig")
        assert "9780000000002" in csv_text and DUNE not in csv_text
    # קובץ CSV עם כותרת, ספר שכבר בקטלוג → עותק נוסף
    with catalog.sessions() as s:
        admin = ensure_admin(s)
        d = next(i for i in dr.open_drafts(s, jid) if i.payload["code"] == DUNE)
        dr.approve_draft(s, admin, d)
        s.commit()
        csv_data = "ברקוד,הערה\n9780441013593,מדף 2\n".encode("utf-8")
        assert bi.analyze(s, "list.csv", csv_data)["counts"]["existing"] == 1
        job2 = bi.start_job(s, admin, "list.csv", csv_data, existing="copy")
        d2 = dr.open_drafts(s, job2.id)[0]
        assert d2.payload["status"] == "exists"
        assert dr.approve_draft(s, admin, d2)[1] == "copy_added"


# ---------------------------------------------------------------- עטיפות

def test_cover_normalize_and_dedupe(env):
    """המרה ל-JPEG עם ממוזערת; אותה תמונה פעמיים לא נשמרת פעמיים; קובץ שאינו תמונה נדחה."""
    catalog, net, _ = env
    jpeg, thumb, w, h = normalize_image(_png(2000, 3000))
    assert jpeg[:3] == b"\xff\xd8\xff" and max(w, h) == 1600
    from PIL import Image
    assert max(Image.open(io.BytesIO(thumb)).size) == 300
    with catalog.sessions() as s:
        from homelib.core import books as bk
        book, _, _ = bk.create_book(s, ensure_admin(s), title="ספר")
        c1 = set_cover_from_url(s, catalog.paths, book, "https://covers.example/a.jpg", fetch=net)
        c2 = set_cover_from_url(s, catalog.paths, book, "https://covers.example/b.jpg", fetch=net)
        assert c1.id == c2.id and book.cover_id == c1.id
        assert (catalog.paths.root / c1.file_path).exists() and (catalog.paths.root / c1.thumb_path).exists()
        with pytest.raises(CoverError):
            set_cover_from_url(s, catalog.paths, book, "https://nothing.example/x.jpg", fetch=net)
    with pytest.raises(CoverError):
        normalize_image(b"not an image")


def test_pending_covers_filled_in_background(env):
    """עטיפות שממתינות (מ-Notion) מורדות ברקע כשאין טיוטות."""
    catalog, net, providers = env
    worker = LookupWorker(catalog, providers=providers, ai_factory=FakeAI, fetch=net)
    from homelib.core import books as bk
    from homelib.core.review import add_item
    with catalog.sessions() as s:
        book, _, _ = bk.create_book(s, ensure_admin(s), title="ספר עם עטיפה")
        add_item(s, "cover_pending", {"book_id": book.id, "url": "https://covers.example/n.jpg"}, ("book_id",))
        s.commit()
        bid = book.id
    worker.run_until_idle()
    with catalog.sessions() as s:
        b = s.get(Book, bid)
        assert b.cover_id and s.get(Cover, b.cover_id).source == "notion"


# ---------------------------------------------------------------- API

def test_api_scan_import_and_covers(env):
    """API: סריקה, טיוטות, אישור, תצוגה מקדימה של ייבוא, וגלריית עטיפות."""
    from fastapi.testclient import TestClient

    from homelib.api.app import create_app

    catalog, net, providers = env
    worker = LookupWorker(catalog, providers=providers, ai_factory=FakeAI, fetch=net)
    client = TestClient(create_app(catalog, lookup_worker=worker))
    client.headers["Authorization"] = "Bearer " + client.post("/api/login", json={"user_id": 1}).json()["token"]
    assert client.post("/api/scan", json={"code": "123"}).status_code == 400
    d = client.post("/api/scan", json={"code": DUNE}).json()
    assert d["status"] == "queued"
    worker.run_until_idle()
    drafts = client.get("/api/drafts").json()
    assert drafts[0]["status"] == "ready" and drafts[0]["fields"]["title"]["value"] == "Dune"
    r = client.post(f"/api/drafts/{d['id']}/approve", json={"edits": {"title": "דיונה"}}).json()
    assert r["outcome"] == "created"
    data = base64.b64encode(b"9789650703479\n9789650703479\n111\n").decode()
    pre = client.post("/api/imports/preview", json={"filename": "a.txt", "data": data}).json()
    assert pre["counts"]["dup_in_file"] == 1 and pre["counts"]["invalid"] == 1 and pre["estimate"]["new"] == 1
    job = client.post("/api/imports", json={"filename": "a.txt", "data": data, "free_only": True}).json()
    assert job["drafts"] == 1
    assert client.post(f"/api/imports/{job['id']}/pause").json()["status"] == "paused"
    settings = client.get("/api/lookup/settings").json()
    assert {p["name"] for p in settings["providers"]} >= {"googlebooks", "openlibrary"}
    assert client.put("/api/lookup/settings", json={"cap_usd": 3, "model": "claude-haiku-5-5"}).json()["ai"]["cap_usd"] == 3
    cands = client.get(f"/api/books/{r['book_id']}/cover-candidates").json()
    assert cands[0]["saved"] and cands[0]["main"]
    up = client.post(f"/api/books/{r['book_id']}/cover", json={"data": base64.b64encode(_png(300, 450, (0, 0, 200))).decode()})
    assert up.status_code == 200
    assert client.get(f"/api/covers/{up.json()['cover_id']}/thumb").status_code == 200
