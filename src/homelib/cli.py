r"""מודול cli – פקודת השורה homelib, לניהול הקטלוג בלי ממשק גרפי (מהדורת Windows).

באפליקציה המותקנת הפקודה היא homelib.exe שבתיקיית ההתקנה
(%LOCALAPPDATA%\Programs\HomeLibrary\homelib.exe); בסביבת פיתוח – homelib.

פקודות
------
homelib init [--seed]                     יצירת הקטלוג (או בדיקה שהוא תקין); --seed טוען את נתוני הבסיס
homelib import-catalog DIR [--replace]    העברת קטלוג קיים (למשל מה-Mac): library.db + עטיפות + קבלות
homelib import-publishers CSV [--icons D] ייבוא קובץ ההוצאות והאייקונים
homelib import-authors CSV                ייבוא authors_master (סופרים + מתרגמים)
homelib import-entities KIND FILE         ייבוא כללי מ-CSV/XLSX/TXT (author/translator/editor/publisher)
homelib review list [--kind K]            הפריטים בתור "לאישור"
homelib review resolve ID --use CODE      קישור לישות קיימת (A-0012)
homelib review resolve ID --new           יצירת ישות חדשה בשם שבפריט
homelib review resolve ID --skip          סגירת הפריט בלי קישור
homelib review create-all [--role R]      ישות חדשה לכל שם שלא נמצא (שמות זהים = ישות אחת)
homelib keys list                         מפתחות ה-API: מוגדר? מאיפה? (בלי הערכים)
homelib keys set NAME                     שמירת מפתח במנהל האישורים של Windows (מבקש להדביק)
homelib keys test NAME                    בדיקת חיבור עם המפתח השמור
homelib keys delete NAME                  מחיקת מפתח ממנהל האישורים
homelib keys import-file [--keep]         העברת המפתחות מ-secrets.env למנהל האישורים (וריקון הקובץ)
homelib lookup ISBN [--ai]                חיפוש ספר בספקים (ו-AI) – לבדיקת המפתחות והחיבור
homelib read-page IMAGE... [--book B-000123] [--apply]
                                          צילום עמוד: קריאת עמוד הקרדיטים עם AI (שנה, מהדורה, הדפסה...);
                                          עם --book – השוואה לספר; עם --apply – שמירת השדות הריקים בלבד
homelib import-barcodes FILE [--free-only] ייבוא קובץ ברקודים (TXT/CSV) כטיוטות; ממשיך ברקע באפליקציה
homelib stats                             ספירת הרשומות בקטלוג
homelib serve [--port N]                  הרצת השרת המקומי (127.0.0.1 בלבד)

לכל הפקודות אפשר להוסיף --data-dir כדי לעבוד על תיקיית נתונים אחרת
(למשל קטלוג ניסיון), במקום ברירת המחדל (%LOCALAPPDATA%\HomeLibrary).

אין במהדורה הזאת שום סנכרון עם Notion.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from homelib.bootstrap import init_catalog
from homelib.core.users import ensure_admin


def _parser() -> argparse.ArgumentParser:
    """בונה את מנתח הארגומנטים עם כל תתי-הפקודות."""
    p = argparse.ArgumentParser(prog="homelib", description="קטלוג ספריה ביתית")
    p.add_argument("--data-dir", help="תיקיית נתונים (ברירת מחדל: %%LOCALAPPDATA%%\\HomeLibrary)")
    sub = p.add_subparsers(dest="cmd", required=True)
    it = sub.add_parser("init", help="יצירת הקטלוג או בדיקה שהוא תקין")
    it.add_argument("--seed", action="store_true", help="טעינת נתוני הבסיס (הוצאות, אייקונים, סופרים) אם עוד לא נטענו")
    ic = sub.add_parser("import-catalog", help="העברת קטלוג קיים (למשל מה-Mac) – כשהאפליקציה סגורה")
    ic.add_argument("source", type=Path, help="התיקייה שבה library.db (או הקובץ עצמו)")
    ic.add_argument("--replace", action="store_true", help="להחליף קטלוג שכבר יש בו ספרים (אחרי גיבוי)")
    ip = sub.add_parser("import-publishers", help="ייבוא קובץ ההוצאות")
    ip.add_argument("csv", type=Path)
    ip.add_argument("--icons", type=Path, help="תיקייה שמכילה את publisher_icons/ (ברירת מחדל: ליד ה-CSV)")
    ia = sub.add_parser("import-authors", help="ייבוא authors_master")
    ia.add_argument("csv", type=Path)
    ie = sub.add_parser("import-entities", help="ייבוא ישויות מקובץ CSV/XLSX/TXT")
    ie.add_argument("kind", choices=["author", "translator", "editor", "publisher"])
    ie.add_argument("file", type=Path)
    rv = sub.add_parser("review", help="התור \"לאישור\"")
    rvs = rv.add_subparsers(dest="review_cmd", required=True)
    rl = rvs.add_parser("list", help="הצגת הפריטים הפתוחים")
    rl.add_argument("--kind", help="person_unknown / person_ambiguous / genre_unknown / notion_duplicate / cover_pending")
    rr = rvs.add_parser("resolve", help="פתרון פריט של אדם (סופר/מתרגם/עורך)")
    rr.add_argument("id", type=int)
    g = rr.add_mutually_exclusive_group(required=True)
    g.add_argument("--use", metavar="CODE", help="מזהה ישות קיימת, למשל A-0012")
    g.add_argument("--new", action="store_true", help="יצירת ישות חדשה")
    g.add_argument("--skip", action="store_true", help="סגירה בלי קישור")
    ca = rvs.add_parser("create-all", help="ישות חדשה לכל שם שלא נמצא")
    ca.add_argument("--role", choices=["author", "translator", "editor"])
    ky = sub.add_parser("keys", help="מפתחות API (נשמרים במנהל האישורים של Windows)")
    kys = ky.add_subparsers(dest="keys_cmd", required=True)
    kys.add_parser("list", help="המפתחות המוכרים ומצבם")
    for cmd, hlp in (("set", "שמירה / החלפה של מפתח"), ("test", "בדיקת חיבור"), ("delete", "מחיקה")):
        kys.add_parser(cmd, help=hlp).add_argument("name", help="שם המפתח, למשל ANTHROPIC_API_KEY")
    ki = kys.add_parser("import-file", help="העברת המפתחות מ-secrets.env למנהל האישורים")
    ki.add_argument("--keep", action="store_true", help="לא לרוקן את הערכים בקובץ")
    lk = sub.add_parser("lookup", help="חיפוש ספר לפי ISBN בספקים (שלב 5)")
    lk.add_argument("isbn")
    lk.add_argument("--ai", action="store_true", help="גם AI אם לא נמצא (עולה כסף)")
    rp = sub.add_parser("read-page", help="קריאת עמוד מהספר (צילום) עם AI")
    rp.add_argument("images", type=Path, nargs="+", help="תמונות של עמוד הקרדיטים / השער (עד 4)")
    rp.add_argument("--book", help="קוד הספר (B-000123) להשוואה")
    rp.add_argument("--apply", action="store_true", help="שמירת השדות שריקים עכשיו בספר / בעותק")
    ib = sub.add_parser("import-barcodes", help="ייבוא קובץ ברקודים כטיוטות")
    ib.add_argument("file", type=Path)
    ib.add_argument("--free-only", action="store_true", help="בלי AI")
    ib.add_argument("--existing", choices=["skip", "copy"], default="skip")
    sub.add_parser("stats", help="ספירת הרשומות")
    sv = sub.add_parser("serve", help="הרצת השרת המקומי")
    sv.add_argument("--port", type=int, default=8765)
    return p


def _review(catalog, args) -> None:
    """מבצעת את תת-הפקודות של review: הצגת התור, או פתרון פריט אחד."""
    from homelib.core import review
    from homelib.storage.models import Book, ReviewItem
    with catalog.sessions() as s:
        if args.review_cmd == "list":
            items = review.pending(s, args.kind)
            for it in items:
                p = it.payload
                book = s.get(Book, p["book_id"]) if "book_id" in p else None
                where = f"{book.code} \"{book.title}\"" if book else p.get("title", "")
                extra = p.get("candidates") or p.get("suggestions") or p.get("url") or p.get("existing_code") or ""
                print(f"{it.id:>4}  {it.kind:<17} {p.get('role', ''):<10} {p.get('name', ''):<25} {where}  {extra}")
            print(f"סה\"כ {len(items)} פריטים פתוחים")
            return
        if args.review_cmd == "create-all":
            n = review.create_all_unknown(s, ensure_admin(s), args.role)
            s.commit()
            print(f"נוצרו {n} פריטים מקושרים; פתוחים עכשיו: {len(review.pending(s))}")
            return
        item = s.get(ReviewItem, args.id)
        if item is None or item.status != "pending":
            raise SystemExit(f"פריט {args.id} לא נמצא או כבר טופל")
        entity = review.resolve_person(s, ensure_admin(s), item, use=args.use, create=args.new, skip=args.skip)
        s.commit()
        print(f"פריט {args.id} טופל" + (f": {entity.code}" if entity else " (דולג)"))


def _keys(args) -> int:
    """תת-הפקודות של keys. אף פקודה לא מדפיסה מפתח – רק ••••abcd."""
    from getpass import getpass

    from homelib.core import secrets
    from homelib.providers.keycheck import check_key

    where_he = {"env": "משתנה סביבה", "keychain": secrets.STORE_LABEL, "memory": "זיכרון", "file": "secrets.env"}
    if args.keys_cmd == "list":
        for n in secrets.KNOWN_KEYS:
            d = secrets.describe(n)
            state = f"{d['hint']}  ({where_he[d['source']]})" if d["configured"] else "—"
            print(f"{n:22} {d['label']:20} {state}")
        return 0
    if args.keys_cmd == "import-file":
        r = secrets.import_file(clear=not args.keep)
        print(f"הועברו ל-{r['saved_in']}: {', '.join(r['imported']) or 'אין'}"
              + (" · הערכים בקובץ רוקנו" if r["cleared"] else ""))
        return 0
    try:
        name = secrets.canonical(args.name)
    except KeyError:
        print(f"מפתח לא מוכר: {args.name}. המוכרים: {', '.join(secrets.KNOWN_KEYS)}")
        return 1
    if args.keys_cmd == "set":
        value = getpass(f"הדביקו את המפתח של {secrets.KEYS[name].label} (לא יוצג): ")
        try:
            print(f"המפתח נשמר ({secrets.set_secret(name, value)})")
        except (ValueError, secrets.SecretStoreError) as e:
            print(e)
            return 1
    elif args.keys_cmd == "delete":
        secrets.delete_secret(name)
        print(f"המפתח נמחק מ{secrets.STORE_LABEL}")
    elif args.keys_cmd == "test":
        value = secrets.get_secret(name)
        if not value:
            print("לא הוגדר מפתח")
            return 1
        r = check_key(name, value)
        print(r["message"])
        return 0 if r["ok"] else 1
    return 0


def _utf8_console() -> None:
    """ב-Windows: פלט בעברית תקין גם כשהפלט מנותב לקובץ או לצינור.

    במסוף עצמו Python כותב Unicode ישירות; אבל בניתוב (homelib review list > a.txt)
    ברירת המחדל היא קידוד ה-ANSI (cp1255/cp1252), שבו חלק מהתווים (ניקוד, ★, ••••)
    לא קיימים. מעבירים את stdout/stderr ל-UTF-8 בלי להפיל את התוכנית על תו חסר.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def _lookup(catalog, args) -> int:
    """homelib lookup: מדפיסה מה כל ספק מצא, ומה השגיאות (למשל מפתח שנדחה)."""
    from homelib.core.normalize import normalize_isbn
    from homelib.providers import ai as ai_mod
    from homelib.providers.registry import free_providers, lookup_free

    isbn = normalize_isbn(args.isbn)
    if not isbn:
        print("ISBN לא תקין")
        return 1
    with catalog.sessions() as s:
        provs = free_providers()
        print("ספקים פעילים:", ", ".join(p.label for p in provs))
        infos, errors, _off = lookup_free(s, isbn, provs, use_cache=False)
        for info in infos:
            print(f"\n[{info.source}] {info.title} / {', '.join(info.authors)} · {info.publisher or ''} {info.year or ''}"
                  f" · {info.pages or '?'} עמ' · {info.language or ''}\n  {info.url or ''}")
        for e in errors:
            print("שגיאה:", e)
        if args.ai and not infos:
            from homelib.core.secrets import get_secret
            st = ai_mod.ai_settings(s)
            if not st["enabled"]:
                print("AI לא מופעל / אין מפתח")
            else:
                ai_mod.check_budget(s)
                info = ai_mod.ClaudeProvider(get_secret("ANTHROPIC_API_KEY"), st["model"], st["max_searches"]).lookup(
                    isbn, "isbn", {}, [])
                ai_mod.record_cost(s, info.cost_usd)
                print(f"\n[AI] {info.title or 'לא נמצא'} / {', '.join(info.authors)} · עלות {info.cost_usd:.3f}$")
                for k, v in info.sources.items():
                    print(f"  {k}: {v}")
        s.commit()
        if not infos:
            print("לא נמצא בספקים החינמיים")
    return 0


