"""בדיקות ל-API של שלב 3: כניסה, טבלה, ספר בודד, עריכה, נתונים אישיים, קריאות,
בעלות, השלמה אוטומטית ותור "לאישור"."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from homelib.api.app import create_app
from homelib.bootstrap import init_catalog
from homelib.core import books as bk
from homelib.core import entities as ent
from homelib.core.users import create_user, ensure_admin
from homelib.core import review


@pytest.fixture()
def app_client(tmp_path):
    """קטלוג ניסיון עם שלושה ספרים ופרופיל נוסף, ולקוח HTTP מחובר כמנהל."""
    catalog = init_catalog(tmp_path / "data")
    with catalog.sessions() as s:
        admin = ensure_admin(s)
        create_user(s, admin, "דנה", pin="1234")
        a = ent.create_entity(s, admin, "author", "ג'ון גרישם")
        ent.add_name(s, admin, "author", a, "John Grisham")
        ref = bk.EntityRef(a, a.names[0])
        bk.create_book(s, admin, title="תיק שקנאי", authors=[ref], publisher="כנרת", year=1993, actual_pages=300)
        bk.create_book(s, admin, title="המשרד", authors=[ref], publisher="כנרת", year=1991)
        bk.create_book(s, admin, title="מיכאל שלי", authors=["עמוס עוז"], publisher="עם עובד")
        # ספר ששם הסופר שלו לא זוהה בייבוא – ממתין בתור "לאישור"
        elantris, _, _ = bk.create_book(s, admin, title="אלנטריס")
        review.add_item(s, "person_unknown", {"book_id": elantris.id, "role": "author", "name": "ברנדון סנדרסון",
                                              "position": 0, "suggestions": []})
        s.commit()
    client = TestClient(create_app(catalog))
    token = client.post("/api/login", json={"user_id": 1}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


def test_login_and_pin(app_client):
    """פרופילים, כניסה עם PIN, ובקשה בלי אסימון נדחית."""
    profiles = app_client.get("/api/profiles").json()
    dana = next(p for p in profiles if p["name"] == "דנה")
    assert dana["has_pin"]
    assert app_client.post("/api/login", json={"user_id": dana["id"], "pin": "0000"}).status_code == 401
    assert app_client.post("/api/login", json={"user_id": dana["id"], "pin": "1234"}).status_code == 200
    assert TestClient(app_client.app).get("/api/books").status_code == 401
    me = app_client.get("/api/me").json()
    assert me["role"] == "admin" and "entity.merge" in me["can"]


def test_table_rows(app_client):
    """שורות הטבלה: סופר עם השם ששימש בספר, הוצאה, עותקים ובעלים."""
    rows = app_client.get("/api/books").json()
    assert len(rows) == 4
    pelican = next(r for r in rows if r["title"] == "תיק שקנאי")
    assert pelican["authors"][0]["name"] == "ג'ון גרישם" and pelican["publisher"]["name"] == "כנרת"
    assert pelican["copies"] == 1 and pelican["owner_names"] == ["מנהל"]


def test_book_detail_axes(app_client):
    """ספר בודד: ציר הוצאה לפי שם כותר, ציר סופר לפי שנה."""
    rows = {r["title"]: r["id"] for r in app_client.get("/api/books").json()}
    d = app_client.get(f"/api/books/{rows['תיק שקנאי']}").json()
    assert d["axes"]["publisher"] == [rows["המשרד"], rows["תיק שקנאי"]]
    assert d["axes"]["authors"][0]["ids"] == [rows["המשרד"], rows["תיק שקנאי"]]
    assert app_client.get("/api/books/9999").status_code == 404


def test_edit_book_people_and_keys(app_client):
    """עריכה: כותר, סופר שנבחר מההשלמה, ז'אנרים, ISBN; התנגשות → 409."""
    rows = {r["title"]: r["id"] for r in app_client.get("/api/books").json()}
    a = app_client.get("/api/entities/author?q=Grisham").json()[0]
    d = app_client.patch(f"/api/books/{rows['המשרד']}", json={
        "title": "The Firm", "authors": [{"code": a["code"], "name": "John Grisham"}],
        "genres": ["מתח ובלש"], "isbn": "0-306-40615-2"}).json()
    assert d["title"] == "The Firm" and d["authors"][0]["name"] == "John Grisham"
    assert d["genres"] == ["מתח ובלש"] and d["isbn"] == "9780306406157"
    r = app_client.patch(f"/api/books/{rows['מיכאל שלי']}", json={"isbn": "9780306406157"})
    assert r.status_code == 409 and r.json()["detail"]["error"] == "key_conflict"


