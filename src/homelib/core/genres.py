"""מודול core.genres – ז'אנרים: רשימת הבסיס, עץ, חיפוש והתאמת קטגוריות (סעיף 4.9).

תפקיד המודול
------------
- SEED_TREE היא רשימת הבסיס שאושרה ב-01/12/2026: 6 ז'אנרים עליונים ו-38
  ז'אנרים מתחתם (44 בסך הכול; "עיון במדעי הרוח", "מדע" ו"חברה" הם גם
  ז'אנרי אב לרמה השלישית), כולל 5 הז'אנרים שקיימים היום ב-Notion. לכל ז'אנר
  שם עברי ראשי ושם אנגלי – השם האנגלי עוזר להתאים קטגוריות מספקים כמו
  Google Books.
- seed_genres() טוענת את העץ, בלי לשכפל ז'אנר שכבר קיים.
- resolve_genre() מוצאת ז'אנר לפי שם (בכל השמות, כולל חלופיים), או יוצרת
  ז'אנר חדש בשמירת ספר – כמו שהוחלט ("ז'אנר חדש נוסף בשמירה").
- descendants() מחזירה ז'אנר ואת כל צאצאיו – סינון לפי "סיפורת" כולל גם
  פנטזיה ומדע בדיוני.
- map_external_category() זוכרת שקטגוריה חיצונית ("Fiction / Thrillers")
  שייכת לז'אנר מסוים, כדי שבפעם הבאה ההתאמה תהיה אוטומטית.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from homelib.core.ids import next_code
from homelib.core.normalize import guess_language, normalize_name
from homelib.core.users import require
from homelib.storage.models import Genre, GenreName, User


@dataclass
class GenreSeed:
    """ז'אנר ברשימת הבסיס: שם עברי, שם אנגלי, האם קיים ב-Notion, וילדים."""

    he: str
    en: str
    notion: bool = False
    children: list["GenreSeed"] = field(default_factory=list)


def _g(he: str, en: str, *children: GenreSeed, notion: bool = False) -> GenreSeed:
    """קיצור לבניית SEED_TREE בצורה קריאה."""
    return GenreSeed(he, en, notion, list(children))


SEED_TREE: list[GenreSeed] = [
    _g("סיפורת", "Fiction",
       _g("ספרות יפה", "Literary Fiction"), _g("מתח ובלש", "Thrillers & Mystery"),
       _g("רומן היסטורי", "Historical Fiction"), _g("פנטזיה", "Fantasy", notion=True),
       _g("מדע בדיוני", "Science Fiction", notion=True), _g("אימה", "Horror"),
       _g("רומנטיקה", "Romance"), _g("סיפורים קצרים", "Short Stories"),
       _g("הומור וסאטירה", "Humor & Satire"), notion=True),
    _g("שירה ודרמה", "Poetry & Drama", _g("שירה", "Poetry"), _g("מחזות", "Drama")),
    _g("עיון", "Nonfiction",
       _g("עיון במדעי הרוח", "Humanities",
          _g("היסטוריה", "History"), _g("פילוסופיה", "Philosophy"),
          _g("ספרות וביקורת", "Literary Criticism"), _g("אמנות ומוזיקה", "Art & Music"),
          _g("בלשנות ושפות", "Linguistics & Languages"), notion=True),
       _g("מדע", "Science",
          _g("מדעי הטבע", "Natural Sciences"), _g("טכנולוגיה", "Technology"),
          _g("רפואה ובריאות", "Medicine & Health"), notion=True),
       _g("חברה", "Society",
          _g("פוליטיקה ואקטואליה", "Politics & Current Affairs"), _g("פסיכולוגיה", "Psychology"),
          _g("כלכלה ועסקים", "Economics & Business"), _g("משפט", "Law")),
       _g("ביוגרפיה וזיכרונות", "Biography & Memoir"), _g("מסעות", "Travel")),
    _g("יהדות", "Judaism",
       _g("ספרי קודש", "Sacred Texts"), _g("תנ\"ך ופרשנות", "Bible & Commentary"),
       _g("הגות יהודית", "Jewish Thought"), _g("הלכה ומנהג", "Halakha & Custom")),
    _g("ילדים ונוער", "Children & Young Adult",
       _g("ספרי ילדים", "Children's Books"), _g("ספרי נוער", "Young Adult"), _g("קומיקס", "Comics")),
    _g("מדריכים ושימושי", "Guides & Practical",
       _g("בישול", "Cooking"), _g("תחביבים ועשה זאת בעצמך", "Hobbies & DIY"), _g("מילונים", "Dictionaries")),
]


