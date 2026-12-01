# קטלוג ספריה ביתית – מהדורת Windows

גרסה של האפליקציה ל-**Windows 10 ומעלה (64 ביט)**, שנבנתה מקוד גרסת ה-Mac (`../home-library`) עם שני הבדלים עיקריים:

1. **אין שום סנכרון עם Notion** – לא סנכרון ברקע, לא מסך Notion, לא מפתח Notion, ולא ייבוא מגיבוי Notion.
   הקטלוג עומד לגמרי בפני עצמו.
2. **נארזת כאפליקציית Windows** – קובץ התקנה אחד (`HomeLibrary-Setup-<גרסה>.exe`), שמתקין בלי הרשאות מנהל,
   עם סמל בתפריט התחל, ונפתח בחלון משלו (Microsoft Edge WebView2).

כל השאר זהה לגרסת ה-Mac: טבלה מלאה, ספר בודד עם שלושה צירי דפדוף, הוספה ועריכה עם השלמה אוטומטית,
אנשים/הוצאות/ז'אנרים, קבלות, ייצוא ל-CSV/Excel, סטטיסטיקות קריאה, פרופילים ומפתחות API – וגם שלב 5
(חיפוש פרטים בספקים ו-AI, סריקה רציפה, טיוטות, ייבוא קובץ ברקודים, עטיפות) ו"צילום עמוד" (למטה).

## צילום עמוד (עמוד הקרדיטים / השער, עם AI)

