"""מודול core.users – פרופילים, תפקידים, הרשאות וקוד PIN (תוכנית האב, סעיף 4.4).

תפקיד המודול
------------
כל בני הבית עובדים על אותו מק, וכל אחד בוחר את הפרופיל שלו בפתיחת
האפליקציה. המודול:
- יוצר את פרופיל המנהל בהפעלה הראשונה (בשם "מנהל", ניתן לשינוי);
- מגדיר מה מותר לכל תפקיד, ומספק את can() / require() שכל פעולה בקוד
  בודקת לפני ביצוע;
- מגבב ובודק קודי PIN (scrypt, עם מלח אקראי לכל קוד);
- יוצר, משנה שם ומוחק פרופילים.

התפקידים
--------
admin  – מנהל: הכול, כולל הגדרות, פרופילים, מפתחות API, מחיקת ספרים,
         ומיזוג, פיצול ומחיקה של סופרים, מתרגמים, עורכים, הוצאות וז'אנרים.
member – בן בית: הוספה ועריכה של ספרים, עותקים וישויות, שינוי בעלות,
         והנתונים האישיים שלו.
child  – ילד: צפייה והנתונים האישיים שלו בלבד.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from homelib.storage.models import CopyOwner, Reading, User, UserBook

DEFAULT_ADMIN_NAME = "מנהל"
ROLES = ("admin", "member", "child")


class PermissionDenied(Exception):
    """נזרקת כשפרופיל מנסה לבצע פעולה שאינה מותרת לתפקיד שלו."""


_MEMBER_ACTIONS = {
    "book.add", "book.edit", "copy.edit", "owner.change",
    "entity.add", "entity.edit", "genre.add", "receipt.add", "export.self",
    "personal.edit",
}
_CHILD_ACTIONS = {"personal.edit", "export.self"}
_ADMIN_ONLY = {
    "book.delete", "book.merge", "entity.merge", "entity.split", "entity.delete",
    "genre.manage", "language.manage", "profiles.manage", "settings", "sync", "export.all",
}
ALL_ACTIONS = _MEMBER_ACTIONS | _ADMIN_ONLY


def can(user: User, action: str) -> bool:
    """בודקת אם פרופיל רשאי לבצע פעולה.

    Args:
        user: הפרופיל הפעיל.
        action: שם הפעולה, אחד מ-ALL_ACTIONS (למשל "entity.merge").

    Returns:
        bool: True אם מותר. פרופיל מושבת (is_active=False) לא רשאי לדבר.

    Raises:
        ValueError: שם פעולה לא מוכר – כדי שטעות הקלדה לא תאשר או תחסום בשקט.
    """
    if action not in ALL_ACTIONS:
        raise ValueError(f"unknown action: {action}")
    if not user.is_active:
        return False
    if user.role == "admin":
        return True
    if user.role == "member":
        return action in _MEMBER_ACTIONS
    return action in _CHILD_ACTIONS


def require(user: User, action: str) -> None:
    """כמו can(), אבל זורקת PermissionDenied במקום להחזיר False."""
    if not can(user, action):
        raise PermissionDenied(f"{user.name}: {action}")


# ---------------------------------------------------------------- PIN

def hash_pin(pin: str) -> str:
    """מגבבת קוד PIN לשמירה במסד.

    משתמשת ב-scrypt עם מלח אקראי של 16 בתים, כך שגם PIN קצר לא נשמר
    בצורה שאפשר לשחזר ממנה את הקוד בקלות.

    Returns:
        str: "scrypt$<מלח בהקס>$<גיבוב בהקס>".
    """
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_pin(user: User, pin: str | None) -> bool:
    """בודקת קוד PIN שהוקלד מול הגיבוב השמור בפרופיל.

    Args:
        user: הפרופיל שנבחר.
        pin: הקוד שהוקלד, או None אם לא הוקלד.

    Returns:
        bool: True לפרופיל בלי PIN, או כשהקוד נכון. ההשוואה בזמן קבוע
        (hmac.compare_digest).
    """
    if not user.pin_hash:
        return True
    if pin is None:
        return False
    _, salt_hex, digest_hex = user.pin_hash.split("$")
    digest = hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
    return hmac.compare_digest(digest.hex(), digest_hex)


# ---------------------------------------------------------------- פרופילים

def ensure_admin(session: Session) -> User:
    """מחזירה את פרופיל המנהל, ויוצרת אותו אם אין אף מנהל.

    בהפעלה הראשונה נוצר פרופיל בשם "מנהל". אם כבר יש מנהל, מוחזר הוותיק
    ביותר ושום דבר לא משתנה. (העמודה is_notion_linked נשארת במבנה לתאימות
    עם גרסת ה-Mac, ובמהדורת Windows אינה בשימוש.)
    """
    admin = session.execute(select(User).where(User.role == "admin").order_by(User.id)).scalars().first()
    if admin is None:
        admin = User(name=DEFAULT_ADMIN_NAME, role="admin")
        session.add(admin)
        session.flush()
    return admin


def create_user(session: Session, actor: User, name: str, role: str = "member",
                color: str | None = None, pin: str | None = None) -> User:
    """יוצרת פרופיל חדש (מנהל בלבד).

    Args:
        session: ה-Session הפעיל.
        actor: מי שמבצע את הפעולה; חייב הרשאת profiles.manage.
        name: שם הפרופיל (רווחים בקצוות מוסרים; השם ייחודי).
        role: admin / member / child.
        color: צבע לתצוגה (אופציונלי).
        pin: קוד PIN (אופציונלי); נשמר רק כגיבוב.

    Returns:
        User: הפרופיל החדש, עם id.

    Raises:
        PermissionDenied: actor אינו מנהל.
        ValueError: תפקיד לא מוכר.
    """
    require(actor, "profiles.manage")
    if role not in ROLES:
        raise ValueError(role)
    user = User(name=name.strip(), role=role, color=color, pin_hash=hash_pin(pin) if pin else None)
    session.add(user)
    session.flush()
    return user


def rename_user(session: Session, actor: User, user: User, new_name: str) -> None:
    """משנה שם של פרופיל. כל אחד יכול לשנות את שמו; שם של אחר – מנהל בלבד."""
    if actor.id != user.id:
        require(actor, "profiles.manage")
    user.name = new_name.strip()


def delete_user(session: Session, actor: User, user: User, *,
                keep_personal_data: bool = False, transfer_owned_to: User | None = None) -> None:
    """מוחקת פרופיל (מנהל בלבד), לפי התשובות לשתי שאלות שהממשק שואל.

    Args:
        session: ה-Session הפעיל.
        actor: המנהל שמבצע את המחיקה.
        user: הפרופיל למחיקה.
        keep_personal_data: True → הפרופיל רק מושבת, והסטטוסים, הדירוגים
            והקריאות שלו נשמרים; False → הם נמחקים יחד עם הפרופיל.
        transfer_owned_to: לאן להעביר את העותקים ששייכים לו. None → העותקים
            שהוא היה הבעלים היחיד שלהם הופכים ל"משותף לכל הבית"; בעלים
            אחרים של אותם עותקים נשארים כפי שהם.

    Raises:
        PermissionDenied: actor אינו מנהל, או ניסיון למחוק את המנהל הפעיל
            האחרון (בלי מנהל אי אפשר לנהל את האפליקציה).
    """
    require(actor, "profiles.manage")
    if user.role == "admin":
        admins = session.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.is_active))
        if admins <= 1:
            raise PermissionDenied("אי אפשר למחוק את המנהל האחרון")
    if transfer_owned_to is not None:
        owned = session.scalars(select(CopyOwner.copy_id).where(CopyOwner.user_id == user.id)).all()
        for copy_id in owned:
            if not session.get(CopyOwner, (copy_id, transfer_owned_to.id)):
                session.add(CopyOwner(copy_id=copy_id, user_id=transfer_owned_to.id))
    session.execute(delete(CopyOwner).where(CopyOwner.user_id == user.id))
    if keep_personal_data:
        user.is_active = False
        return
    session.execute(delete(UserBook).where(UserBook.user_id == user.id))
    session.execute(delete(Reading).where(Reading.user_id == user.id))
    session.delete(user)
