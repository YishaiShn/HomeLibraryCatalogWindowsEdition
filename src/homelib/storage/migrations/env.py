"""סביבת ההרצה של Alembic – נטענת אוטומטית בכל הרצת מיגרציה.

הקובץ מחבר את Alembic למודל הנתונים (Base.metadata), כדי שיצירה אוטומטית
של מיגרציה (autogenerate) תשווה בין המחלקות ב-models.py לבין המסד.
render_as_batch=True נדרש ב-SQLite: SQLite לא תומך ברוב פקודות ALTER TABLE,
ו-Alembic מבצע במקומן "העתקה לטבלה חדשה" (batch mode).
"""

from alembic import context
from sqlalchemy import engine_from_config, pool

from homelib.storage.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """מפיקה את פקודות ה-SQL כטקסט בלי להתחבר למסד (מצב offline)."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """מתחברת למסד ומריצה עליו את המיגרציות בתוך טרנזקציה."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
