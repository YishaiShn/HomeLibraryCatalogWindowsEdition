"""בדיקות למה שנוסף במהדורת Windows: תיקיית הנתונים, ניתוק Notion, נתוני הבסיס הארוזים,
העברת קטלוג מה-Mac, ותור "לאישור" בלי Notion."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import func, select

from homelib import cli, config
from homelib.bootstrap import init_catalog
from homelib.core import books as bk
from homelib.core import review
from homelib.core.legacy import detach_notion
from homelib.core.receipts import add_receipt
from homelib.core.users import ensure_admin
from homelib.importers import seed as seed_mod
from homelib.importers.catalog_move import CatalogMoveError, import_catalog, inspect_source
from homelib.storage.models import (Author, Book, BookGenre, Copy, Genre, NotionLink, Publisher, ReviewItem, Setting,
                                    SyncConflict, SyncOutbox)

REAL_SEED = seed_mod.SEED_DIR


# ---------------------------------------------------------------- config

def test_default_data_dir_windows(monkeypatch, tmp_path):
    """ב-Windows: %LOCALAPPDATA%\\HomeLibrary; HOMELIB_DATA_DIR גובר."""
    monkeypatch.delenv("HOMELIB_DATA_DIR", raising=False)
    monkeypatch.setattr(config.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert config.default_data_dir() == tmp_path / "Local" / "HomeLibrary"
    monkeypatch.setenv("HOMELIB_DATA_DIR", str(tmp_path / "other"))
    assert config.default_data_dir() == tmp_path / "other"


def test_logs_dir_and_downloads(tmp_path, monkeypatch):
    """תיקיית logs נוצרת עם הקטלוג; תיקיית ההורדות קיימת (נוצרת אם חסרה)."""
    assert config.get_paths(tmp_path / "d").logs.is_dir()
    monkeypatch.setattr(config.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    assert config.downloads_dir() == tmp_path / "home" / "Downloads" and (tmp_path / "home" / "Downloads").is_dir()


# ---------------------------------------------------------------- ניתוק Notion

def _mac_like_catalog(root: Path) -> Path:
    """קטלוג "כמו ב-Mac": שני ספרים, קישור Notion, תור יוצא, התנגשות, הגדרות ופריטי תור, קבלה וקובץ עטיפה."""
    catalog = init_catalog(root)
    with catalog.sessions() as s:
        admin = ensure_admin(s)
        b1, _, _ = bk.create_book(s, admin, title="אלנטריס", year=2010)
        b2, _, _ = bk.create_book(s, admin, title="המשחק של אנדר")
        s.add(NotionLink(book_id=b1.id, page_id="page-1"))
        s.add(SyncOutbox(book_id=b1.id, field="title", attempts=0))
        s.add(SyncConflict(book_id=b1.id, field="title", base_value="a", local_value="b", remote_value="c"))
        s.merge(Setting(key="notion.enabled", value=True))
        s.merge(Setting(key="notion.data_source_id", value="collection://x"))
        s.merge(Setting(key="prefs:1", value={"columns": ["title"]}))
        review.add_item(s, "notion_trashed", {"book_id": b2.id, "page_id": "page-2", "title": b2.title})
        review.add_item(s, "notion_duplicate", {"page_id": "page-3", "title": "אלנטריס", "existing_book_id": b1.id,
                                                "existing_code": b1.code,
                                                "row": {"Purchase ": "59.90", "date:Date Bought:start": "2024-05-01"}})
        add_receipt(s, catalog.paths, admin, "קבלה.pdf", b"%PDF-1.4 test")
        s.commit()
    (catalog.paths.covers / "B-000001.jpg").write_bytes(b"jpg")
    catalog.engine.dispose()
    return root


def test_detach_notion_cleans_but_keeps_books(tmp_path):
    """פתיחת קטלוג עם שאריות Notion מנקה קישורים/תורים/הגדרות, סוגרת "לפח ב-Notion", ולא נוגעת בספרים."""
    root = _mac_like_catalog(tmp_path / "mac")  # init_catalog כבר ניקה פעם אחת – נכניס שוב שאריות
    catalog = init_catalog(root)
    with catalog.sessions() as s:
        b1 = s.scalars(select(Book).where(Book.title == "אלנטריס")).one()
        s.add(NotionLink(book_id=b1.id, page_id="page-9"))
        s.merge(Setting(key="notion.enabled", value=True))
        s.commit()
    catalog = init_catalog(root)
    with catalog.sessions() as s:
        assert s.scalar(select(func.count()).select_from(NotionLink)) == 0
        assert s.scalar(select(func.count()).select_from(SyncOutbox)) == 0
        assert s.scalar(select(func.count()).select_from(SyncConflict)) == 0
        assert s.get(Setting, "notion.enabled") is None and s.get(Setting, "prefs:1") is not None
        assert s.scalar(select(func.count()).select_from(Book)) == 2
        kinds = {i.kind for i in review.pending(s)}
        assert "notion_trashed" not in kinds and "notion_duplicate" in kinds
        assert detach_notion(s) == {"links": 0, "outbox": 0, "conflicts": 0, "settings": 0, "review_closed": 0}


def test_resolve_duplicate_without_notion(tmp_path):
    """ספר כפול מהייבוא: "copy" מוסיף עותק עם תאריך ומחיר מהשורה, בלי שום פנייה ל-Notion."""
    catalog = init_catalog(_mac_like_catalog(tmp_path / "mac"))
    with catalog.sessions() as s:
        admin = ensure_admin(s)
        item = review.pending(s, "notion_duplicate")[0]
        review.resolve_duplicate(s, admin, item, "copy")
        book = s.get(Book, item.payload["existing_book_id"])
        copies = s.scalars(select(Copy).where(Copy.book_id == book.id).order_by(Copy.id)).all()
        assert len(copies) == 2 and str(copies[1].purchase_price) == "59.90"
        assert copies[1].purchase_date.isoformat() == "2024-05-01"
        assert s.scalar(select(func.count()).select_from(SyncOutbox)) == 0
        with pytest.raises(ValueError):
            review.resolve_duplicate(s, admin, review.add_item(s, "notion_duplicate", {"existing_book_id": 1}), "x")


def test_resolve_genre_item(session, admin):
    """ז'אנר לא מוכר: שיוך לז'אנר קיים כשם חלופי – פותר את כל הפריטים עם אותו שם."""
    b1, _, _ = bk.create_book(session, admin, title="א")
    b2, _, _ = bk.create_book(session, admin, title="ב")
    i1 = review.add_item(session, "genre_unknown", {"book_id": b1.id, "name": "Sci-Fi"})
    review.add_item(session, "genre_unknown", {"book_id": b2.id, "name": "Sci-Fi"})
    sf = session.scalars(select(Genre).join(Genre.names).where(Genre.names.any(name="מדע בדיוני"))).first()
    review.resolve_genre_item(session, admin, i1, use_genre=sf.id)
    assert not review.pending(session, "genre_unknown")
    assert {bg.book_id for bg in session.scalars(select(BookGenre).where(BookGenre.genre_id == sf.id))} == {b1.id, b2.id}


# ---------------------------------------------------------------- נתוני בסיס

def _mini_seed(d: Path) -> Path:
    """תיקיית seed קטנה: שתי הוצאות (אחת עם אייקון) ושלושה סופרים."""
    d.mkdir()
    (d / "publisher_icons").mkdir()
    (d / "publisher_icons" / "Q1.svg").write_text("<svg/>", encoding="utf-8")
    header = '"QID","שם בעברית","שם באנגלית","אייקון","ערך בוויקיפדיה העברית","סוג","שנת ייסוד","מיקום מטה","קישור ויקינתונים","מקור האייקון","רישיון האייקון"\n'
    (d / seed_mod.PUBLISHERS_CSV).write_text(
        "﻿" + header + '"Q1","כנרת","Kinneret","publisher_icons/Q1.svg","","","","","","",""\n'
        '"Q2","עם עובד","Am Oved","","","","","","","",""\n', encoding="utf-8")
    src = REAL_SEED / seed_mod.AUTHORS_CSV
    lines = src.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    (d / seed_mod.AUTHORS_CSV).write_text("﻿" + "".join(lines[:4]), encoding="utf-8")
    return d


def test_seed_catalog_once(tmp_path):
    """נתוני הבסיס נטענים פעם אחת; בפתיחה הבאה – "already"."""
    seed_dir = _mini_seed(tmp_path / "seed")
    catalog = init_catalog(tmp_path / "data")
    r = seed_mod.seed_catalog(catalog, seed_dir)
    assert r["status"] == "loaded"
    with catalog.sessions() as s:
        assert s.scalar(select(func.count()).select_from(Publisher)) == 2
        assert s.scalar(select(func.count()).select_from(Author)) >= 2
        assert s.get(Setting, seed_mod.SETTING_KEY) is not None
    assert (catalog.paths.publisher_icons / "Q1.svg").is_file()
    assert seed_mod.seed_catalog(catalog, seed_dir)["status"] == "already"
    assert seed_mod.seed_catalog(catalog, tmp_path / "nothing", force=True)["status"] == "missing"


def test_real_seed_files_are_packaged():
    """הקבצים האמיתיים ארוזים עם החבילה: 313 הוצאות, 25 אייקונים וקובץ הסופרים."""
    assert seed_mod.seed_available()
    rows = (REAL_SEED / seed_mod.PUBLISHERS_CSV).read_text(encoding="utf-8-sig").count("\n")
    assert rows >= 313
    assert len(list((REAL_SEED / "publisher_icons").glob("*.svg"))) == 25


# ---------------------------------------------------------------- העברת קטלוג

def test_import_catalog_from_mac(tmp_path):
    """העברה: ספרים, עותקים, קבלות ועטיפות עוברים; שאריות Notion מנוקות בפתיחה."""
    src = _mac_like_catalog(tmp_path / "mac")
    info = inspect_source(src)
    assert info["books"] == 2
    report = import_catalog(src, tmp_path / "win")
    assert report.books == 2 and report.files["receipts"] == 1 and report.files["covers"] == 1
    catalog = init_catalog(tmp_path / "win")
    with catalog.sessions() as s:
        assert {b.title for b in s.scalars(select(Book))} == {"אלנטריס", "המשחק של אנדר"}
        assert s.scalar(select(func.count()).select_from(NotionLink)) == 0
    assert (catalog.paths.covers / "B-000001.jpg").read_bytes() == b"jpg"
    assert list(catalog.paths.receipts.rglob("*.pdf"))


def test_import_catalog_protects_existing(tmp_path):
    """קטלוג יעד עם ספרים מוחלף רק עם replace=True, ואחרי גיבוי."""
    src = _mac_like_catalog(tmp_path / "mac")
    dst = init_catalog(tmp_path / "win")
    with dst.sessions() as s:
        bk.create_book(s, ensure_admin(s), title="ספר מקומי")
        s.commit()
    dst.engine.dispose()
    with pytest.raises(CatalogMoveError, match="--replace"):
        import_catalog(src, tmp_path / "win")
    report = import_catalog(src, tmp_path / "win", replace=True)
    assert report.backup and report.backup.is_file()
    conn = sqlite3.connect(report.backup)
    assert conn.execute("SELECT title FROM books").fetchall() == [("ספר מקומי",)]
    conn.close()


def test_import_catalog_rejects_garbage(tmp_path):
    """קובץ שאינו קטלוג – הודעה ברורה."""
    bad = tmp_path / "library.db"
    bad.write_bytes(b"not a database at all" * 100)
    with pytest.raises(CatalogMoveError):
        import_catalog(bad, tmp_path / "win")
    with pytest.raises(CatalogMoveError, match="לא נמצא"):
        import_catalog(tmp_path / "missing", tmp_path / "win")


def test_cli_import_catalog_and_no_notion(tmp_path, capsys):
    """CLI: import-catalog עובד; הפקודות notion / import-notion כבר לא קיימות."""
    src = _mac_like_catalog(tmp_path / "mac")
    assert cli.main(["--data-dir", str(tmp_path / "win"), "import-catalog", str(src)]) == 0
    assert "ספרים: 2" in capsys.readouterr().out
    for argv in (["notion", "sync"], ["import-notion", "x.json"]):
        with pytest.raises(SystemExit):
            cli.main(["--data-dir", str(tmp_path / "win"), *argv])


def test_table_has_no_notion_fields(tmp_path):
    """שורות הטבלה וייצוא העמודות – בלי Notion."""
    from fastapi.testclient import TestClient

    from homelib.api.app import create_app
    catalog = init_catalog(_mac_like_catalog(tmp_path / "mac"))
    c = TestClient(create_app(catalog))
    c.headers["Authorization"] = "Bearer " + c.post("/api/login", json={"user_id": 1}).json()["token"]
    row = c.get("/api/books").json()[0]
    assert not any("notion" in k for k in row)
    detail = c.get(f"/api/books/{row['id']}").json()
    assert not any("notion" in k for k in detail)
    assert all(col["key"] != "in_notion" for col in c.get("/api/export/columns").json())
    assert c.get("/api/health").json()["edition"] == "windows"
    assert not any("notion" in k for k in c.get("/api/me").json())


def test_shell_server_without_window(tmp_path):
    """חלון האפליקציה בלי החלון: יומן, קטלוג, שרת על פורט פנוי, ממשק וסמל."""
    import urllib.request

    from homelib.shell import app as shell
    log_path = shell.setup_logging(tmp_path / "logs")
    assert log_path.parent.is_dir()
    assert shell.acquire_single_instance() is not None and shell.webview2_version()
    catalog = shell.open_catalog(tmp_path / "data", seed=False)
    port = shell.free_port()
    server = shell.start_server(port, catalog)
    try:
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode("utf-8")
        assert "ספריה ביתית" in page
        assert urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.ico").status == 200
    finally:
        server.should_exit = True


def test_heic_page_photo_without_sips(monkeypatch):
    """צילום עמוד: תמונת HEIC מהטלפון נפתחת עם pillow-heif גם בלי sips (כמו ב-Windows)."""
    import io

    import pillow_heif
    from PIL import Image

    from homelib.providers import vision
    monkeypatch.setattr(vision.sys, "platform", "win32")  # אין sips – רק pillow-heif
    img = Image.new("RGB", (3000, 2000), "white")
    heif = pillow_heif.from_pillow(img)
    buf = io.BytesIO()
    heif.save(buf, quality=60)
    data = buf.getvalue()
    assert vision._is_heic(data)
    out = Image.open(io.BytesIO(vision.prepare_image(data)))
    assert out.format == "JPEG" and max(out.size) == vision.PAGE_SIDE


def test_stage5_routes_without_notion(tmp_path):
    """שלב 5 וצילום עמוד קיימים; נקודות הקצה של Notion – לא."""
    from fastapi.testclient import TestClient

    from homelib.api.app import create_app
    catalog = init_catalog(tmp_path / "data")
    paths = {getattr(r, "path", "") for r in create_app(catalog).router.routes}
    paths |= {p for p in create_app(catalog).openapi()["paths"]}
    for p in ("/api/scan", "/api/drafts", "/api/imports", "/api/lookup/settings", "/api/books/{book_id}/page-scan",
              "/api/drafts/{draft_id}/page-scan", "/api/page-scan/new-draft", "/api/copies/{copy_id}"):
        assert p in paths, p
    assert not any(p.startswith("/api/sync") for p in paths)
    c = TestClient(create_app(catalog))
    c.headers["Authorization"] = "Bearer " + c.post("/api/login", json={"user_id": 1}).json()["token"]
    st = c.get("/api/lookup/settings").json()
    assert "notion" not in str(st).lower()
