"""מודול storage.models – מודל הנתונים של הקטלוג (תוכנית האב, סעיף 4.3).

תפקיד המודול
------------
כאן מוגדרות כל הטבלאות כמחלקות SQLAlchemy. המיגרציה הראשונה
(migrations/versions/0001_initial_schema.py) נוצרה מהמחלקות האלה, וכל שינוי
עתידי במחלקה מחייב מיגרציה חדשה – לא עורכים מסד קיים ידנית.

מבנה הנתונים בקצרה
-------------------
- מערכת: settings (הגדרות), id_counters (מוני מזהים שלא ממוחזרים).
- פרופילים: users, ו-user_language_prefs (אילו שפות כל פרופיל רואה).
- שפות: languages – 9 שפות בסיס עם כיוון כתיבה (4.10).
- ישויות עם שמות (4.5, 4.6): authors / translators / editors / publishers,
  לכל אחת טבלת שמות *_names. לישות מזהה קבוע אחד (A-0001), ולה שמות רבים
  בשפות שונות ("ג'ון גרישם" ו-"John Grisham" = אותו A-xxxx).
- ז'אנרים (4.9): genres (עץ עם ז'אנר אב) + genre_names.
- ספר ועותק (4.8): books מחזיק את מה שמשותף לכל העותקים; copies מחזיק את
  מה ששייך לעותק פיזי (מיקום, רכישה, בעלים, השאלות). קישורי ספר↔ישות
  (book_authors וכו') שומרים גם את מזהה השם ששימש בספר הזה.
- קבלות (4.7): receipts + copy_receipts.
- נתונים אישיים (4.4, 4.11): user_books (סטטוס, דירוג, הערות) ו-readings
  (קריאות עם תאריכים; ימי קריאה ומהירות מחושבים ולא נשמרים).
- סנכרון ותורים: notion_links, sync_outbox, sync_conflicts, ai_suggestions,
  review_queue (תור "לאישור"), provider_cache.

מוסכמה לשמות: עמודה *_norm מכילה צורה מנורמלת (core.normalize.normalize_name)
לחיפוש ולהשוואה; היא נכתבת תמיד יחד עם העמודה המקורית.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """מחזירה את הזמן הנוכחי ב-UTC עם אזור זמן מפורש.

    משמשת כערך ברירת מחדל לעמודות created_at / updated_at, כדי שכל
    חותמות הזמן במסד יהיו באותו אזור זמן.
    """
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """מחלקת הבסיס של כל הטבלאות; Base.metadata משמש את Alembic."""


class Timestamps:
    """תוספת לטבלה: created_at (מועד יצירה) ו-updated_at (מתעדכן בכל שינוי)."""

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------- מערכת

class Setting(Base):
    """הגדרה כללית של הבית בצורת מפתח → ערך JSON (למשל שפות ברירת מחדל)."""

    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[object] = mapped_column(JSON, nullable=True)


class IdCounter(Base):
    """מונה מזהים לכל קידומת (B, A, T, E, P, G).

    המזהה הבא הוא last+1. המונה לא יורד לעולם, ולכן מזהה של ספר או ישות
    שנמחקו או מוזגו לא יוקצה שוב (סעיף 4.8: "לא ממוחזר").
    """

    __tablename__ = "id_counters"
    prefix: Mapped[str] = mapped_column(String(4), primary_key=True)
    last: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------- פרופילים

class User(Timestamps, Base):
    """פרופיל של בן בית.

    Attributes:
        role: admin (מנהל), member (בן בית) או child (ילד – צפייה ונתונים
            אישיים בלבד). ההרשאות עצמן מוגדרות ב-core.users.
        pin_hash: גיבוב scrypt של קוד PIN אופציונלי; None = בלי PIN.
        is_notion_linked: True רק לפרופיל שהנתונים האישיים שלו מסונכרנים
            ל-Notion (פרופיל המנהל).
        is_active: False = פרופיל מושבת שנתוניו האישיים נשמרו.
    """

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role in ('admin','member','child')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    role: Mapped[str] = mapped_column(String(10), default="member")
    color: Mapped[str | None] = mapped_column(String(20))
    avatar_path: Mapped[str | None] = mapped_column(String(500))
    pin_hash: Mapped[str | None] = mapped_column(String(300))
    is_notion_linked: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------------------------------------------------------------- שפות

class Language(Base):
    """שפה (סעיף 4.10).

    Attributes:
        code: קוד ISO 639 (he, en, yi...).
        name_he: השם בעברית, כפי שמוצג בממשק וב-Notion ("אנגלית").
        name_native: השם בשפה עצמה ("English").
        direction: rtl או ltr – קובע את כיוון התצוגה של שם, תקציר והערות.
        sort_order: סדר ברשימות.
        default_visible: האם מוצגת כברירת מחדל לכל הבית (המנהל קובע).
    """

    __tablename__ = "languages"
    __table_args__ = (CheckConstraint("direction in ('rtl','ltr')", name="ck_languages_direction"),)

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name_he: Mapped[str] = mapped_column(String(100))
    name_native: Mapped[str] = mapped_column(String(100))
    direction: Mapped[str] = mapped_column(String(3), default="ltr")
    sort_order: Mapped[int] = mapped_column(Integer, default=100)
    default_visible: Mapped[bool] = mapped_column(Boolean, default=True)


class UserLanguagePref(Base):
    """העדפת תצוגה של שפה לפרופיל מסוים; גוברת על ברירת המחדל של הבית."""

    __tablename__ = "user_language_prefs"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    language_code: Mapped[str] = mapped_column(ForeignKey("languages.code", ondelete="CASCADE"), primary_key=True)
    visible: Mapped[bool] = mapped_column(Boolean)


# ---------------------------------------------------------------- ישויות עם שמות

class _PersonColumns:
    """עמודות משותפות לסופר, מתרגם ועורך: תאריכים, מגדר ומזהים חיצוניים.

    wikidata_id / nli_id / viaf_id / benyehuda_id – מזהים במאגרים חיצוניים,
    משמשים לזיהוי חד-ערכי בייבוא חוזר. extra – שדות נוספים מהמקור (JSON).
    """

    birth_date: Mapped[str | None] = mapped_column(String(20))
    death_date: Mapped[str | None] = mapped_column(String(20))
    gender: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    wikidata_id: Mapped[str | None] = mapped_column(String(20), index=True)
    nli_id: Mapped[str | None] = mapped_column(String(40))
    viaf_id: Mapped[str | None] = mapped_column(String(40))
    benyehuda_id: Mapped[str | None] = mapped_column(String(20), index=True)
    hewiki_url: Mapped[str | None] = mapped_column(String(500))
    extra: Mapped[dict | None] = mapped_column(JSON)


class _NameColumns:
    """עמודות משותפות לכל טבלאות השמות (*_names).

    Attributes:
        name: השם כפי שנכתב.
        name_norm: הצורה המנורמלת לחיפוש ולהשוואה.
        language_code: שפת השם (מטבלת languages); None = לא ידוע.
        is_primary: השם הראשי של הישות בשפה הזאת (אחד לכל שפה).
        source: מאיפה הגיע השם (wikidata, benyehuda, manual, notion...).
    """

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    name_norm: Mapped[str] = mapped_column(String(300), index=True)
    language_code: Mapped[str | None] = mapped_column(ForeignKey("languages.code"))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str | None] = mapped_column(String(50))


class Author(_PersonColumns, Timestamps, Base):
    """סופר/מחבר; code = A-0001. שמותיו ב-AuthorName."""

    __tablename__ = "authors"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    names: Mapped[list["AuthorName"]] = relationship(back_populates="entity", cascade="all, delete-orphan")


class AuthorName(_NameColumns, Base):
    """שם אחד של סופר (כתיב בשפה מסוימת, שם עט, צורת "משפחה, פרטי")."""

    __tablename__ = "author_names"
    entity_id: Mapped[int] = mapped_column("author_id", ForeignKey("authors.id", ondelete="CASCADE"), index=True)
    entity: Mapped[Author] = relationship(back_populates="names")


class Translator(_PersonColumns, Timestamps, Base):
    """מתרגם; code = T-0001. טבלה נפרדת מסופרים לפי החלטת המשתמש."""

    __tablename__ = "translators"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    names: Mapped[list["TranslatorName"]] = relationship(back_populates="entity", cascade="all, delete-orphan")


class TranslatorName(_NameColumns, Base):
    """שם אחד של מתרגם."""

    __tablename__ = "translator_names"
    entity_id: Mapped[int] = mapped_column("translator_id", ForeignKey("translators.id", ondelete="CASCADE"), index=True)
    entity: Mapped[Translator] = relationship(back_populates="names")


class Editor(_PersonColumns, Timestamps, Base):
    """עורך; code = E-0001. התפקיד (עורך ספרותי וכו') נשמר בקישור לספר."""

    __tablename__ = "editors"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    names: Mapped[list["EditorName"]] = relationship(back_populates="entity", cascade="all, delete-orphan")


class EditorName(_NameColumns, Base):
    """שם אחד של עורך."""

    __tablename__ = "editor_names"
    entity_id: Mapped[int] = mapped_column("editor_id", ForeignKey("editors.id", ondelete="CASCADE"), index=True)
    entity: Mapped[Editor] = relationship(back_populates="names")


class Publisher(Timestamps, Base):
    """הוצאה לאור; code = P-0001.

    Attributes:
        icon_path: נתיב יחסי לאייקון בתוך תיקיית הנתונים (publisher_icons/...).
            אם אין – הממשק מציג favicon של האתר או מונוגרמה.
        icon_source / icon_license: מאיפה האייקון ובאיזה רישיון.
        wikidata_id: QID מוויקינתונים, משמש לזיהוי בייבוא חוזר.
        hewiki_title: שם הערך בוויקיפדיה העברית.
    """

    __tablename__ = "publishers"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    icon_path: Mapped[str | None] = mapped_column(String(500))
    icon_source: Mapped[str | None] = mapped_column(String(500))
    icon_license: Mapped[str | None] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(500))
    founded: Mapped[str | None] = mapped_column(String(20))
    headquarters: Mapped[str | None] = mapped_column(String(200))
    wikidata_id: Mapped[str | None] = mapped_column(String(20), index=True)
    hewiki_title: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(Text)
    extra: Mapped[dict | None] = mapped_column(JSON)
    names: Mapped[list["PublisherName"]] = relationship(back_populates="entity", cascade="all, delete-orphan")