מצלמים את עמוד הקרדיטים של הספר (ואם צריך גם את השער), ו-Claude קורא מהתמונה – בלי חיפוש ברשת – שנת הוצאה,
מהדורה, מספר הדפסה ושנת הדפסה, ISBN, דאנאקוד, שם מקורי ושפת מקור, מחברים, מתרגמים, עורכים עם תפקיד,
הוצאה וסדרה. לכל שדה מוצג גם הטקסט כפי שהוא מודפס, לבדיקה. שנה עברית (תשע"ט) מומרת ללועזית.

- **בדף ספר** – "צילום עמוד…": טבלת השוואה. שדה שריק עכשיו מסומן מראש; שדה עם ערך אחר – רק אם מסמנים.
  מספר ההדפסה ושנת ההדפסה נכנסים לעותק (עם כמה עותקים – בוחרים לאיזה), כל השאר לספר.
- **בטיוטה** (מסך "סריקה") – "צילום עמוד…": מה שנקרא גובר על הספקים (הקודם נשאר חלופה).
- **ספר חדש** – "ספר מצילום עמוד…" במסך "סריקה": יש ISBN בעמוד → טיוטה רגילה שהספקים משלימים; אין → טיוטה מהעמוד.
- **שורת פקודה** – `homelib read-page IMAGE... [--book B-000123] [--apply]`.

תמונות: עד 4, בגרירה לחלון, בבחירת קבצים או בהדבקה (**Ctrl+V** – למשל צילום מסך עם Win+Shift+S, או תמונה
מהטלפון דרך Phone Link / OneDrive). גם HEIC מ-iPhone נתמך (pillow-heif ארוזה עם האפליקציה).
התמונות לא נשמרות. דורש מפתח Claude (מסך "מפתחות API"); העלות (כ-0.03$ לעמוד ב-Sonnet) נספרת באותה תקרה
חודשית של ה-AI (מסך "עוד ▾ ← ספקים ו-AI").

## התקנה (במחשב Windows)

1. מריצים את `HomeLibrary-Setup-<גרסה>.exe` (איך בונים אותו – למטה, "בניית המתקין").
   - ההתקנה למשתמש הנוכחי, ל-`%LOCALAPPDATA%\Programs\HomeLibrary`, בלי הרשאות מנהל.
   - אם חסר רכיב Microsoft Edge WebView2 – המתקין מתקין אותו (ב-Windows 11 ובכל Windows 10 מעודכן הוא כבר קיים).
   - Windows SmartScreen עלול להזהיר ש"Windows הגן על המחשב", כי הקובץ לא חתום דיגיטלית.
     לוחצים **מידע נוסף ← הפעל בכל זאת**.
2. פותחים את **ספריה ביתית** מתפריט התחל.
   בהפעלה הראשונה נטענים נתוני הבסיס שארוזים באפליקציה – 313 הוצאות, 25 אייקונים, כ-8,300 סופרים
   וכ-1,270 מתרגמים, 44 ז'אנרים ו-9 שפות. זה לוקח כ-15 שניות, פעם אחת בלבד.

## איפה הנתונים

| מה | איפה |
|---|---|
| הקטלוג (`library.db`), עטיפות, קבלות, גיבויים | `%LOCALAPPDATA%\HomeLibrary` (קיצור דרך בתפריט התחל: "תיקיית הנתונים של ספריה ביתית") |
| יומן תקלות | `%LOCALAPPDATA%\HomeLibrary\logs\app.log` |
| מפתחות API | **מנהל האישורים של Windows** (Credential Manager ← Windows Credentials, רשומות `HomeLibrary`), מוצפנים לחשבון המשתמש |
| קובצי ייצוא | תיקיית **הורדות** של המשתמש |

התיקייה `%LOCALAPPDATA%` מקומית ולא מסונכרנת לענן – בכוונה: סנכרון OneDrive / Dropbox של קובץ SQLite פתוח עלול להשחית אותו.
הסרת האפליקציה **לא** מוחקת את הקטלוג.

אפשר לעבוד על תיקיית נתונים אחרת עם משתנה הסביבה `HOMELIB_DATA_DIR`, או `homelib --data-dir <תיקייה>`.

## העברת הקטלוג מה-Mac

מבנה מסד הנתונים זהה בשתי הגרסאות, ולכן אפשר להעביר את הקטלוג הקיים כמו שהוא – ספרים, עותקים, קריאות, דירוגים,
קבלות, עטיפות, פרופילים והחלטות שכבר התקבלו בתור "לאישור".

1. ב-Mac: סוגרים את האפליקציה, ומעתיקים את התיקייה `~/Library/Application Support/HomeLibrary` כולה
   (למשל לתיקייה ב-Dropbox, או לדיסק און קי).
2. ב-Windows: סוגרים את ספריה ביתית, פותחים מתפריט התחל את **שורת הפקודה של ספריה ביתית**, ומריצים:

   ```bat
   homelib import-catalog "C:\Users\<שם>\Dropbox\HomeLibrary"
   ```

   - אם בקטלוג ב-Windows כבר יש ספרים – הפקודה עוצרת. כדי להחליף אותו (אחרי גיבוי אוטומטי ל-`backups\`): מוסיפים `--replace`.
   - אפשר להצביע גם ישר על הקובץ `library.db`.
3. פותחים את ספריה ביתית.

מה קורה לשאריות של Notion: בפתיחה הראשונה נמחקים הקישורים ספר↔עמוד, התור היוצא, ההתנגשויות וההגדרות של Notion.
פריטים בתור "לאישור" שהיו קשורים לעמודים שהועברו לפח ב-Notion נסגרים; פריטים של "ספרים כפולים מהייבוא"
נשארים, ואפשר לפתור אותם במסך "לאישור" (**עותק נוסף לספר הקיים** / **התעלמות**). שום ספר לא נמחק.
הטבלאות `notion_links`, `sync_outbox`, `sync_conflicts` נשארות במבנה (ריקות) כדי שהמבנה יישאר זהה לגרסת ה-Mac.

## מה השתנה לעומת גרסת ה-Mac

| נושא | Mac | Windows |
|---|---|---|
| Notion | סנכרון דו-כיווני של 18 עמודות, מסך Notion, `homelib notion …`, `import-notion` | **אין.** הקוד (`notion/`, `api/sync.py`, `importers/notion.py`, `NotionSync.svelte`) הוסר |
| מפתח NOTION_TOKEN | במסך "מפתחות API" | הוסר (5 מפתחות: Claude, OpenAI, Gemini, Google Books, הספרייה הלאומית) |
| חלון | pywebview + WKWebView | pywebview + Microsoft Edge WebView2; מופע יחיד; מסך "טוען…"; יומן לקובץ |
| תיקיית נתונים | `~/Library/Application Support/HomeLibrary` | `%LOCALAPPDATA%\HomeLibrary` |
| מפתחות API | Keychain | מנהל האישורים של Windows (keyring → WinVaultKeyring) |
| נתוני בסיס | נטענים ידנית מ-Dropbox (`import-publishers`, `import-authors`) | ארוזים באפליקציה (`src/homelib/seed/`), נטענים לבד בהפעלה הראשונה (או `homelib init --seed`) |
| העברת קטלוג | – | `homelib import-catalog` |
| קיצורי מקלדת | Option+←/→ = אותו סופר; ⌘↵ שומר | **Alt**+←/→ = אותו סופר; **Ctrl+Enter** שומר. Alt+חצים, לחצני "אחורה" בעכבר ו-F5 לא מנווטים/מרעננים את החלון |
| ייצוא מחלון האפליקציה | `~/Downloads` | תיקיית "הורדות" של Windows (גם אם הועברה למקום אחר) |
| גופן | San Francisco | Segoe UI |
| עמודת "Notion" בטבלה ובייצוא | יש | הוסרה |
| אריזה | PyInstaller → .app (שלב 6, טרם נבנה) | PyInstaller → תיקייה + מתקין Inno Setup (`packaging/windows/`) |
| צילום עמוד – הדבקה | ⌘V, "המשכיות מצלמה" מ-iPhone | Ctrl+V, צילום מסך (Win+Shift+S) או תמונה מהטלפון |
| צילום עמוד – HEIC | pillow-heif, או sips של macOS | pillow-heif (תלות של החבילה) |
| עטיפות שממתינות | מ-Notion, ונשלחות חזרה לעמודת Cover | רק הורדה (מקטלוג שהועבר מה-Mac); לא נשלחות לשום מקום |

## בניית המתקין

PyInstaller לא בונה קובצי Windows ממחשב אחר, ולכן הבנייה נעשית **במחשב Windows** (אפשר גם במכונה וירטואלית,
למשל Parallels במק) – או בענן, ב-GitHub Actions.

### במחשב Windows

1. מתקינים פעם אחת:
   - Python 3.12 או 3.13 מ-[python.org](https://www.python.org/downloads/windows/) (או `winget install Python.Python.3.12`)
   - Inno Setup 6 (`winget install JRSoftware.InnoSetup`) – בשביל קובץ ההתקנה; בלעדיו נבנה רק zip נייד.
2. מעתיקים את התיקייה `HomeLibraryCatalogWindowsEdition` לדיסק המקומי (אם היא בתיקייה משותפת של Parallels,
   עדיף להעתיק ל-`C:\` – הבנייה מהירה ובטוחה יותר).
3. לחיצה כפולה על `packaging\windows\build.bat` (או ב-PowerShell:
   `powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1`).

הסקריפט יוצר סביבת Python ב-`%LOCALAPPDATA%\HomeLibraryBuild`, מתקין את החבילות, בודק ש-SQLite תומך ב-FTS5,
מריץ את הבדיקות (pytest), אורז עם PyInstaller, מריץ בדיקת עשן על `homelib.exe` המוכן, מוריד את מתקין WebView2
ובונה את המתקין. התוצאה בתיקייה `dist\`:

- `HomeLibrary-Setup-<גרסה>.exe` – קובץ ההתקנה
- `HomeLibrary-portable-<גרסה>.zip` – גרסה ניידת (מחלצים ומפעילים את `HomeLibrary.exe`)

פרמטרים: `-SkipTests`, `-SkipInstaller`, `-BuildUi` (בנייה מחדש של הממשק; דורש Node.js), `-Clean`.

### בענן (GitHub Actions)

מעלים את התיקייה למאגר ב-GitHub ומריצים את ה-workflow **Build Windows installer**
(`.github/workflows/build-windows.yml`). הקבצים מופיעים בסוף הריצה תחת Artifacts.

## פיתוח והרצה בלי אריזה

```powershell
cd HomeLibraryCatalogWindowsEdition
py -3.12 -m venv $env:LOCALAPPDATA\HomeLibraryDev\venv
& $env:LOCALAPPDATA\HomeLibraryDev\venv\Scripts\Activate.ps1
pip install -e ".[dev,app]"

homelib init --seed       # קטלוג + נתוני בסיס
homelib-app               # חלון האפליקציה
homelib serve             # או: שרת בלבד, ואז http://127.0.0.1:8765 בדפדפן
pytest                    # 124 בדיקות
```

הממשק (Svelte 5 + TypeScript) כבר בנוי ב-`src/homelib/ui_dist`; לשינוי שלו – `ui/README.md`.

## שורת הפקודה (`homelib`)

באפליקציה המותקנת: `homelib.exe` בתיקיית ההתקנה (קיצור דרך בתפריט התחל: "שורת הפקודה של ספריה ביתית").

```bat
homelib init [--seed]                  יצירת הקטלוג / טעינת נתוני הבסיס
homelib import-catalog DIR [--replace] העברת קטלוג קיים (מה-Mac)
homelib read-page IMAGE... [--book B-000123] [--apply]   צילום עמוד
homelib lookup ISBN [--ai]             חיפוש ספר בספקים (ו-AI)
homelib import-barcodes FILE [--free-only] [--existing skip|copy]
homelib review list | resolve | create-all
homelib keys list | set | test | delete | import-file
homelib import-publishers | import-authors | import-entities
homelib stats
homelib serve [--port N]
```

## מבנה

```
src/homelib/
  config.py          תיקיית הנתונים (%LOCALAPPDATA%\HomeLibrary), תיקיית ההורדות
  bootstrap.py       פתיחת קטלוג: מיגרציות + שפות + ז'אנרים + מנהל + ניתוק שאריות Notion
  cli.py             הפקודה homelib
  storage/           models.py, db.py, migrations/ (זהות לגרסת ה-Mac)
  core/              normalize, ids, users, languages, genres, entities, books, personal, reading, review,
                     table, receipts, export, stats, secrets (מנהל האישורים), legacy (ניתוק Notion),
                     drafts, barcode_import, covers (שלב 5), page_scan (צילום עמוד)
  importers/         publishers, authors, entities_file, seed (נתוני בסיס ארוזים), catalog_move (העברה מה-Mac)
  api/               FastAPI (127.0.0.1 בלבד): meta, books, entities, receipts, export, stats, keys, drafts, pages
  shell/app.py       חלון Windows: מופע יחיד, בדיקת WebView2, מסך טעינה, יומן
  seed/              הוצאות, אייקונים וסופרים – נטענים בהפעלה הראשונה
  ui_dist/           הממשק הבנוי
  providers/         openlibrary, googlebooks, nli, registry, ai (Claude + תקרה חודשית), vision (צילום עמוד),
                     worker (עובד רקע לטיוטות ועטיפות), keycheck
ui/                  קוד הממשק
tests/               124 בדיקות (pytest), כולל test_windows.py, test_lookup.py, test_page_scan.py
packaging/windows/   HomeLibrary.spec (PyInstaller), installer.iss (Inno Setup), build.ps1 / build.bat, סמל
```

לכל מודול, מחלקה ופונקציה יש תיאור מפורט בעברית בתוך הקוד.