def test_personal_and_readings(app_client):
    """דירוג, סטטוס וקריאה; ימי קריאה ומהירות בטבלה; סיום לפני התחלה → 400."""
    rows = {r["title"]: r["id"] for r in app_client.get("/api/books").json()}
    bid = rows["תיק שקנאי"]
    assert app_client.put(f"/api/books/{bid}/personal", json={"rating": 4.5, "status": "נקרא"}).status_code == 200
    rid = app_client.post(f"/api/books/{bid}/readings", json={"start_date": "2026-01-01",
                                                              "finish_date": "2026-01-10"}).json()["id"]
    row = next(r for r in app_client.get("/api/books").json() if r["id"] == bid)
    assert (row["rating"], row["status"], row["reading_days"], row["pages_per_day"]) == (4.5, "נקרא", 10, 30.0)
    assert app_client.patch(f"/api/readings/{rid}", json={"finish_date": "2025-12-01"}).status_code == 400
    assert app_client.delete(f"/api/readings/{rid}").status_code == 200


def test_owners(app_client):
    """שינוי בעלות לעותק: רשימה ריקה = משותף."""
    row = next(r for r in app_client.get("/api/books").json() if r["title"] == "תיק שקנאי")
    cid = row["copy_list"][0]["id"]
    assert app_client.put(f"/api/copies/{cid}/owners", json={"user_ids": []}).status_code == 200
    row = next(r for r in app_client.get("/api/books").json() if r["title"] == "תיק שקנאי")
    assert row["owners"] == []


def test_review_queue(app_client):
    """התור: שם לא מוכר נפתר ביצירת סופר חדש, והספר מקושר."""
    items = app_client.get("/api/review").json()
    item = next(i for i in items if i["kind"] == "person_unknown")
    assert item["book"]["title"] == "אלנטריס"
    res = app_client.post(f"/api/review/{item['id']}/resolve", json={"create": True}).json()
    assert res["code"].startswith("A-")
    page = app_client.get(f"/api/entities/author/{res['code']}").json()
    assert page["books"][0]["title"] == "אלנטריס"


def test_create_book_duplicate(app_client):
    """הוספת ספר דרך ה-API, ו-409 על כפילות."""
    r = app_client.post("/api/books", json={"title": "חדש", "isbn": "080442957X"})
    assert r.status_code == 200 and r.json()["outcome"] == "created"
    r = app_client.post("/api/books", json={"title": "חדש", "isbn": "9780804429573"})
    assert r.status_code == 409 and r.json()["detail"]["error"] == "duplicate"


def test_genres_languages_prefs(app_client):
    """ז'אנרים (44), שפות (9) והעדפות תצוגה נשמרות לפרופיל."""
    assert len(app_client.get("/api/genres").json()) == 44
    assert len(app_client.get("/api/languages").json()) == 9
    app_client.put("/api/prefs", json={"columns": ["title", "authors"]})
    assert app_client.get("/api/prefs").json() == {"columns": ["title", "authors"]}


