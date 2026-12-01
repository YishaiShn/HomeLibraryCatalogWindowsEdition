r"""מודול shell.app – חלון האפליקציה ב-Windows (pywebview + Microsoft Edge WebView2), עם השרת המקומי בפנים.

איך זה עובד
-----------
1. בדיקות לפני פתיחה (Windows):
   - מופע יחיד: אם האפליקציה כבר פתוחה – הודעה, ויציאה (שני חלונות על אותו
     קטלוג רק מבלבלים);
   - WebView2: רכיב התצוגה של Microsoft Edge. מותקן מראש ב-Windows 11 ובכל
     Windows 10 מעודכן, ומתקין האפליקציה מתקין אותו אם חסר. אם בכל זאת
     הוא חסר – הודעה עם קישור להורדה, ויציאה.
2. נפתח חלון עם מסך "טוען…", ובינתיים ברקע:
   - פותחים את הקטלוג (bootstrap.init_catalog – מיגרציות, שפות, ז'אנרים, מנהל);
   - בהפעלה הראשונה טוענים את נתוני הבסיס הארוזים (importers.seed) –
     הוצאות, אייקונים וכ-8,300 סופרים (עשרות שניות לכל היותר, פעם אחת);
   - מוצאים פורט פנוי ב-127.0.0.1 ומריצים עליו את השרת (uvicorn) בתהליכון רקע.
3. החלון עובר לממשק שמוגש מהשרת. כל עוד הוא פתוח, עובד ברקע (providers.worker)
   ממלא טיוטות של סריקה / ייבוא ברקודים ומוריד עטיפות. סגירת החלון עוצרת את
   השרת ואת העובד ומסיימת את התהליך.

יומן: באפליקציה הארוזה אין חלון שורת פקודה, ולכן הפלט והשגיאות נכתבים
לקובץ logs\app.log בתיקיית הנתונים (%LOCALAPPDATA%\HomeLibrary\logs).

הפעלה: HomeLibrary.exe (באפליקציה המותקנת), או homelib-app / python -m homelib.shell.app
בסביבת פיתוח (דורש את התוספת app: pip install -e ".[app]").

אין במהדורה הזאת שום סנכרון עם Notion.
"""

from __future__ import annotations

import html
import logging
import socket
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

from homelib.config import DEFAULT_HOST, get_paths

WINDOW_TITLE = "ספריה ביתית"
MUTEX_NAME = "Local\\HomeLibraryCatalog.SingleInstance"
WEBVIEW2_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
#: מזהה המוצר של WebView2 Runtime ב-EdgeUpdate (זהה בכל המחשבים).
WEBVIEW2_GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

log = logging.getLogger("homelib.shell")

LOADING_HTML = """<!doctype html><html dir="rtl" lang="he"><head><meta charset="utf-8">
<style>body{font-family:"Segoe UI",Arial,sans-serif;display:flex;align-items:center;justify-content:center;
height:100vh;margin:0;background:#faf8f5;color:#333}div{text-align:center}h1{font-weight:600;font-size:22px}
p{color:#777}</style></head><body><div><h1>ספריה ביתית</h1><p>%s</p></div></body></html>"""

ERROR_HTML = """<!doctype html><html dir="rtl" lang="he"><head><meta charset="utf-8">
<style>body{font-family:"Segoe UI",Arial,sans-serif;margin:40px;color:#333}pre{background:#f4f4f4;padding:12px;
direction:ltr;text-align:left;white-space:pre-wrap;font-size:12px}</style></head><body>
<h1>האפליקציה לא הצליחה להיפתח</h1><p>%s</p><p>פרטים נשמרו ביומן: %s</p><pre>%s</pre></body></html>"""


# ---------------------------------------------------------------- יומן

def setup_logging(log_dir: Path) -> Path:
    """מפנה את הפלט והשגיאות לקובץ logs/app.log (כשאין מסוף) ומגדירה logging.

    באפליקציה הארוזה (בלי חלון שורת פקודה) sys.stdout ו-sys.stderr הם None,
    ו-uvicorn נופל כשהוא מנסה לכתוב אליהם – לכן מחליפים אותם בקובץ.
    הקובץ מתחלף כשהוא עובר 2MB (נשמר עותק אחד קודם, app.log.1).

    Returns:
        Path: הנתיב לקובץ היומן.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / "app.log"
    if path.exists() and path.stat().st_size > 2_000_000:
        path.replace(log_dir / "app.log.1")
    if getattr(sys, "frozen", False) or sys.stdout is None or sys.stderr is None:
        stream = open(path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - פתוח לכל חיי התהליך
        sys.stdout = sys.stderr = stream
        handler: logging.Handler = logging.StreamHandler(stream)
    else:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return path


# ---------------------------------------------------------------- בדיקות Windows

def _message_box(text: str, title: str = WINDOW_TITLE, flags: int = 0x40) -> int:
    """הודעת Windows רגילה (MessageBoxW), מימין לשמאל. מחזירה את הכפתור שנלחץ.

    flags: 0x40 = מידע, 0x10 = שגיאה, 0x4 = כן/לא. מחוץ ל-Windows – הדפסה בלבד.
    """
    if sys.platform != "win32":
        print(f"{title}: {text}")
        return 0
    import ctypes
    MB_RTLREADING, MB_RIGHT = 0x00100000, 0x00080000
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags | MB_RTLREADING | MB_RIGHT)


def acquire_single_instance() -> object | None:
    """מוודאת שרק עותק אחד של האפליקציה רץ (Mutex בשם קבוע, לכל משתמש).

    Returns:
        ה-handle של ה-Mutex (צריך להחזיק אותו עד היציאה), או None אם עותק
        אחר כבר רץ. מחוץ ל-Windows – תמיד מצליח.
    """
    if sys.platform != "win32":
        return object()
    import ctypes
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return None
    return handle


def webview2_version() -> str | None:
    """גרסת ה-WebView2 Runtime המותקנת, או None אם אינו מותקן.

    בודקת את המפתחות שמיקרוסופט מתעדת (לכל המחשב ולמשתמש הנוכחי).
    מחוץ ל-Windows מחזירה "n/a" (שם משתמשים במנוע של המערכת).
    """
    if sys.platform != "win32":
        return "n/a"
    import winreg
    keys = [(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_GUID}"),
            (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_GUID}"),
            (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_GUID}")]
    for hive, path in keys:
        try:
            with winreg.OpenKey(hive, path) as k:
                version, _ = winreg.QueryValueEx(k, "pv")
                if version and version != "0.0.0.0":
                    return str(version)
        except OSError:
            continue
    return None


# ---------------------------------------------------------------- השרת

def free_port() -> int:
    """מבקשת ממערכת ההפעלה פורט פנוי ב-127.0.0.1 ומחזירה אותו."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((DEFAULT_HOST, 0))
        return sock.getsockname()[1]