def _read_page(catalog, args) -> int:
    """homelib read-page: קוראת עמוד עם AI ומדפיסה כל שדה עם הטקסט המודפס.

    עם --book: לכל שדה גם הערך עכשיו בספר, ו-[=] כשהם זהים. עם --apply:
    נשמרים רק השדות שריקים עכשיו (כמו ברירת המחדל בממשק) – שדה עם ערך אחר
    לא נדרס; לשינוי כזה משתמשים בממשק.
    """
    from sqlalchemy import select

    from homelib.core import page_scan as ps
    from homelib.storage.models import Book

    with catalog.sessions() as s:
        book = None
        if args.book:
            book = s.scalars(select(Book).where(Book.code == args.book.strip().upper())).first()
            if book is None:
                print(f"הספר {args.book} לא נמצא")
                return 1
        try:
            result = ps.read_pages(s, [p.read_bytes() for p in args.images], ps.known_of(book))
        except Exception as e:  # noqa: BLE001 - הודעה למשתמש במקום traceback
            print(f"הקריאה נכשלה: {e}")
            return 1
        s.commit()
        print(f"סוג העמוד: {result.page_kind or '?'} · ביטחון {result.confidence:.2f} · עלות {result.cost_usd:.4f}$")
        if result.notes:
            print("הערה:", result.notes)
        if book is None:
            for f, label in ps.LABELS.items():
                if f in result.fields:
                    v = result.fields[f]
                    print(f"{label}: {v['value']}  ←  {v.get('evidence') or ''}")
            return 0
        cmp = ps.compare(s, book, result)
        for r in cmp["rows"]:
            mark = "=" if r["same"] else ("+" if r["checked"] else "≠")
            print(f"[{mark}] {r['label']} ({'עותק' if r['target'] == 'copy' else 'ספר'}): "
                  f"{r['found']}  (עכשיו: {r['current'] or '—'})  ←  {r['evidence'] or ''}")
        if args.apply:
            values = {r["field"]: r["found"] for r in cmp["rows"] if r["checked"]}
            if values:
                out = ps.apply(s, ensure_admin(s), book, values, cmp["copy_id"],
                               {r["field"]: r["evidence"] for r in cmp["rows"] if r["evidence"]})
                s.commit()
                print("נשמרו:", ", ".join(ps.LABELS[f] for f in out["applied"]))
            else:
                print("אין שדות ריקים לשמירה")
    return 0