def test_entity_management(app_client):
    """מסך ניהול ישויות: רשימה, תיקון כתיב, שם ראשי, מחיקת שם, פיצול ומחיקה."""
    lst = app_client.get("/api/entity-list/author", params={"q": "גרישם"}).json()
    assert lst["total"] == 1
    item = lst["items"][0]
    assert item["books"] == 2 and "John Grisham" in item["others"]
    code = item["code"]
    page = app_client.get(f"/api/entities/author/{code}").json()
    en = next(n for n in page["names"] if n["name"] == "John Grisham")
    # תיקון כתיב
    r = app_client.patch(f"/api/entities/author/{code}/names/{en['id']}", json={"name": "John  Grishamm"})
    assert r.status_code == 200 and any(n["name"] == "John Grishamm" for n in r.json()["names"])
    # שם לא בשימוש אפשר למחוק; השם שבשימוש – לא
    he = next(n for n in page["names"] if n["name"] == "ג'ון גרישם")
    assert app_client.delete(f"/api/entities/author/{code}/names/{he['id']}").status_code == 400
    assert app_client.delete(f"/api/entities/author/{code}/names/{en['id']}").status_code == 200
    # ישות חדשה בלי ספרים: מחיקה מותרת; ישות עם ספרים → 409
    new = app_client.post("/api/entities/author", json={"name": "סופר זמני"}).json()
    assert app_client.delete(f"/api/entities/author/{new['code']}").status_code == 200
    assert app_client.delete(f"/api/entities/author/{code}").status_code == 409


def test_entity_split(app_client):
    """פיצול: שם נוסף והספרים שקושרו דרכו עוברים לישות חדשה."""
    code = app_client.get("/api/entity-list/author", params={"q": "גרישם"}).json()["items"][0]["code"]
    page = app_client.get(f"/api/entities/author/{code}").json()
    en = next(n for n in page["names"] if n["name"] == "John Grisham")
    r = app_client.post(f"/api/entities/author/{code}/split", json={"name_ids": [en["id"]]})
    assert r.status_code == 200 and r.json()["code"] != code
    assert [n["name"] for n in r.json()["names"]] == ["John Grisham"]


def test_genre_management(app_client):
    """ז'אנרים: יצירה, שינוי שם (הישן נשאר חלופי), צבע, הזזה, מיזוג ומחיקה."""
    r = app_client.post("/api/genres", json={"name": "מותחן משפטי"})
    assert r.status_code == 200
    gid = r.json()["id"]
    assert app_client.post("/api/genres", json={"name": "מותחן משפטי"}).status_code == 409
    genres = app_client.get("/api/genres").json()
    thriller = next(g for g in genres if g["name"] == "מתח ובלש")
    assert app_client.patch(f"/api/genres/{gid}", json={"name": "מתח משפטי", "color": "#aa3300",
                                                       "parent_id": thriller["id"]}).status_code == 200
    g = next(g for g in app_client.get("/api/genres").json() if g["id"] == gid)
    assert g["name"] == "מתח משפטי" and g["color"] == "#aa3300" and g["parent_id"] == thriller["id"]
    # מחזוריות אסורה
    assert app_client.patch(f"/api/genres/{thriller['id']}", json={"parent_id": gid}).status_code == 400
    # ספר בז'אנר החדש → אי אפשר למחוק; אחרי מיזוג לאב הספר עובר
    book = next(b for b in app_client.get("/api/books").json() if b["title"] == "המשרד")
    assert app_client.patch(f"/api/books/{book['id']}", json={"genres": ["מתח משפטי"]}).status_code == 200
    assert app_client.delete(f"/api/genres/{gid}").status_code == 400
    assert app_client.post("/api/genres/merge", json={"source": gid, "target": thriller["id"]}).status_code == 200
    detail = app_client.get(f"/api/books/{book['id']}").json()
    assert [x["name"] if isinstance(x, dict) else x for x in detail["genres"]] == ["מתח ובלש"]


def _b64(data: bytes) -> str:
    """תוכן קובץ ב-base64, כמו שהממשק שולח."""
    import base64
    return base64.b64encode(data).decode()