def open_catalog(data_dir=None, seed: bool = True, status=None):
    """פותחת את הקטלוג, ובהפעלה הראשונה טוענת את נתוני הבסיס.

    Args:
        status: פונקציה שמקבלת הודעת מצב בעברית (למסך "טוען…"), או None.

    Returns:
        bootstrap.Catalog
    """
    from homelib.bootstrap import init_catalog
    from homelib.importers.seed import seed_catalog

    catalog = init_catalog(data_dir)
    if seed:
        from homelib.storage.models import Setting
        with catalog.sessions() as s:
            first = s.get(Setting, "seed.loaded") is None
        if first and status:
            status("הפעלה ראשונה: טוען את רשימות ההוצאות והסופרים… (פעם אחת בלבד)")
        result = seed_catalog(catalog)
        log.info("seed: %s – %s", result["status"], result["summary"].replace("\n", " | "))
    return catalog


def start_server(port: int, catalog):
    """מריצה את השרת בתהליכון רקע ומחכה עד שהוא עונה (עד 30 שניות).

    Returns:
        uvicorn.Server: אובייקט השרת – should_exit=True עוצר אותו.

    Raises:
        RuntimeError: השרת לא עלה בזמן.
    """
    import uvicorn

    from homelib.api.app import create_app
    config = uvicorn.Config(create_app(catalog), host=DEFAULT_HOST, port=port, log_level="warning",
                            log_config=None)  # בלי הגדרות הלוג של uvicorn – הן כותבות ל-stdout
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True, name="uvicorn").start()
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"http://{DEFAULT_HOST}:{port}/api/health", timeout=1)
            return server
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("השרת המקומי לא עלה")


# ---------------------------------------------------------------- החלון

def main(data_dir=None) -> None:
    """פותחת את חלון האפליקציה; חוזרת כשהחלון נסגר."""
    paths = get_paths(data_dir)
    log_path = setup_logging(paths.logs)
    log.info("start – data dir %s, python %s, %s", paths.root, sys.version.split()[0], sys.platform)

    mutex = acquire_single_instance()
    if mutex is None:
        _message_box("ספריה ביתית כבר פתוחה. החלון נמצא בשורת המשימות.")
        return

    if webview2_version() is None:
        log.error("WebView2 runtime not found")
        answer = _message_box("כדי להציג את האפליקציה צריך את רכיב Microsoft Edge WebView2, "
                              "והוא לא נמצא במחשב.\n\nלפתוח את דף ההורדה של מיקרוסופט?", flags=0x10 | 0x4)
        if answer == 6:  # IDYES
            import webbrowser
            webbrowser.open(WEBVIEW2_URL)
        return

    import webview  # pywebview

    # קישורים חיצוניים (מקורות של AI, "הקטלוג הישראלי", דפי מפתחות) – בדפדפן הרגיל, לא בתוך החלון
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    window = webview.create_window(WINDOW_TITLE, html=LOADING_HTML % "פותח את הקטלוג…", width=1400, height=900,
                                   min_size=(900, 600), text_select=True, zoomable=True,
                                   background_color="#FBFAF8")
    state: dict = {}

    def boot() -> None:
        """רץ ברקע אחרי שהחלון נפתח: קטלוג, נתוני בסיס, שרת – ואז מעבר לממשק."""
        try:
            def status(msg: str) -> None:
                window.load_html(LOADING_HTML % html.escape(msg))
            catalog = open_catalog(data_dir, status=status)
            port = free_port()
            state["server"] = start_server(port, catalog)
            window.load_url(f"http://{DEFAULT_HOST}:{port}/")
            log.info("ready on port %s", port)
        except Exception as exc:  # noqa: BLE001 - כל תקלה מוצגת בחלון
            log.exception("startup failed")
            window.load_html(ERROR_HTML % (html.escape(str(exc)), html.escape(str(log_path)),
                                           html.escape(traceback.format_exc())))

    gui = "edgechromium" if sys.platform == "win32" else None
    try:
        webview.start(boot, gui=gui, private_mode=False, storage_path=str(paths.root / "webview"))
    finally:
        if "server" in state:
            state["server"].should_exit = True
        log.info("exit")


if __name__ == "__main__":
    main()