def main(argv: list[str] | None = None) -> int:
    """נקודת הכניסה של הפקודה homelib.

    כל פקודת ייבוא רצה בטרנזקציה אחת: אם משהו נכשל באמצע, שום דבר לא נשמר.

    Returns:
        int: קוד יציאה (0 = הצלחה).
    """
    _utf8_console()
    args = _parser().parse_args(argv)
    if args.cmd == "keys":
        return _keys(args)
    if args.cmd == "import-catalog":
        from homelib.importers.catalog_move import CatalogMoveError, import_catalog
        try:
            report = import_catalog(args.source, args.data_dir, replace=args.replace)
        except CatalogMoveError as e:
            print(e)
            return 1
        catalog = init_catalog(args.data_dir)  # מיגרציות + ניתוק שאריות Notion
        print(report.summary())
        print(f"הקטלוג מוכן: {catalog.paths.root}")
        return 0
    catalog = init_catalog(args.data_dir)
    if args.cmd == "init":
        if args.seed:
            from homelib.importers.seed import seed_catalog
            print(seed_catalog(catalog)["summary"])
        print(f"הקטלוג מוכן: {catalog.paths.root}")
    elif args.cmd in ("import-publishers", "import-authors", "import-entities"):
        with catalog.sessions() as s:
            if args.cmd == "import-publishers":
                from homelib.importers.publishers import import_publishers
                report = import_publishers(s, args.csv, catalog.paths, args.icons)
            elif args.cmd == "import-authors":
                from homelib.importers.authors import import_authors_master
                report = import_authors_master(s, args.csv)
            else:
                from homelib.importers.entities_file import import_entities_file
                report = import_entities_file(s, ensure_admin(s), args.kind, args.file)
            s.commit()
        print(report.summary())
    elif args.cmd == "review":
        _review(catalog, args)
    elif args.cmd == "lookup":
        return _lookup(catalog, args)
    elif args.cmd == "read-page":
        return _read_page(catalog, args)
    elif args.cmd == "import-barcodes":
        from homelib.core.barcode_import import job_summary, start_job
        with catalog.sessions() as s:
            job = start_job(s, ensure_admin(s), args.file.name, args.file.read_bytes(), free_only=args.free_only,
                            use_ai=not args.free_only, existing=args.existing)
            s.commit()
            print(json.dumps(job_summary(s, job), ensure_ascii=False, indent=2))
        print("הטיוטות יתמלאו ברקע כשהאפליקציה (ספריה ביתית) פתוחה, ויופיעו במסך \"סריקה\".")
    elif args.cmd == "stats":
        from homelib.api.app import catalog_stats
        print(json.dumps(catalog_stats(catalog), ensure_ascii=False, indent=2))
    elif args.cmd == "serve":
        from homelib.api.app import run
        run(catalog, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