class PublisherName(_NameColumns, Base):
    """שם אחד של הוצאה (למשל "עם עובד" ו-"Am Oved")."""

    __tablename__ = "publisher_names"
    entity_id: Mapped[int] = mapped_column("publisher_id", ForeignKey("publishers.id", ondelete="CASCADE"), index=True)
    entity: Mapped[Publisher] = relationship(back_populates="names")


# ---------------------------------------------------------------- ז'אנרים (4.9)

class Genre(Timestamps, Base):
    """ז'אנר; code = G-001.

    Attributes:
        parent_id: ז'אנר האב (None = ז'אנר עליון). סינון לפי אב כולל את
            כל הצאצאים.
        color: צבע לתצוגה בגריד.
        from_notion: True לז'אנר שקיים היום ב-Notion.
    """

    __tablename__ = "genres"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("genres.id", ondelete="SET NULL"), index=True)
    color: Mapped[str | None] = mapped_column(String(20))
    sort_order: Mapped[int] = mapped_column(Integer, default=100)
    description: Mapped[str | None] = mapped_column(Text)
    from_notion: Mapped[bool] = mapped_column(Boolean, default=False)
    names: Mapped[list["GenreName"]] = relationship(back_populates="genre", cascade="all, delete-orphan")


class GenreName(Base):
    """שם של ז'אנר.

    kind:
        name – שם ראשי בשפה (עברית/אנגלית);
        alias – שם חלופי שהמשתמש הוסיף;
        external – קטגוריה ממקור חיצוני ("Fiction / Thrillers") שהותאמה
            לז'אנר, כדי שההחלטה תיזכר בפעם הבאה.
    """

    __tablename__ = "genre_names"
    __table_args__ = (CheckConstraint("kind in ('name','alias','external')", name="ck_genre_names_kind"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    genre_id: Mapped[int] = mapped_column(ForeignKey("genres.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    name_norm: Mapped[str] = mapped_column(String(300), index=True)
    language_code: Mapped[str | None] = mapped_column(ForeignKey("languages.code"))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    kind: Mapped[str] = mapped_column(String(10), default="name")
    genre: Mapped[Genre] = relationship(back_populates="names")


# ---------------------------------------------------------------- ספרים ועותקים (4.8)

class Book(Timestamps, Base):
    """ספר (כותר במהדורה מסוימת) – מה שמשותף לכל העותקים שלו.

    Attributes:
        code: מזהה קבוע B-000123; לא נגזר מהברקוד ולא ממוחזר.
        title_norm: הכותר בצורה מנורמלת (לבדיקת כפילויות ולמיון).
        barcode / barcode_norm: הברקוד כפי שהוזן / ספרות בלבד.
        isbn13: ISBN תמיד בצורת 13 ספרות (ISBN-10 מומר).
        edition / edition_num: המהדורה כפי שנכתבה / כמספר ("מהדורה ראשונה" = 1).
        uniq_key: "ברקוד|ISBN|מהדורה" – מפתח הייחודיות. None לספר בלי ברקוד
            ובלי ISBN; אז בדיקת הכפילויות היא לפי שם+סופר+הוצאה+שנה.
        pages / actual_pages: מספר העמודים הרשמי / בפועל (למהירות קריאה).
        language_code / original_language_code: שפת הספר / שפת המקור בתרגום.
        publisher_id / publisher_name_id: ההוצאה, והשם שלה שהופיע בספר.
        cover_id: העטיפה הראשית (טבלת covers).
    """

    __tablename__ = "books"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    title_norm: Mapped[str] = mapped_column(String(500), index=True)
    subtitle: Mapped[str | None] = mapped_column(String(500))
    original_title: Mapped[str | None] = mapped_column(String(500))
    barcode: Mapped[str | None] = mapped_column(String(40))
    barcode_norm: Mapped[str | None] = mapped_column(String(40), index=True)
    isbn13: Mapped[str | None] = mapped_column(String(13), index=True)
    danacode: Mapped[str | None] = mapped_column(String(40))
    edition: Mapped[str | None] = mapped_column(String(100))
    edition_num: Mapped[int | None] = mapped_column(Integer)
    uniq_key: Mapped[str | None] = mapped_column(String(120), unique=True)
    year: Mapped[int | None] = mapped_column(Integer)
    pages: Mapped[int | None] = mapped_column(Integer)
    actual_pages: Mapped[int | None] = mapped_column(Integer)
    language_code: Mapped[str | None] = mapped_column(ForeignKey("languages.code"))
    original_language_code: Mapped[str | None] = mapped_column(ForeignKey("languages.code"))
    publisher_id: Mapped[int | None] = mapped_column(ForeignKey("publishers.id", ondelete="SET NULL"), index=True)
    publisher_name_id: Mapped[int | None] = mapped_column(ForeignKey("publisher_names.id", ondelete="SET NULL"))
    format: Mapped[str | None] = mapped_column(String(50))
    series: Mapped[str | None] = mapped_column(String(300))
    series_number: Mapped[str | None] = mapped_column(String(20))
    summary: Mapped[str | None] = mapped_column(Text)
    cover_id: Mapped[int | None] = mapped_column(ForeignKey("covers.id", ondelete="SET NULL", use_alter=True))

    copies: Mapped[list["Copy"]] = relationship(back_populates="book", cascade="all, delete-orphan", order_by="Copy.id")


class BookAuthor(Base):
    """קישור ספר↔סופר. name_id = השם ששימש בספר הזה; position = הסדר."""

    __tablename__ = "book_authors"
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    entity_id: Mapped[int] = mapped_column("author_id", ForeignKey("authors.id", ondelete="CASCADE"), primary_key=True, index=True)
    name_id: Mapped[int] = mapped_column("author_name_id", ForeignKey("author_names.id"))
    position: Mapped[int] = mapped_column(Integer, default=0)


class BookTranslator(Base):
    """קישור ספר↔מתרגם, עם השם ששימש בספר והסדר."""

    __tablename__ = "book_translators"
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    entity_id: Mapped[int] = mapped_column("translator_id", ForeignKey("translators.id", ondelete="CASCADE"), primary_key=True, index=True)
    name_id: Mapped[int] = mapped_column("translator_name_id", ForeignKey("translator_names.id"))
    position: Mapped[int] = mapped_column(Integer, default=0)


class BookEditor(Base):
    """קישור ספר↔עורך; role = עורך (ברירת מחדל), עורך ספרותי, עורך תרגום..."""

    __tablename__ = "book_editors"
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    entity_id: Mapped[int] = mapped_column("editor_id", ForeignKey("editors.id", ondelete="CASCADE"), primary_key=True, index=True)
    name_id: Mapped[int] = mapped_column("editor_name_id", ForeignKey("editor_names.id"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    role: Mapped[str] = mapped_column(String(50), default="עורך")


class BookGenre(Base):
    """קישור ספר↔ז'אנר; לכל היותר ז'אנר ראשי אחד לספר (is_primary)."""

    __tablename__ = "book_genres"
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    genre_id: Mapped[int] = mapped_column(ForeignKey("genres.id", ondelete="CASCADE"), primary_key=True, index=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)


class Tag(Base):
    """תגית חופשית ("מתנה מסבתא") – בניגוד לז'אנרים, לא רשימה מסודרת."""

    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)


class BookTag(Base):
    """קישור ספר↔תגית."""

    __tablename__ = "book_tags"
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class Cover(Timestamps, Base):
    """תמונת עטיפה שמורה מקומית.

    Attributes:
        file_path / thumb_path: נתיבים יחסיים בתוך covers/ ו-thumbs/.
        source / source_url: מאיזה ספק הגיעה וכתובת המקור (נשלחת ל-Notion
            בעמודת Cover; עטיפה שצולמה בבית – בלי כתובת, ולא עולה).
        sha256: טביעת אצבע לזיהוי כפילויות.
    """

    __tablename__ = "covers"
    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    file_path: Mapped[str] = mapped_column(String(500))
    thumb_path: Mapped[str | None] = mapped_column(String(500))
    source: Mapped[str | None] = mapped_column(String(50))
    source_url: Mapped[str | None] = mapped_column(String(1000))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)


class Location(Base):
    """מיקום פיזי (חדר ← ארון ← מדף), כעץ דרך parent_id."""

    __tablename__ = "locations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))


class Copy(Timestamps, Base):
    """עותק פיזי של ספר; code = B-000123-1, B-000123-2...

    Attributes:
        printing_number / print_year: מספר ההדפסה ושנת ההדפסה של העותק.
        holding: מי מחזיק בעותק כרגע (נפרד מבעלות).
        purchase_date / purchase_price / currency: פרטי הרכישה; מסתנכרנים
            ל-Notion (Date Bought, Purchase).
        condition: מצב פיזי.
    """

    __tablename__ = "copies"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    printing_number: Mapped[int | None] = mapped_column(Integer)
    print_year: Mapped[int | None] = mapped_column(Integer)
    location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))
    holding: Mapped[str | None] = mapped_column(String(200))
    purchase_date: Mapped[date | None] = mapped_column(Date)
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    condition: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)

    book: Mapped[Book] = relationship(back_populates="copies")


class CopyOwner(Base):
    """בעלות ברמת העותק ("שייך ל"). אין שורות לעותק = משותף לכל הבית."""

    __tablename__ = "copy_owners"
    copy_id: Mapped[int] = mapped_column(ForeignKey("copies.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)


class Loan(Base):
    """השאלה של עותק למישהו מחוץ לבית; returned_at ריק = עדיין מושאל."""

    __tablename__ = "loans"
    id: Mapped[int] = mapped_column(primary_key=True)
    copy_id: Mapped[int] = mapped_column(ForeignKey("copies.id", ondelete="CASCADE"), index=True)
    borrower: Mapped[str] = mapped_column(String(200))
    loaned_at: Mapped[date | None] = mapped_column(Date)
    due_at: Mapped[date | None] = mapped_column(Date)
    returned_at: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- קבלות (4.7)

class Receipt(Timestamps, Base):
    """קבלה – קובץ PDF / HTML / תמונה שמועתק ל-receipts/.

    Attributes:
        kind: pdf, html או image.
        sha256: טביעת אצבע של הקובץ; ייחודית, כדי שאותה קבלה לא תישמר פעמיים.
        total / currency: הסכום הכולל בקבלה.
        added_by: מי העלה; הקבלה גלויה לו ולמנהל.
        shared_with_household: True = גלויה לכל בני הבית.
    """

    __tablename__ = "receipts"
    id: Mapped[int] = mapped_column(primary_key=True)
    file_path: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(10))
    original_name: Mapped[str | None] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    receipt_date: Mapped[date | None] = mapped_column(Date)
    store: Mapped[str | None] = mapped_column(String(200))
    total: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    notes: Mapped[str | None] = mapped_column(Text)
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    shared_with_household: Mapped[bool] = mapped_column(Boolean, default=False)


class CopyReceipt(Base):
    """קישור קבלה↔עותק, עם הסכום ששולם עבור העותק הזה מתוך הקבלה."""

    __tablename__ = "copy_receipts"
    copy_id: Mapped[int] = mapped_column(ForeignKey("copies.id", ondelete="CASCADE"), primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey("receipts.id", ondelete="CASCADE"), primary_key=True)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))


