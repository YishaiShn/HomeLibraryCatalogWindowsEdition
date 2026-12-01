"""sync_outbox: תמיכה בספר שנמחק – book_id אופציונלי ו-page_id (שלב 4).

עד עכשיו שורה בתור היוצא נמחקה יחד עם הספר (ON DELETE CASCADE), ולכן
מחיקת ספר באפליקציה לא הייתה מגיעה ל-Notion. עכשיו:
- book_id מאפשר NULL, ומחיקת ספר מאפסת אותו (ON DELETE SET NULL);
- page_id שומר את העמוד ב-Notion שצריך להעביר לפח.

הטבלה עוד לא הייתה בשימוש לפני שלב 4, ולכן היא נבנית מחדש (ב-SQLite אי
אפשר לשנות מפתח זר במקום).

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _create(nullable_book: bool, ondelete: str, with_page: bool) -> None:
    """יוצרת את sync_outbox במבנה המבוקש (משמש גם ל-upgrade וגם ל-downgrade)."""
    cols = [
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("book_id", sa.Integer(), nullable=nullable_book),
    ]
    if with_page:
        cols.append(sa.Column("page_id", sa.String(length=64), nullable=True))
    cols += [
        sa.Column("field", sa.String(length=50), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["book_id"], ["books.id"], ondelete=ondelete),
        sa.PrimaryKeyConstraint("id"),
    ]
    op.create_table("sync_outbox", *cols)
    op.create_index("ix_sync_outbox_book_id", "sync_outbox", ["book_id"], unique=False)


def upgrade() -> None:
    """בונה את sync_outbox מחדש עם book_id אופציונלי (SET NULL) ו-page_id."""
    op.drop_index("ix_sync_outbox_book_id", table_name="sync_outbox")
    op.drop_table("sync_outbox")
    _create(nullable_book=True, ondelete="SET NULL", with_page=True)


def downgrade() -> None:
    """מחזירה את המבנה של 0001 (שורות של ספרים שנמחקו אובדות)."""
    op.drop_index("ix_sync_outbox_book_id", table_name="sync_outbox")
    op.drop_table("sync_outbox")
    _create(nullable_book=False, ondelete="CASCADE", with_page=False)
