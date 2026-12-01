"""בדיקות ללוגיקת הליבה: פרופילים, ספרים ועותקים, ישויות, ז'אנרים, שפות וקריאות.

הבדיקות כאן מכסות את תנאי הסיום של שלב 1 בתוכנית העבודה:
- אפשר ליצור ספר ועותק ולדרג אותו בשני פרופילים שונים;
- "ג'ון גרישם" ו-"John Grisham" הם אותו מזהה;
- ספר שני עם אותו ברקוד, ISBN ומהדורה מזוהה ככפילות.
"""

from datetime import date

import pytest
from sqlalchemy import select

from homelib.core import books as bk
from homelib.core import entities as ent
from homelib.core.genres import count_seed, descendants, display_name, find_genre, map_external_category
from homelib.core.languages import set_user_visibility, visible_languages
from homelib.core.personal import add_reading, get_personal, set_personal
from homelib.core.reading import compute, latest_reading, stats_for
from homelib.core.users import PermissionDenied, can, check_pin, create_user, delete_user, ensure_admin
from homelib.storage.models import Book, BookAuthor, BookGenre, CopyOwner, Genre


# ---------------------------------------------------------------- פרופילים

def test_admin_created_with_default_name(admin):
    """בהפעלה הראשונה נוצר פרופיל "מנהל"."""
    assert admin.name == "מנהל" and admin.role == "admin"


def test_roles(admin, member, child):
    """מיזוג – מנהל בלבד; עריכה – גם בן בית; ילד – נתונים אישיים בלבד."""
    assert can(admin, "entity.merge") and not can(member, "entity.merge")
    assert can(member, "book.edit") and not can(child, "book.edit")
    assert can(child, "personal.edit")


def test_pin(session, admin):
    """PIN נשמר כגיבוב ונבדק נכון."""
    u = create_user(session, admin, "יעל", pin="1234")
    assert u.pin_hash and "1234" not in u.pin_hash
    assert check_pin(u, "1234") and not check_pin(u, "0000") and not check_pin(u, None)


def test_cannot_delete_last_admin(session, admin):
    """אי אפשר למחוק את המנהל האחרון."""
    with pytest.raises(PermissionDenied):
        delete_user(session, admin, admin)


def test_delete_user_makes_copies_shared(session, admin, member):
    """מחיקת פרופיל בלי העברה: העותקים שלו הופכים למשותפים."""
    book, copy, _ = bk.create_book(session, member, title="ספר של דנה")
    assert bk.owners_of(session, copy) == [member.id]
    delete_user(session, admin, member)
    assert bk.owners_of(session, copy) == []


# ---------------------------------------------------------------- ספר ועותק

def test_create_book_with_copy_and_two_ratings(session, admin, member):
    """תנאי סיום: ספר + עותק, ודירוג שונה בשני פרופילים."""
    book, copy, outcome = bk.create_book(session, admin, title="מיכאל שלי", authors=["עמוס עוז"],
                                         publisher="עם עובד", isbn="965-13-0000-?", year=1968)
    assert outcome == "created" and book.code == "B-000001" and copy.code == "B-000001-1"
    set_personal(session, admin, book, rating=5, status="נקרא")
    set_personal(session, member, book, rating=3.5)
    assert get_personal(session, admin, book).rating == 5
    assert float(get_personal(session, member, book).rating) == 3.5


def test_rating_range(session, admin):
    """דירוג מחוץ לטווח 0–5 נדחה."""
    book, _, _ = bk.create_book(session, admin, title="X")
    with pytest.raises(ValueError):
        set_personal(session, admin, book, rating=6)


def test_duplicate_by_barcode_isbn_edition(session, admin):
    """תנאי סיום: אותו ברקוד+ISBN+מהדורה (בכתיב אחר) מזוהה ככפילות."""
    bk.create_book(session, admin, title="ספר", isbn="0-306-40615-2", edition="מהדורה ראשונה")
    with pytest.raises(bk.DuplicateBook):
        bk.create_book(session, admin, title="ספר", isbn="9780306406157", edition="1st ed.")