# ---------------------------------------------------------------- נתונים אישיים (4.4, 4.11)

class UserBook(Timestamps, Base):
    """הנתונים האישיים של פרופיל על ספר: סטטוס, דירוג (0–5), הערות, משאלה."""

    __tablename__ = "user_books"
    __table_args__ = (CheckConstraint("rating is null or (rating >= 0 and rating <= 5)", name="ck_user_books_rating"),)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True, index=True)
    status: Mapped[str | None] = mapped_column(String(50))
    rating: Mapped[Decimal | None] = mapped_column(Numeric(2, 1))
    notes: Mapped[str | None] = mapped_column(Text)
    wishlist: Mapped[bool] = mapped_column(Boolean, default=False)


class Reading(Timestamps, Base):
    """קריאה אחת של ספר ע"י פרופיל (אפשר לקרוא ספר יותר מפעם אחת).

    ימי קריאה ומהירות קריאה לא נשמרים – הם מחושבים ב-core.reading.
    אילוץ במסד: תאריך הסיום לא יכול להיות לפני תאריך ההתחלה.
    """

    __tablename__ = "readings"
    __table_args__ = (
        CheckConstraint("finish_date is null or start_date is null or finish_date >= start_date", name="ck_readings_order"),
        Index("ix_readings_user_book", "user_id", "book_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"))
    start_date: Mapped[date | None] = mapped_column(Date)
    finish_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- סנכרון ותורים

