"""make_icon.py – יוצר את סמל האפליקציה HomeLibrary.ico (ספר פתוח על ריבוע מעוגל בצבע הממשק).

הקובץ HomeLibrary.ico כבר נמצא בתיקייה; מריצים את הסקריפט רק כדי לשנות את הסמל:
    python packaging/windows/make_icon.py
דורש Pillow (pip install pillow). הסמל מצויר ב-1024 פיקסלים ומוקטן לכל הגדלים
ש-Windows משתמש בהם (16–256), כך שהוא חד גם בשורת המשימות וגם בשולחן העבודה.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ACCENT = (47, 111, 94, 255)      # --accent של הממשק
PAGE = (251, 250, 248, 255)      # --bg
SPINE = (31, 29, 26, 255)
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def draw(size: int = 1024) -> Image.Image:
    """מציירת את הסמל בגודל size×size."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 1024
    d.rounded_rectangle([40 * s, 40 * s, 984 * s, 984 * s], radius=200 * s, fill=ACCENT)
    # ספר פתוח: שני דפים מעוקלים מעט ושדרה באמצע
    left = [(170 * s, 300 * s), (500 * s, 340 * s), (500 * s, 800 * s), (170 * s, 750 * s)]
    right = [(524 * s, 340 * s), (854 * s, 300 * s), (854 * s, 750 * s), (524 * s, 800 * s)]
    d.polygon(left, fill=PAGE)
    d.polygon(right, fill=PAGE)
    d.rectangle([500 * s, 330 * s, 524 * s, 810 * s], fill=SPINE)
    # שורות טקסט על הדפים
    for i in range(5):
        y = 420 * s + i * 70 * s
        d.line([(225 * s, y - 8 * s), (450 * s, y + 18 * s)], fill=(180, 176, 168, 255), width=max(1, int(18 * s)))
        d.line([(574 * s, y + 18 * s), (799 * s, y - 8 * s)], fill=(180, 176, 168, 255), width=max(1, int(18 * s)))
    return img


def main() -> None:
    """שומרת HomeLibrary.ico (כל הגדלים) ו-HomeLibrary.png (256) ליד הסקריפט."""
    big = draw()
    big.save(HERE / "HomeLibrary.ico", sizes=[(n, n) for n in SIZES])
    big.resize((256, 256), Image.LANCZOS).save(HERE / "HomeLibrary.png")
    print(f"נשמר: {HERE / 'HomeLibrary.ico'}")


if __name__ == "__main__":
    main()