def count_seed(tree: list[GenreSeed] = SEED_TREE) -> int:
    """סופרת כמה ז'אנרים יש בעץ (כולל ז'אנרי האב). לרשימת הבסיס: 44."""
    return sum(1 + count_seed(g.children) for g in tree)


def find_genre(session: Session, name: str) -> Genre | None:
    """מוצאת ז'אנר לפי שם, בכל סוגי השמות (ראשי, חלופי, קטגוריה חיצונית).

    Returns:
        Genre | None: הז'אנר הראשון שאחד משמותיו זהה לשם אחרי נרמול.
    """
    norm = normalize_name(name)
    gn = session.scalars(select(GenreName).where(GenreName.name_norm == norm).order_by(GenreName.id)).first()
    return session.get(Genre, gn.genre_id) if gn else None


def _add_name(session: Session, genre: Genre, name: str, language: str | None,
              primary: bool, kind: str = "name") -> GenreName:
    """מוסיפה שם לז'אנר אם אותו שם (מנורמל) עוד לא קיים אצלו."""
    norm = normalize_name(name)
    for existing in genre.names:
        if existing.name_norm == norm and existing.kind == kind:
            return existing
    gn = GenreName(name=name.strip(), name_norm=norm, language_code=language, is_primary=primary, kind=kind)
    genre.names.append(gn)
    return gn


def create_genre(session: Session, name_he: str, name_en: str | None = None, parent: Genre | None = None,
                 from_notion: bool = False, sort_order: int = 100) -> Genre:
    """יוצרת ז'אנר חדש עם מזהה G-xxx ושמות ראשיים בעברית (ובאנגלית אם ניתן).

    זו פונקציה פנימית בלי בדיקת הרשאה; resolve_genre ו-seed_genres קוראות לה.
    """
    genre = Genre(code=next_code(session, "G"), parent_id=parent.id if parent else None,
                  from_notion=from_notion, sort_order=sort_order)
    session.add(genre)
    lang = guess_language(name_he) or "he"
    _add_name(session, genre, name_he, lang, True)
    if name_en:
        _add_name(session, genre, name_en, "en", True)
    session.flush()
    return genre


def seed_genres(session: Session, tree: list[GenreSeed] = SEED_TREE) -> int:
    """טוענת את עץ הז'אנרים של רשימת הבסיס.

    ז'אנר שהשם העברי שלו כבר קיים לא נוצר שוב (גם אם המשתמש העביר אותו
    לאב אחר), כך שהרצה חוזרת לא משכפלת ולא דורסת שינויים.

    Returns:
        int: כמה ז'אנרים נוצרו.
    """
    created = 0

    def walk(nodes: list[GenreSeed], parent: Genre | None) -> None:
        """עוברת על העץ לעומק: יוצרת כל ז'אנר חסר מתחת לאב שלו."""
        nonlocal created
        for order, node in enumerate(nodes, start=1):
            genre = find_genre(session, node.he)
            if genre is None:
                genre = create_genre(session, node.he, node.en, parent, node.notion, order * 10)
                created += 1
            walk(node.children, genre)

    walk(tree, None)
    return created


def resolve_genre(session: Session, actor: User, name: str) -> tuple[Genre, bool]:
    """מחזירה ז'אנר לפי שם, ויוצרת ז'אנר עליון חדש אם אין כזה.

    Args:
        actor: מי ששומר את הספר; יצירת ז'אנר חדש דורשת הרשאת genre.add.
        name: שם הז'אנר כפי שהוקלד.

    Returns:
        (genre, created): created=True אם נוצר ז'אנר חדש.
    """
    genre = find_genre(session, name)
    if genre is not None:
        return genre, False
    require(actor, "genre.add")
    return create_genre(session, name.strip()), True


def descendants(session: Session, genre: Genre) -> list[Genre]:
    """מחזירה את הז'אנר ואת כל הז'אנרים שמתחתיו, לכל עומק (לסינון לפי אב)."""
    result, frontier = [genre], [genre.id]
    while frontier:
        children = list(session.scalars(select(Genre).where(Genre.parent_id.in_(frontier))))
        result.extend(children)
        frontier = [c.id for c in children]
    return result


