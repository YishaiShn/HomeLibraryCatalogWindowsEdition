# packaging – אריזה ל-Windows

הכול בתיקייה `windows/`:

| קובץ | מה |
|---|---|
| `build.bat` / `build.ps1` | הבנייה כולה: סביבת Python, בדיקות, PyInstaller, zip נייד ומתקין. מריצים במחשב Windows 10/11 x64 |
| `HomeLibrary.spec` | הגדרות PyInstaller: `HomeLibrary.exe` (חלון) + `homelib.exe` (שורת פקודה) בתיקייה אחת |
| `installer.iss` | מתקין Inno Setup 6: התקנה למשתמש בלי הרשאות מנהל, קיצורי דרך, WebView2 אם חסר. UTF-8 עם BOM |
| `launch_app.py` / `launch_cli.py` | נקודות הכניסה של שני קובצי ההפעלה |
| `HomeLibrary.ico` / `.png` | סמל האפליקציה; `make_icon.py` יוצר אותו מחדש |
| `version_info.txt` | פרטי הקובץ ב-Windows (גרסה, שם); `build.ps1` כותב אותו מחדש לפי `homelib.__version__` |

הערות:
- **SQLite FTS5** – החיפוש המלא דורש FTS5. ה-Python של python.org כולל אותו; `build.ps1` בודק לפני הבנייה.
- **מפתחות API** – keyring משתמש ב-WinVaultKeyring (מנהל האישורים של Windows) דרך pywin32-ctypes;
  ה-spec כולל את ה-backend ואת ה-metadata של keyring.
- **HEIC** – pillow-heif (תמונות iPhone ב"צילום עמוד") ארוזה עם הספרייה המקומפלת שלה (`collect_all` ב-spec).
- **חלון** – pywebview עם `gui="edgechromium"` (WebView2, דרך pythonnet). WebView2 כלול ב-Windows 11
  ובכל Windows 10 מעודכן; המתקין מתקין אותו אם חסר, והאפליקציה מציגה הודעה עם קישור אם עדיין חסר.
- **בלי חתימה דיגיטלית** – SmartScreen יזהיר בהפעלה הראשונה של המתקין ("מידע נוסף ← הפעל בכל זאת").
  כדי להימנע מזה צריך תעודת Code Signing ו-`signtool sign` על שני קובצי ה-exe ועל המתקין.