def test_other_edition_is_not_duplicate(session, admin):
    """מהדורה אחרת של אותו ISBN היא ספר אחר."""
    bk.create_book(session, admin, title="ספר", isbn="9780306406157", edition="1")
    b2, _, outcome = bk.create_book(session, admin, title="ספר", isbn="9780306406157", edition="2")
    assert outcome == "created" and b2.code == "B-000002"


def test_duplicate_options_open_and_copy(session, admin):
    """"פתח קיים" לא יוצר כלום; "עותק נוסף" יוצר B-xxxxxx-2."""
    b1, _, _ = bk.create_book(session, admin, title="ספר", isbn="9780306406157")
    b, _, outcome = bk.create_book(session, admin, title="ספר", isbn="9780306406157", on_duplicate="open")
    assert (b.id, outcome) == (b1.id, "opened")
    b, c2, outcome = bk.create_book(session, admin, title="ספר", isbn="9780306406157", on_duplicate="copy")
    assert outcome == "copy_added" and c2.code == f"{b1.code}-2"


def test_duplicate_without_barcode(session, admin):
    """ספר בלי ברקוד/ISBN: כפילות לפי שם + סופר + הוצאה + שנה."""
    bk.create_book(session, admin, title="שירים", authors=["רחל"], publisher="דביר", year=1930)
    with pytest.raises(bk.DuplicateBook):
        bk.create_book(session, admin, title="שִׁירִים", authors=["רחל"], publisher="דביר", year=1930)
    _, _, outcome = bk.create_book(session, admin, title="שירים", authors=["רחל"], publisher="דביר", year=1935)
    assert outcome == "created"


def test_key_conflict_on_update(session, admin):
    """שינוי ISBN לערך של ספר אחר → KeyConflict, והספר לא משתנה."""
    bk.create_book(session, admin, title="א", isbn="9780306406157")
    b2, _, _ = bk.create_book(session, admin, title="ב", isbn="9780804429573")
    with pytest.raises(bk.KeyConflict):
        bk.update_keys(session, admin, b2, isbn="0306406152")
    assert b2.isbn13 == "9780804429573"


def test_book_ids_not_recycled(session, admin):
    """מזהה של ספר שנמחק לא מוקצה שוב."""
    b1, _, _ = bk.create_book(session, admin, title="א")
    bk.delete_book(session, admin, b1)
    b2, _, _ = bk.create_book(session, admin, title="ב")
    assert b2.code == "B-000002"


def test_shared_copy_and_my_books(session, admin, member):
    """עותק בלי בעלים = משותף; "הספרים שלי" לפי בעלות על עותק."""
    b, c, _ = bk.create_book(session, admin, title="משותף", copy=bk.CopyInput(owners=[]))
    assert bk.owners_of(session, c) == []
    bk.set_owners(session, member, c, [member])
    assert [x.id for x in bk.books_owned_by(session, member)] == [b.id]


def test_child_cannot_add_book(session, child):
    """ילד לא יכול להוסיף ספר."""
    with pytest.raises(PermissionDenied):
        bk.create_book(session, child, title="X")


def test_search(session, admin):
    """חיפוש מלא מוצא ספר לפי שם הסופר בשפה אחרת ובלי ניקוד."""
    a = ent.create_entity(session, admin, "author", "ג'ון גרישם")
    ent.add_name(session, admin, "author", a, "John Grisham")
    book, _, _ = bk.create_book(session, admin, title="תיק שַׁקְנַאי",
                                authors=[bk.EntityRef(a, a.names[0])])
    assert [b.id for b in bk.search_books(session, "Grisham")] == [book.id]
    assert [b.id for b in bk.search_books(session, "תיק שקנאי")] == [book.id]


# ---------------------------------------------------------------- ישויות

