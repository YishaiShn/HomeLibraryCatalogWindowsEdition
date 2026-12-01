"""בדיקות לייבואים: הוצאות, authors_master, ייבוא כללי מקובץ, וה-API של שלב 1.

הקבצים כאן הם דוגמאות קטנות באותו מבנה כמו הקבצים האמיתיים. בדיקה נוספת
(test_real_files) מריצה את הקבצים האמיתיים, אם משתנה הסביבה
HOMELIB_SOURCE_DIR מצביע על התיקייה שבה הם נמצאים.
"""

from __future__ import annotations

import csv
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from homelib.api.app import create_app
from homelib.bootstrap import init_catalog
from homelib.core import entities as ent
from homelib.importers.authors import import_authors_master, is_translator, row_names
from homelib.importers.entities_file import import_entities_file
from homelib.importers.publishers import import_publishers
from homelib.storage.models import Author, Publisher, Translator

AUTHOR_COLS = ["wikidata_id", "name_he", "name_en", "aliases_he", "aliases_en", "birth_date", "death_date",
               "gender", "birthplace", "occupations", "nli_id", "viaf_id", "hewiki_url", "benyehuda_id",
               "benyehuda_url", "benyehuda_name", "benyehuda_works", "benyehuda_gender", "benyehuda_periods",
               "benyehuda_genres", "benyehuda_languages", "benyehuda_copyright", "source"]


