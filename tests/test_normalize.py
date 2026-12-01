"""בדיקות לכללי הנרמול (core.normalize): ISBN, ברקוד, מהדורה ושמות."""

from homelib.core.normalize import (classify_scan, guess_language, normalize_edition, normalize_isbn,
                                    normalize_name)


def test_isbn10_converted_to_13():
    """ISBN-10 תקין (עם מקפים) מומר ל-ISBN-13 עם ספרת ביקורת חדשה."""
    assert normalize_isbn("0-306-40615-2") == "9780306406157"


def test_isbn10_with_x():
    """ISBN-10 שספרת הביקורת שלו X."""
    assert normalize_isbn("080442957X") == "9780804429573"


def test_isbn13_kept_and_bad_checksum_rejected():
    """ISBN-13 תקין נשמר; ספרת ביקורת שגויה → לא ISBN."""
    assert normalize_isbn("978-0-306-40615-7") == "9780306406157"
    assert normalize_isbn("9780306406158") is None


def test_classify_scan():
    """978/979 תקין = ISBN (וגם ברקוד); כל ערך אחר = ברקוד בלבד."""
    assert classify_scan("9780306406157") == ("9780306406157", "9780306406157")
    assert classify_scan("7290001234567") == (None, "7290001234567")
    assert classify_scan("") == (None, None)


def test_edition_variants_equal():
    """כל הצורות של "מהדורה ראשונה" מנורמלות ל-1 (כנדרש בסעיף 4.8)."""
    for raw in ("מהדורה ראשונה", "מהד' 1", "1st ed.", "First edition", "מהדורה א'"):
        assert normalize_edition(raw) == 1, raw


def test_edition_other_forms():
    """מהדורה שנייה בשני כתיבים, אותיות עם גרשיים, ומהדורה בלי מספר."""
    assert normalize_edition("מהדורה שנייה") == 2
    assert normalize_edition("מהדורה שניה") == 2
    assert normalize_edition("מהד' י\"א") == 11
    assert normalize_edition("מהדורה מתוקנת") is None
    assert normalize_edition(None) is None


def test_name_normalization_ignores_niqqud_geresh_and_finals():
    """ניקוד, גרש עברי מול גרש רגיל ואותיות סופיות לא משנים את הצורה המנורמלת."""
    a = normalize_name("ג׳וֹן גְּרִישַׁם")
    b = normalize_name("ג'ון גרישם")
    assert a == b == "ג ונ גרישמ"
    assert normalize_name("  John   GRISHAM ") == "john grisham"
    assert normalize_name("Émile Zola") == "emile zola"


def test_guess_language():
    """ניחוש שפה לפי הכתב."""
    assert guess_language("עמוס עוז") == "he"
    assert guess_language("John Grisham") == "en"
    assert guess_language("Лев Толстой") == "ru"
    assert guess_language("نجيب محفوظ") == "ar"
    assert guess_language("123") is None