def test_receipts_flow(app_client):
    """קבלה: העלאה, כפילות לפי טביעת אצבע, קישור לשני עותקים, מילוי תאריך ומחיר,
    אזהרת סכומים, "שלא קושרו", צפייה בקובץ HTML מוגן ופרטיות."""
    r = app_client.post("/api/receipts", json={"filename": "קבלה סטימצקי.html", "data": _b64(b"<p>ok</p>"),
                                               "receipt_date": "2025-03-04", "store": "סטימצקי", "total": 98})
    assert r.status_code == 200 and r.json()["created"]
    rid = r.json()["id"]
    again = app_client.post("/api/receipts", json={"filename": "copy.html", "data": _b64(b"<p>ok</p>")}).json()
    assert again["id"] == rid and not again["created"]
    assert [x["id"] for x in app_client.get("/api/receipts", params={"unlinked": 1}).json()] == [rid]

    rows = app_client.get("/api/books").json()
    c1 = next(r for r in rows if r["title"] == "תיק שקנאי")["copy_list"][0]["id"]
    c2 = next(r for r in rows if r["title"] == "המשרד")["copy_list"][0]["id"]
    one = app_client.post(f"/api/receipts/{rid}/links", json={"copy_id": c1, "amount": 49}).json()
    assert set(one["filled"]) == {"purchase_date", "purchase_price"} and one["mismatch"] == 49.0
    two = app_client.post(f"/api/receipts/{rid}/links", json={"copy_id": c2, "amount": 39}).json()
    assert two["mismatch"] == 10.0 and len(two["links"]) == 2
    pelican = next(r for r in app_client.get("/api/books").json() if r["title"] == "תיק שקנאי")
    assert pelican["purchase_date"] == "2025-03-04" and pelican["purchase_price"] == 49
    assert app_client.get("/api/receipts", params={"unlinked": 1}).json() == []
    assert [x["id"] for x in app_client.get(f"/api/copies/{c1}/receipts").json()] == [rid]

    f = app_client.get(f"/api/receipts/{rid}/file")
    assert f.status_code == 200 and "sandbox" in f.headers["content-security-policy"]
    assert app_client.post("/api/receipts", json={"filename": "x.exe", "data": _b64(b"MZ")}).status_code == 400

    # פרופיל אחר לא רואה קבלה פרטית; אחרי שיתוף – רואה
    dana = next(p for p in app_client.get("/api/profiles").json() if p["name"] == "דנה")
    other = TestClient(app_client.app)
    tok = other.post("/api/login", json={"user_id": dana["id"], "pin": "1234"}).json()["token"]
    other.headers["Authorization"] = f"Bearer {tok}"
    assert other.get("/api/receipts").json() == []
    assert other.get(f"/api/receipts/{rid}/file").status_code == 403
    app_client.patch(f"/api/receipts/{rid}", json={"shared": True})
    assert [x["id"] for x in other.get("/api/receipts").json()] == [rid]
    assert other.delete(f"/api/receipts/{rid}").status_code == 403
    assert app_client.delete(f"/api/receipts/{rid}").status_code == 200


def test_export_csv(app_client):
    """CSV: BOM, CRLF, מירכאות, תאריכים dd/mm/yyyy, הגנה מנוסחאות ופרמטר טקסט."""
    book = next(r for r in app_client.get("/api/books").json() if r["title"] == "המשרד")
    app_client.put(f"/api/books/{book['id']}/personal", json={"notes": "=1+1", "status": "נקרא"})
    r = app_client.post("/api/export", json={"format": "csv", "columns": ["title", "authors", "year", "notes", "status"],
                                              "params": [{"key": "authors", "value": "גרישם"}]})
    assert r.status_code == 200
    raw = r.content
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    text = raw.decode("utf-8-sig")
    lines = text.strip().split("\r\n")
    assert lines[0] == '"שם","מחבר","שנה","הערות","סטטוס"'
    assert len(lines) == 3  # כותרת + 2 ספרי גרישם
    assert '"המשרד","ג\'ון גרישם",1991,"\'=1+1","נקרא"' in lines
    assert "UTF-8''" in r.headers["content-disposition"]