def _write_csv(path: Path, cols: list[str], rows: list[dict]) -> Path:
    """כותבת CSV בקידוד UTF-8 עם BOM, כמו קבצי המקור."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})
    return path


def test_row_names_rules():
    """כללי השמות: ראשי עברי ואנגלי, שמות נוספים, שם בן־יהודה, ושם ריק מסונן."""
    names = row_names({"name_he": "עמוס עוז", "name_en": "Amos Oz", "aliases_he": "עמוס קלוזנר | ?",
                       "benyehuda_name": "עוז, עמוס"})
    assert [(n, l, p) for n, l, p, _ in names] == [
        ("עמוס עוז", "he", True), ("Amos Oz", "en", True), ("עמוס קלוזנר", "he", False), ("עוז, עמוס", "he", False)]
    assert is_translator({"occupations": "סופרת; מתרגמת"}) and not is_translator({"occupations": "משורר"})


def test_import_authors_master(session, tmp_path):
    """ייבוא: סופר, סופר-מתרגם, שורה בלי שם; והרצה חוזרת לא משכפלת."""
    path = _write_csv(tmp_path / "authors.csv", AUTHOR_COLS, [
        {"wikidata_id": "Q151872", "name_he": "עמוס עוז", "name_en": "Amos Oz", "benyehuda_id": "3247",
         "benyehuda_name": "עוז, עמוס", "occupations": "סופר", "birth_date": "1939-05-04", "gender": "זכר"},
        {"wikidata_id": "Q7016380", "name_he": "יצחק עברי", "name_en": "Isaac Ivry",
         "occupations": "מתרגם; מסאי", "benyehuda_id": "4277"},
        {"wikidata_id": "Q4103043"},
        {"benyehuda_id": "9999", "name_he": "פלוני אלמוני", "benyehuda_name": "אלמוני, פלוני", "benyehuda_gender": "לא ידוע"},
    ])
    rep = import_authors_master(session, path)
    assert rep.created["authors"] == 3 and rep.created["translators"] == 1 and len(rep.skipped) == 1
    oz = ent.exact_matches(session, "author", "Amos Oz")[0]
    assert oz.wikidata_id == "Q151872" and ent.display_name(oz, "he") == "עמוס עוז" and oz.gender == "זכר"
    assert ent.exact_matches(session, "translator", "יצחק עברי")[0].wikidata_id == "Q7016380"
    assert ent.exact_matches(session, "author", "פלוני אלמוני")[0].gender is None
    again = import_authors_master(session, path)
    assert again.created["authors"] == 0 and session.query(Author).count() == 3
    assert session.query(Translator).count() == 1


def test_import_publishers_with_icon(session, paths, tmp_path):
    """ייבוא הוצאות: שם עברי ראשי, שם אנגלי נוסף, אייקון מועתק, הרצה חוזרת."""
    (tmp_path / "publisher_icons").mkdir()
    (tmp_path / "publisher_icons" / "Q2840776.svg").write_text("<svg/>")
    cols = ["QID", "שם בעברית", "שם באנגלית", "אייקון", "ערך בוויקיפדיה העברית", "סוג", "שנת ייסוד",
            "מיקום מטה", "קישור ויקינתונים", "מקור האייקון", "רישיון האייקון"]
    path = _write_csv(tmp_path / "pubs.csv", cols, [
        {"QID": "Q2840776", "שם בעברית": "עם עובד", "שם באנגלית": "Am Oved",
         "אייקון": "publisher_icons/Q2840776.svg", "שנת ייסוד": "1942", "רישיון האייקון": "Public domain"},
        {"QID": "Q6550410", "שם בעברית": "Ibis Editions", "שנת ייסוד": "2019"},
    ])
    rep = import_publishers(session, path, paths)
    assert rep.created["publishers"] == 2 and rep.created["icons"] == 1
    am = ent.exact_matches(session, "publisher", "Am Oved")[0]
    assert am.icon_path == "publisher_icons/Q2840776.svg" and (paths.root / am.icon_path).exists()
    ibis = ent.exact_matches(session, "publisher", "Ibis Editions")[0]
    assert ibis.names[0].language_code == "en"
    import_publishers(session, path, paths)
    assert session.query(Publisher).count() == 2


def test_import_entities_txt_csv_xlsx(session, admin, tmp_path):
    """ייבוא כללי: TXT, CSV עם alias_of ושפה, ו-Excel."""
    (tmp_path / "eds.txt").write_text("דן מירון\nמנחם פרי\n\nדן מירון\n", encoding="utf-8")
    rep = import_entities_file(session, admin, "editor", tmp_path / "eds.txt")
    assert rep.created["entities"] == 2 and rep.skipped == [("דן מירון", "כבר קיים")]
    miron = ent.exact_matches(session, "editor", "דן מירון")[0]
    _write_csv(tmp_path / "names.csv", ["שם", "שפה", "שם נוסף של"], [
        {"שם": "Dan Miron", "שפה": "אנגלית", "שם נוסף של": miron.code},
        {"שם": "X", "שם נוסף של": "E-9999"},
    ])
    rep = import_entities_file(session, admin, "editor", tmp_path / "names.csv")
    assert rep.created["names"] == 1 and ent.display_name(miron, "en") == "Dan Miron"
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["name", "language"])
    wb.active.append(["כנרת", "he"])
    wb.save(tmp_path / "pubs.xlsx")
    rep = import_entities_file(session, admin, "publisher", tmp_path / "pubs.xlsx")
    assert rep.created["entities"] == 1


def test_api_health_and_stats(tmp_path):
    """שלד ה-API: בדיקת תקינות וספירות (44 ז'אנרים, 9 שפות, פרופיל אחד)."""
    catalog = init_catalog(tmp_path / "api")
    client = TestClient(create_app(catalog))
    assert client.get("/api/health").json()["ok"] is True
    stats = client.get("/api/stats").json()
    assert (stats["genres"], stats["languages"], stats["users"]) == (44, 9, 1)


def test_server_refuses_non_loopback(tmp_path):
    """השרת מסרב להאזין לכתובת שאינה המחשב עצמו."""
    from homelib.api.app import run
    with pytest.raises(ValueError):
        run(init_catalog(tmp_path / "x"), host="0.0.0.0")


@pytest.mark.skipif(not os.environ.get("HOMELIB_SOURCE_DIR"), reason="HOMELIB_SOURCE_DIR לא מוגדר")
def test_real_files(session, paths):
    """הקבצים האמיתיים: 8,316 שורות → 8,285 סופרים (31 בלי שם), 313 הוצאות, 25 אייקונים."""
    src = Path(os.environ["HOMELIB_SOURCE_DIR"])
    rep = import_authors_master(session, src / "authors_master_2026-12-01.csv")
    assert rep.created["authors"] == 8285 and len(rep.skipped) == 31
    rep = import_publishers(session, src / "israeli_publishers_hewiki.csv", paths)
    assert rep.created["publishers"] == 313 and rep.created["icons"] == 25