class NotionLink(Base):
    """הקישור ספר↔עמוד Notion, ותמונת המצב האחרונה לצורך מיזוג שדה-שדה."""

    __tablename__ = "notion_links"
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    page_id: Mapped[str] = mapped_column(String(64), unique=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_edited_remote: Mapped[str | None] = mapped_column(String(40))
    snapshot: Mapped[dict | None] = mapped_column(JSON)


class SyncOutbox(Base):
    """תור יוצא ל-Notion: ספר שהשתנה ועוד לא נשלח; ממשיך גם אחרי סגירה.

    שורה לכל ספר שמחכה (field="book"). ספר שנמחק באפליקציה נשאר בתור עם
    book_id=None ו-page_id של העמוד שלו (field="trash"), כדי שהעמוד יועבר
    לפח ב-Notion גם אחרי שהספר עצמו כבר לא קיים (מיגרציה 0002).
    """

    __tablename__ = "sync_outbox"
    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int | None] = mapped_column(ForeignKey("books.id", ondelete="SET NULL"), index=True,
                                                nullable=True)
    page_id: Mapped[str | None] = mapped_column(String(64))
    field: Mapped[str] = mapped_column(String(50))
    payload: Mapped[object] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)


class SyncConflict(Base):
    """התנגשות: אותו שדה השתנה גם באפליקציה וגם ב-Notion מאז הסנכרון האחרון."""

    __tablename__ = "sync_conflicts"
    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(50))
    base_value: Mapped[object] = mapped_column(JSON, nullable=True)
    local_value: Mapped[object] = mapped_column(JSON, nullable=True)
    remote_value: Mapped[object] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution: Mapped[str | None] = mapped_column(String(20))


