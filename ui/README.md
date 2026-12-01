# ui – ממשק הקטלוג (מהדורת Windows)

Svelte 5 + TypeScript, נבנה עם Vite לתיקייה `src/homelib/ui_dist`, ומשם השרת המקומי מגיש אותו.
הממשק הבנוי כבר נמצא ב-`ui_dist`, ולכן להרצת האפליקציה לא צריך Node. רק לשינוי הממשק:

```powershell
cd ui
npm install            # תיקיית node_modules נוצרת כאן – לא לסנכרן ל-Dropbox / OneDrive (ראו למטה)
npm run build          # בנייה מחדש ל-src/homelib/ui_dist
npm run dev            # שרת פיתוח; דורש homelib serve ברקע
npm run check          # בדיקת טיפוסים
```

`node_modules` כבד ומשתנה הרבה – בתיקייה מסונכרנת (Dropbox / OneDrive) כדאי לסמן אותה "התעלם", או לעבוד על עותק מחוץ לה.

הממשק רץ בחלון Microsoft Edge WebView2 (Chromium). `main.ts` חוסם ניווט "אחורה" (Alt+חצים, לחצני העכבר) ורענון (F5),
שלא מתאימים לאפליקציה.

## מבנה

- `src/lib/api.ts` – כל הפניות לשרת
- `src/lib/types.ts` – טיפוסי הנתונים
- `src/lib/columns.ts` – הגדרת עמודות הטבלה
- `src/lib/state.svelte.ts` – המצב המשותף, סינון ומיון, העדפות לכל פרופיל
- `src/lib/text.ts` – נרמול לחיפוש ומיון עברי
- `src/components/` – ProfilePicker, TopBar, BookTable, ColumnMenu, BookView, ReviewQueue,
  AddBook (הוספת ספר + חלון כפילות), EntityPicker / GenrePicker (השלמה אוטומטית ובחירת ז'אנרים),
  Entities / Genres (מסכי ניהול), Receipts / ReceiptViewer (קבלות), ExportDialog (ייצוא), Stats (סטטיסטיקה),
  Scan + DraftCard (סריקה וטיוטות), PageScan (צילום עמוד),
  BarcodeImport (ייבוא ברקודים), LookupSettings (ספקים ו-AI), CoverGallery (עטיפות), BookLookup (חיפוש פרטים)
  אין במהדורה הזאת מסך Notion.