def test_grisham_one_id_two_names(session, admin):
    """תנאי סיום: שני שמות, מזהה אחד; כל ספר שומר את השם ששימש בו."""
    a = ent.create_entity(session, admin, "author", "ג'ון גרישם")
    en = ent.add_name(session, admin, "author", a, "John Grisham")
    he_book, _, _ = bk.create_book(session, admin, title="תיק שקנאי", authors=["ג'ון גרישם"])
    en_book, _, _ = bk.create_book(session, admin, title="The Pelican Brief", authors=["John Grisham"])
    links = {l.book_id: l for l in session.scalars(select(BookAuthor))}
    assert links[he_book.id].entity_id == links[en_book.id].entity_id == a.id
    assert links[en_book.id].name_id == en.id
    assert ent.display_name(a, "en") == "John Grisham" and ent.display_name(a, "he") == "ג'ון גרישם"


def test_autocomplete(session, admin):
    """השלמה לפי תחילת מילה, עם שאר השמות של הישות."""
    a = ent.create_entity(session, admin, "author", "ג'ון גרישם")
    ent.add_name(session, admin, "author", a, "John Grisham")
    res = ent.autocomplete(session, "author", "גריש")
    assert len(res) == 1 and res[0].entity.id == a.id and res[0].others[0].name == "John Grisham"


def test_ambiguous_name(session, admin):
    """שם שתואם לשתי ישויות → AmbiguousName עם שני מועמדים."""
    ent.create_entity(session, admin, "author", "רחל שור")
    ent.create_entity(session, admin, "author", "רחל שור")
    with pytest.raises(ent.AmbiguousName) as e:
        bk.create_book(session, admin, title="שירים", authors=["רחל שור"])
    assert len(e.value.candidates) == 2


def test_merge_entities(session, admin):
    """מיזוג: הספרים והשמות עוברים, כפילות שם לא נוצרת, ומזהים חיצוניים נשמרים."""
    a1 = ent.create_entity(session, admin, "author", "ג'ון גרישם", wikidata_id="Q106465")
    a2 = ent.create_entity(session, admin, "author", "John Grisham")
    ent.add_name(session, admin, "author", a2, "ג'ון גרישם")
    b, _, _ = bk.create_book(session, admin, title="The Firm", authors=[bk.EntityRef(a2, a2.names[0])])
    ent.merge_entities(session, admin, "author", a2, a1)
    assert ent.book_count(session, "author", a1) == 1
    assert sorted(n.name for n in a1.names) == sorted(["ג'ון גרישם", "John Grisham"])
    assert a1.wikidata_id == "Q106465"


def test_merge_requires_admin(session, admin, member):
    """בן בית לא יכול למזג."""
    a1 = ent.create_entity(session, member, "author", "א")
    a2 = ent.create_entity(session, member, "author", "ב")
    with pytest.raises(PermissionDenied):
        ent.merge_entities(session, member, "author", a2, a1)


def test_split_entity(session, admin):
    """פיצול: השם שנבחר והספרים שקושרו דרכו עוברים לישות חדשה."""
    a = ent.create_entity(session, admin, "author", "יצחק עברי")
    other = ent.add_name(session, admin, "author", a, "Isaac Ivry")
    b, _, _ = bk.create_book(session, admin, title="Essays", authors=[bk.EntityRef(a, other)])
    new = ent.split_entity(session, admin, "author", a, [other.id])
    assert new.code != a.code and ent.book_count(session, "author", new) == 1
    assert ent.book_count(session, "author", a) == 0


def test_delete_entity_in_use(session, admin):
    """ישות עם ספרים לא נמחקת."""
    bk.create_book(session, admin, title="X", authors=["מישהו"])
    a = ent.exact_matches(session, "author", "מישהו")[0]
    with pytest.raises(ent.EntityInUse):
        ent.delete_entity(session, admin, "author", a)