def test_export_xlsx_and_permissions(app_client):
    """Excel: RTL, כותרת מוקפאת, ISBN כטקסט, גיליון פרטי ייצוא; טבלה אחודה; הרשאות."""
    import io
    from openpyxl import load_workbook
    book = next(r for r in app_client.get("/api/books").json() if r["title"] == "תיק שקנאי")
    app_client.patch(f"/api/books/{book['id']}", json={"isbn": "9789650703479"})
    app_client.put(f"/api/books/{book['id']}/personal", json={"rating": 4})
    r = app_client.post("/api/export", json={"format": "xlsx", "columns": ["title", "isbn", "year", "rating"],
                                              "params": [{"key": "year", "low": "1992", "high": "2000"}]})
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.worksheets[0]
    assert ws.title == "ספריה – מנהל" and ws.sheet_view.rightToLeft and ws.freeze_panes == "A2"
    assert [c.value for c in ws[1]] == ["שם", "ISBN", "שנה", "דירוג"]
    assert ws.max_row == 2 and ws["B2"].value == "9789650703479" and ws["B2"].data_type == "s"
    assert ws["C2"].value == 1993 and ws["D2"].value == 4
    assert wb.sheetnames[1] == "פרטי ייצוא"
    # אחוד: עמודה אישית לכל פרופיל
    u = app_client.post("/api/export", json={"format": "xlsx", "mode": "unified", "columns": ["title", "rating"]})
    hdr = [c.value for c in load_workbook(io.BytesIO(u.content)).worksheets[0][1]]
    assert hdr == ["שם", "דירוג – מנהל", "דירוג – דנה"]
    # דנה (חברת בית) – רק את עצמה
    dana = next(p for p in app_client.get("/api/profiles").json() if p["name"] == "דנה")
    other = TestClient(app_client.app)
    other.headers["Authorization"] = "Bearer " + other.post("/api/login", json={"user_id": dana["id"], "pin": "1234"}).json()["token"]
    assert other.post("/api/export", json={"format": "csv", "mode": "unified"}).status_code == 403
    assert other.post("/api/export", json={"format": "csv", "profile_id": 1}).status_code == 403
    assert other.post("/api/export", json={"format": "csv", "only_owned": True}).status_code == 200


def test_reading_stats(app_client):
    """סטטיסטיקה: ממוצע ימים ועמודים ליום, לפי שנה, מהיר/איטי; פרופיל אחר – רק למנהל."""
    rows = {r["title"]: r for r in app_client.get("/api/books").json()}
    pelican, firm = rows["תיק שקנאי"]["id"], rows["המשרד"]["id"]
    app_client.patch(f"/api/books/{firm}", json={"actual_pages": 100})
    app_client.post(f"/api/books/{pelican}/readings", json={"start_date": "2025-01-01", "finish_date": "2025-01-10"})
    app_client.post(f"/api/books/{firm}/readings", json={"start_date": "2024-05-01", "finish_date": "2024-05-02"})
    app_client.post(f"/api/books/{firm}/readings", json={"start_date": "2025-06-01"})
    data = app_client.get("/api/reading-stats").json()
    d = data["detail"]
    assert d["finished"] == 2 and d["in_progress"] == 1 and d["pages"] == 400
    assert d["avg_days"] == 6.0 and d["avg_pages_per_day"] == 40.0  # (30 + 50) / 2
    assert [y["year"] for y in d["by_year"]] == [2025, 2024]
    assert d["fastest"][0]["title"] == "המשרד" and d["slowest"][0]["title"] == "תיק שקנאי"
    assert {p["name"] for p in data["profiles"]} == {"מנהל", "דנה"}
    dana = next(p for p in app_client.get("/api/profiles").json() if p["name"] == "דנה")
    other = TestClient(app_client.app)
    other.headers["Authorization"] = "Bearer " + other.post("/api/login", json={"user_id": dana["id"], "pin": "1234"}).json()["token"]
    assert other.get("/api/reading-stats", params={"profile_id": 1}).status_code == 403
    assert [p["name"] for p in other.get("/api/reading-stats").json()["profiles"]] == ["דנה"]