def display_name(genre: Genre, language: str = "he") -> str:
    """השם הראשי של הז'אנר בשפה המבוקשת; אם אין – השם הראשי הראשון שקיים."""
    primaries = [n for n in genre.names if n.is_primary and n.kind == "name"]
    for n in primaries:
        if n.language_code == language:
            return n.name
    return primaries[0].name if primaries else genre.code


def map_external_category(session: Session, actor: User, genre: Genre, category: str) -> GenreName:
    """זוכרת שקטגוריה ממקור חיצוני שייכת לז'אנר (kind="external").

    בפעם הבאה ש-find_genre תקבל את אותה קטגוריה, היא תחזיר את הז'אנר הזה
    בלי לשאול שוב.
    """
    require(actor, "genre.add")
    name = _add_name(session, genre, category, guess_language(category), False, kind="external")
    session.flush()
    return name


# ---------------------------------------------------------------- מסך ניהול (מנהל)

def rename_genre(session: Session, actor: User, genre: Genre, name: str, language: str = "he") -> None:
    """משנה את השם הראשי של ז'אנר בשפה (ברירת מחדל עברית); השם הישן נשמר כשם חלופי,
    כדי שקטגוריות חיצוניות שמופו אליו עדיין ימצאו אותו."""
    require(actor, "genre.manage")
    for n in genre.names:
        if n.is_primary and n.kind == "name" and n.language_code == language:
            n.is_primary, n.kind = False, "alias"
    _add_name(session, genre, name, language, True)
    session.flush()


def set_color(session: Session, actor: User, genre: Genre, color: str | None) -> None:
    """קובעת צבע לז'אנר (למשל "#2f6f5e"); None = בלי צבע."""
    require(actor, "genre.manage")
    genre.color = color
    session.flush()


def move_genre(session: Session, actor: User, genre: Genre, parent: Genre | None) -> None:
    """מעבירה ז'אנר מתחת לאב אחר (None = ז'אנר עליון).

    Raises:
        ValueError: האב החדש הוא הז'אנר עצמו או אחד מצאצאיו (היה נוצר מעגל).
    """
    require(actor, "genre.manage")
    if parent is not None and parent.id in {g.id for g in descendants(session, genre)}:
        raise ValueError("אי אפשר להעביר ז'אנר אל מתחת לעצמו")
    genre.parent_id = parent.id if parent else None
    session.flush()


def merge_genres(session: Session, actor: User, source: Genre, target: Genre) -> None:
    """ממזגת ז'אנר לתוך אחר: הספרים, השמות (כשמות חלופיים) והילדים עוברים; המקור נמחק."""
    from homelib.storage.models import BookGenre
    require(actor, "genre.manage")
    if source.id == target.id:
        raise ValueError("אי אפשר למזג ז'אנר לעצמו")
    for bg in list(session.scalars(select(BookGenre).where(BookGenre.genre_id == source.id))):
        existing = session.get(BookGenre, (bg.book_id, target.id))
        if existing is None:
            session.add(BookGenre(book_id=bg.book_id, genre_id=target.id, is_primary=bg.is_primary))
        elif bg.is_primary:
            existing.is_primary = True
        session.delete(bg)
    for n in list(source.names):
        _add_name(session, target, n.name, n.language_code, False, kind="alias" if n.kind == "name" else n.kind)
    for child in session.scalars(select(Genre).where(Genre.parent_id == source.id)):
        child.parent_id = target.id
    session.flush()
    session.delete(source)
    session.flush()


def delete_genre(session: Session, actor: User, genre: Genre) -> None:
    """מוחקת ז'אנר בלי ספרים. ילדיו עוברים לאב שלו.

    Raises:
        ValueError: לז'אנר יש ספרים – צריך למזג אותו.
    """
    from homelib.storage.models import BookGenre
    require(actor, "genre.manage")
    if session.scalar(select(BookGenre.book_id).where(BookGenre.genre_id == genre.id).limit(1)):
        raise ValueError("לז'אנר יש ספרים – אפשר למזג אותו לז'אנר אחר")
    for child in session.scalars(select(Genre).where(Genre.parent_id == genre.id)):
        child.parent_id = genre.parent_id
    session.flush()
    session.delete(genre)
    session.flush()
