"""מודול api.app – יצירת אפליקציית FastAPI, הגשת הממשק והרצת השרת המקומי.

מה האפליקציה מגישה
------------------
- /api/...   – נקודות הקצה (meta, books, entities, receipts, export, stats, keys, drafts, pages), ועוד:
    GET /api/health  – האם השרת והמסד פועלים, וגרסת האפליקציה.
    GET /api/stats   – ספירת הרשומות העיקריות בקטלוג.
- /          – הממשק (Svelte) מתוך התיקייה homelib/ui_dist, שנבנית מ-ui/
  בפקודה npm run build. אם הממשק עוד לא נבנה, / מחזיר הודעה קצרה.

מהדורת Windows: אין סנכרון עם Notion. חוט רקע אחד – providers.worker.LookupWorker –
ממלא טיוטות מהספקים ומוריד עטיפות שממתינות (app.state.lookup); הוא מופעל כשהשרת
עולה (lifespan) ונעצר כשהוא נסגר.

אבטחה: run() מסרבת להאזין לכתובת שאינה loopback (127.0.0.1 / ::1 /
localhost), כדי שהקטלוג לא ייחשף לרשת הביתית בטעות (תוכנית האב, 8.4).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from homelib import __version__
from homelib.bootstrap import Catalog
from homelib.config import DEFAULT_HOST, DEFAULT_PORT
from homelib.storage.models import (Author, Book, Copy, Editor, Genre, Language, Publisher, Translator,
                                    User)

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
UI_DIST = Path(__file__).resolve().parent.parent / "ui_dist"


def catalog_stats(catalog: Catalog) -> dict[str, int]:
    """סופרת את הרשומות העיקריות בקטלוג.

    Returns:
        dict: books, copies, authors, translators, editors, publishers,
        genres, languages, users.
    """
    models = {"books": Book, "copies": Copy, "authors": Author, "translators": Translator,
              "editors": Editor, "publishers": Publisher, "genres": Genre, "languages": Language,
              "users": User}
    with catalog.sessions() as s:
        return {k: s.scalar(select(func.count()).select_from(m)) for k, m in models.items()}


def create_app(catalog: Catalog, ui_dir: Path | None = None, lookup_worker=None, page_reader=None) -> FastAPI:
    """בונה את אפליקציית ה-API והממשק מעל קטלוג פתוח.

    Args:
        catalog: הקטלוג שהחזירה bootstrap.init_catalog(); נשמר ב-app.state
            כדי שכל נקודת קצה תגיע אליו.
        ui_dir: תיקיית הממשק הבנוי; ברירת מחדל homelib/ui_dist.
        lookup_worker: העובד שממלא טיוטות ועטיפות (בבדיקות – עם ספקים מדומים).
        page_reader: (key, model) → קורא עמודים ל"צילום עמוד" (בבדיקות – מדומה;
            None = providers.vision.PageReader).

    Returns:
        FastAPI: אפליקציה מוכנה להרצה.
    """
    from contextlib import asynccontextmanager

    from homelib.api import books, drafts, entities, export, keys, meta, pages, receipts, stats
    from homelib.providers.worker import LookupWorker

    worker = lookup_worker or LookupWorker(catalog)

    @asynccontextmanager
    async def lifespan(_app):
        """הפעלת העובד ברקע (מילוי טיוטות ועטיפות) כשהשרת עולה, ועצירתו בסגירה."""
        worker.start()
        yield
        worker.stop()

    app = FastAPI(title="HomeLibrary", version=__version__, lifespan=lifespan)
    app.state.catalog = catalog
    app.state.lookup = worker
    app.state.page_reader = page_reader
    app.include_router(meta.router)
    app.include_router(books.router)
    app.include_router(entities.router)
    app.include_router(receipts.router)
    app.include_router(export.router)
    app.include_router(stats.router)
    app.include_router(keys.router)
    app.include_router(drafts.router)
    app.include_router(pages.router)

    @app.get("/api/health")
    def health() -> dict:
        """בדיקת תקינות: השרת עונה והמסד נגיש."""
        with catalog.sessions() as s:
            s.execute(select(1))
        return {"ok": True, "version": __version__, "edition": "windows", "data_dir": str(catalog.paths.root)}

    @app.get("/api/stats")
    def stats() -> dict:
        """ספירת הרשומות העיקריות בקטלוג."""
        return catalog_stats(catalog)

    ui = ui_dir or UI_DIST
    if (ui / "index.html").exists():
        if (ui / "assets").exists():
            app.mount("/assets", StaticFiles(directory=ui / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            """דף הממשק (אפליקציית עמוד יחיד)."""
            return FileResponse(ui / "index.html")

        @app.get("/favicon.png", include_in_schema=False)
        @app.get("/favicon.ico", include_in_schema=False)
        def favicon() -> FileResponse:
            """סמל האפליקציה (לכרטיסייה בדפדפן; בחלון האפליקציה – הסמל של HomeLibrary.exe)."""
            return FileResponse(ui / "favicon.png", media_type="image/png")
    else:
        @app.get("/", include_in_schema=False)
        def no_ui() -> HTMLResponse:
            """הודעה כשהממשק עוד לא נבנה (npm run build בתיקייה ui/)."""
            return HTMLResponse("<p dir='rtl'>הממשק עוד לא נבנה. הריצו npm run build בתיקייה ui/.</p>")

    return app


def run(catalog: Catalog, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """מריצה את השרת המקומי עם uvicorn (בלי חלון – לפיתוח ולבדיקה בדפדפן).

    Raises:
        ValueError: host אינו כתובת loopback.
    """
    if host not in LOOPBACK:
        raise ValueError(f"השרת מאזין רק למחשב עצמו (127.0.0.1), לא ל-{host}")
    import uvicorn
    uvicorn.run(create_app(catalog), host=host, port=port, log_level="info")