def test_editor_role_and_publisher_merge(session, admin):
    """עורך עם תפקיד; מיזוג הוצאות מעביר את הספר."""
    b, _, _ = bk.create_book(session, admin, title="אנתולוגיה", editors=[bk.EditorInput("דן מירון", "עורך ספרותי")],
                             publisher="עם עובד")
    p_dup = ent.create_entity(session, admin, "publisher", "Am Oved")
    p = ent.exact_matches(session, "publisher", "עם עובד")[0]
    ent.merge_entities(session, admin, "publisher", p, p_dup)
    assert b.publisher_id == p_dup.id


# ---------------------------------------------------------------- ז'אנרים ושפות

def test_genre_seed(session):
    """רשימת הבסיס: 44 ז'אנרים, 6 עליונים, ספרי קודש תחת יהדות."""
    assert count_seed() == 44
    assert session.query(Genre).count() == 44
    assert session.query(Genre).filter(Genre.parent_id.is_(None)).count() == 6
    holy = find_genre(session, "ספרי קודש")
    assert display_name(session.get(Genre, holy.parent_id)) == "יהדות"


def test_genre_descendants_and_primary(session, admin):
    """סינון לפי "סיפורת" כולל פנטזיה; הז'אנר הראשון בספר הוא הראשי."""
    fiction = find_genre(session, "סיפורת")
    names = {display_name(g) for g in descendants(session, fiction)}
    assert {"פנטזיה", "מדע בדיוני"} <= names
    b, _, _ = bk.create_book(session, admin, title="X", genres=["פנטזיה", "Science Fiction"])
    rows = session.scalars(select(BookGenre).where(BookGenre.book_id == b.id)).all()
    assert sum(r.is_primary for r in rows) == 1 and len(rows) == 2


def test_external_category_mapping(session, admin):
    """קטגוריה חיצונית שמופתה לז'אנר נמצאת בפעם הבאה."""
    thr = find_genre(session, "מתח ובלש")
    map_external_category(session, admin, thr, "Fiction / Thrillers / Legal")
    assert find_genre(session, "fiction / thrillers / legal").id == thr.id


def test_language_visibility(session, admin):
    """פרופיל יכול להסתיר שפה לעצמו; שפה שנבחרה בספר מוצגת תמיד."""
    set_user_visibility(session, admin, "la", False)
    codes = [l.code for l in visible_languages(session, admin)]
    assert "la" not in codes and codes[0] == "he" and len(codes) == 8
    assert "la" in [l.code for l in visible_languages(session, admin, always_include=["la"])]


# ---------------------------------------------------------------- קריאות

def test_reading_days_and_speed():
    """ימי קריאה כוללים, מהירות, ספר בקריאה, נתונים חסרים וסיום לפני התחלה."""
    assert compute(date(2026, 1, 1), date(2026, 1, 1), 100).days == 1
    s = compute(date(2026, 1, 1), date(2026, 1, 10), 300)
    assert (s.days, s.pages_per_day) == (10, 30.0)
    s = compute(date(2026, 1, 1), None, 300, today=date(2026, 1, 5))
    assert (s.days, s.in_progress, s.pages_per_day) == (5, True, None)
    assert compute(None, None, 10).hint == "חסר תאריך התחלה"
    assert compute(date(2026, 1, 1), date(2026, 1, 2), None).hint == "חסרים עמודים בפועל"
    assert compute(date(2026, 1, 5), date(2026, 1, 1), 10).error


def test_latest_reading(session, admin):
    """בטבלה מוצגת הקריאה האחרונה של הפרופיל."""
    b, _, _ = bk.create_book(session, admin, title="X", actual_pages=200)
    add_reading(session, admin, b, date(2025, 1, 1), date(2025, 1, 4))
    r2 = add_reading(session, admin, b, date(2026, 3, 1), date(2026, 3, 10))
    last = latest_reading(session, admin.id, b.id)
    assert last.id == r2.id and stats_for(last, b).pages_per_day == 20.0
    with pytest.raises(ValueError):
        add_reading(session, admin, b, date(2026, 3, 10), date(2026, 3, 1))