class AiSuggestion(Base):
    """הצעת ערך לשדה מ-AI, עם מקור ורמת ביטחון; ממתינה לאישור שדה-שדה."""

    __tablename__ = "ai_suggestions"
    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int | None] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(50))
    value: Mapped[object] = mapped_column(JSON, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(1000))
    confidence: Mapped[float | None]
    provider: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReviewItem(Base):
    """פריט בתור "לאישור": שם לא מוכר, ז'אנר חדש, טיוטת ספר מייבוא ועוד.

    kind מתאר את סוג הפריט; payload מכיל את כל מה שצריך כדי להחליט.
    """

    __tablename__ = "review_queue"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportJob(Base):
    """ייבוא קובץ ברקודים (שלב 5, סעיף 5.6): עבודה שרצה ברקע וממשיכה אחרי סגירה.

    כל ברקוד בקובץ הופך לטיוטה בתור "לאישור" (review_queue, kind="book_draft")
    עם job_id; ההתקדמות והסיכום מחושבים מהטיוטות.

    Attributes:
        filename: שם הקובץ המקורי.
        status: running / paused / done.
        options: הבחירות מראש – owners, duplicates ("skip" / "copy"),
            free_only, use_ai.
        counts: ספירות מהקריאה של הקובץ (שורות, תקינים, לא תקינים, כפולים...).
    """

    __tablename__ = "import_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="running")
    options: Mapped[dict | None] = mapped_column(JSON)
    counts: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProviderCache(Base):
    """מטמון תשובות של ספקי מידע (Open Library וכו'), כדי לא לשאול פעמיים."""

    __tablename__ = "provider_cache"
    __table_args__ = (UniqueConstraint("provider", "query", name="uq_provider_cache"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(50))
    query: Mapped[str] = mapped_column(String(300))
    payload: Mapped[object] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
