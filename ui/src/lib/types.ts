/**
 * types.ts – טיפוסי הנתונים שהממשק מקבל מה-API.
 *
 * המבנה תואם ל-core/table.py (book_rows / book_detail) ול-api/*.py בצד
 * השרת. שינוי שם של שדה שם מחייב שינוי גם כאן.
 */

/** אדם (סופר / מתרגם / עורך) כפי שמופיע בספר: מזהה הישות והשם ששימש בספר. */
export interface PersonRef {
  id: number;
  code: string;
  name: string;
  role?: string;
}

/** הוצאה של ספר: מזהה, השם שהופיע בספר ונתיב האייקון (אם יש). */
export interface PublisherRef {
  id: number;
  code: string;
  name: string;
  icon: string | null;
}

/** עותק פיזי של ספר. owners ריק = משותף לכל הבית. */
export interface CopyRow {
  id: number;
  code: string;
  owners: number[];
  printing_number: number | null;
  print_year: number | null;
  location_id: number | null;
  holding: string | null;
  purchase_date: string | null;
  purchase_price: number | null;
  currency: string | null;
  condition: string | null;
  notes: string | null;
}

/** שורת טבלה – ספר אחד עם הנתונים האישיים של הפרופיל הפעיל. */
export interface BookRow {
  id: number;
  code: string;
  title: string;
  subtitle: string | null;
  original_title: string | null;
  authors: PersonRef[];
  translators: PersonRef[];
  editors: PersonRef[];
  publisher: PublisherRef | null;
  genres: string[];
  genre_ids: number[];
  language: string | null;
  original_language: string | null;
  year: number | null;
  edition: string | null;
  pages: number | null;
  actual_pages: number | null;
  isbn: string | null;
  barcode: string | null;
  danacode: string | null;
  series: string | null;
  series_number: string | null;
  format: string | null;
  copies: number;
  copy_list: CopyRow[];
  owners: number[];
  owner_names: string[];
  purchase_date: string | null;
  purchase_price: number | null;
  status: string | null;
  rating: number | null;
  notes: string | null;
  wishlist: boolean;
  start_date: string | null;
  finish_date: string | null;
  reading_days: number | null;
  in_progress: boolean;
  pages_per_day: number | null;
  reading_hint: string | null;
  has_cover: boolean;
  created_at: string | null;
  /** בשורה לכל עותק – העותק שהשורה מייצגת. */
  _copy?: CopyRow;
}

/** קריאה אחת בדף הספר, עם הסטטיסטיקה המחושבת שלה. */
export interface ReadingRow {
  id: number;
  start_date: string | null;
  finish_date: string | null;
  days: number | null;
  in_progress: boolean;
  pages_per_day: number | null;
  hint: string | null;
  notes: string | null;
}

/** צירי הדפדוף שהשרת מחשב: אותה הוצאה (לפי שם) ואותו סופר (לפי שנה ושם). */
export interface Axes {
  publisher: number[];
  authors: { code: string; name: string; ids: number[] }[];
}

/** ספר בודד: שורת הטבלה ועוד תקציר, כל הקריאות, כיוון כתיבה וצירים. */
export interface BookDetail extends BookRow {
  summary: string | null;
  readings: ReadingRow[];
  cover_source: string | null;
  direction: 'rtl' | 'ltr';
  axes: Axes;
}

/** פרופיל. */
export interface Profile {
  id: number;
  name: string;
  role: 'admin' | 'member' | 'child';
  color: string | null;
  has_pin: boolean;
  is_active?: boolean;
  can?: string[];
}

/** פריט בתור "לאישור". */
export interface ReviewItem {
  id: number;
  kind: 'person_unknown' | 'person_ambiguous' | 'notion_duplicate' | 'cover_pending' | 'genre_unknown';
  payload: {
    book_id?: number;
    code?: string;
    page_id?: string;
    existing_book_id?: number;
    role?: 'author' | 'translator' | 'editor';
    name?: string;
    title?: string;
    url?: string;
    existing_code?: string;
    suggestions?: { code: string; name: string }[];
    candidates?: { code: string; name: string }[];
  };
  book: { id: number; code: string; title: string } | null;
}

/** תוצאת השלמה אוטומטית. */
export interface Suggestion {
  code: string;
  matched: string;
  others: string[];
  exact: boolean;
  books: number;
}

/** שפה. */
export interface Language {
  code: string;
  name_he: string;
  name_native: string;
  direction: 'rtl' | 'ltr';
  visible: boolean;
}

/**
 * אדם/הוצאה כפי שנשלחים לשרת בשמירת ספר: מחרוזת (שם שהוקלד – השרת מוצא
 * או יוצר ישות) או ישות שנבחרה מההשלמה ({code, name}); role – לעורכים.
 */
export type PersonInput = string | { code: string; name: string; role?: string };

/** ז'אנר ברשימה השטוחה של /api/genres. */
export interface GenreRow {
  id: number;
  code: string;
  name: string;
  name_en: string | null;
  parent_id: number | null;
  color: string | null;
  count: number;
}

/** שורה במסך ניהול הישויות. */
export interface EntityListItem {
  code: string;
  name: string;
  others: string[];
  books: number;
}

/** שם של ישות (בדף הישות). */
export interface EntityName {
  id: number;
  name: string;
  language: string | null;
  primary: boolean;
}

/** דף ישות: שמות, שדות חיצוניים וספרים. */
export interface EntityPage {
  code: string;
  kind: string;
  names: EntityName[];
  fields: Record<string, unknown>;
  books: { id: number; code: string; title: string; year: number | null }[];
}

/** קבלה (core/receipts.receipt_dict). mismatch = סכום הקבלה פחות סכום הקישורים. */
export interface ReceiptRow {
  id: number;
  kind: 'pdf' | 'html' | 'image';
  original_name: string | null;
  receipt_date: string | null;
  store: string | null;
  total: number | null;
  currency: string | null;
  notes: string | null;
  added_by: number | null;
  added_by_name: string | null;
  shared: boolean;
  links: { copy_id: number; copy_code: string | null; book_id: number | null; title: string | null; amount: number | null }[];
  mismatch: number | null;
  created?: boolean;
  filled?: string[];
}

/** ממוצעי קריאה לקבוצה (פרופיל / שנה / ז'אנר). */
export interface ReadingSummary {
  finished: number;
  pages: number;
  avg_days: number | null;
  avg_pages_per_day: number | null;
}

/** קריאה ברשימת המהירים / האיטיים. */
export interface ReadingEntry {
  book_id: number; title: string; finish_date: string; days: number; pages: number | null; pages_per_day: number | null;
}

/** תשובת /api/reading-stats. */
export interface ReadingStatsReply {
  profiles: (ReadingSummary & { id: number; name: string; in_progress: number })[];
  detail: ReadingSummary & {
    id: number; name: string; in_progress: number;
    by_year: (ReadingSummary & { year: number })[];
    by_genre: (ReadingSummary & { genre_id: number; genre: string })[];
    fastest: ReadingEntry[];
    slowest: ReadingEntry[];
  };
}

/** מפתח API במסך "מפתחות API" (/api/keys). הערך עצמו לא מגיע לממשק אף פעם. */
export interface ApiKeyInfo {
  name: string;
  label: string;
  /** "ai" / "books" */
  group: string;
  configured: boolean;
  // השדות הבאים – למנהל בלבד
  purpose?: string;
  url?: string;
  how?: string;
  placeholder?: string;
  optional?: boolean;
  /** מאיפה נקרא: env / keychain (= מנהל האישורים של Windows) / memory / file, או null כשלא מוגדר */
  source?: 'env' | 'keychain' | 'memory' | 'file' | null;
  /** ••••abcd */
  hint?: string | null;
  /** יש ערך בקובץ secrets.env */
  in_file?: boolean;
  /** יש ערך במנהל האישורים (גם אם משתנה סביבה גובר עליו) */
  stored?: boolean;
}

/** תשובת GET /api/keys. */
export interface ApiKeysReply {
  keys: ApiKeyInfo[];
  /** איפה יישמר מפתח חדש: keychain (= מנהל האישורים של Windows) או memory */
  storage?: 'keychain' | 'memory';
  file?: { path: string | null; with_values: number };
}

/** שדה בטיוטה: הערך שנבחר, מאיזה ספק, וחלופות מספקים אחרים. */
export interface DraftField { value: unknown; source: string; alts: { value: unknown; source: string }[] }

/** טיוטת ספר מסריקה / מייבוא ברקודים (core/drafts). */
export interface Draft {
  id: number;
  review_status: string;
  code: string;
  kind: 'isbn' | 'barcode' | 'page';
  isbn13: string | null;
  barcode: string | null;
  status: 'queued' | 'ready' | 'not_found' | 'exists' | 'error' | 'approved' | 'skipped';
  fields: Record<string, DraftField>;
  covers: { url: string; source: string }[];
  sources: Record<string, string>;
  field_sources?: Record<string, string>;
  confidence: 'high' | 'medium' | 'low' | null;
  categories?: string[];
  existing_book_id: number | null;
  existing?: { id: number; code: string; title: string; copies: number } | null;
  duplicate_of_draft?: number;
  job_id: number | null;
  owners: number[] | null;
  copy?: boolean;
  errors: string[];
  attempts: number;
  ai_used: boolean;
  cost_usd: number;
  /** מצילום עמוד: הטקסט המודפס לכל שדה, והערת הקורא. */
  page_evidence?: Record<string, string>;
  page_notes?: string | null;
}

/** מה שנקרא מצילום עמוד (providers/vision.PageResult). */
export interface PageResult {
  fields: Record<string, { value: unknown; evidence: string | null }>;
  page_kind: string | null;
  confidence: number;
  notes: string | null;
  cost_usd: number;
  model: string | null;
}

/** שורת השוואה בין מה שנקרא לבין הספר (core/page_scan.compare). */
export interface PageRow {
  field: string;
  label: string;
  target: 'book' | 'copy';
  current: unknown;
  found: unknown;
  evidence: string | null;
  same: boolean;
  checked: boolean;
}

export interface PageCompare {
  rows: PageRow[];
  copies: { id: number; code: string; printing_number: number | null; print_year: number | null }[];
  copy_id: number | null;
}

/** הגדרות AI ועלות (providers/ai.ai_settings). */
export interface AiSettings {
  enabled: boolean; has_key: boolean; model: string; cap_usd: number; spent_usd: number; estimate_usd: number;
  max_searches: number;
}

/** תשובת /api/lookup/settings. */
export interface LookupSettings {
  providers: { name: string; label: string }[];
  missing: string[];
  ai: AiSettings;
  scan_use_ai: boolean;
  models: string[];
}

/** ייבוא קובץ ברקודים (core/barcode_import.job_summary). */
export interface ImportJobRow {
  id: number; filename: string; status: 'running' | 'paused' | 'done';
  options: { owners: number[] | null; duplicates: string; existing: string; free_only: boolean; use_ai: boolean };
  file_counts: Record<string, number>; drafts: number; by_status: Record<string, number>; done: number;
  progress: number; cost_usd: number; created_at: string; finished_at: string | null;
}

/** תצוגה מקדימה של קובץ ברקודים. */
export interface ImportPreview {
  counts: { lines: number; valid: number; isbn: number; barcode: number; invalid: number; dup_in_file: number; existing: number };
  estimate: { ai_max_usd: number; new: number };
  invalid_rows: { line: number; raw: string }[];
  ai: AiSettings;
}

/** מועמד לעטיפה. */
export interface CoverCandidate { url: string; source: string; saved: boolean; cover_id?: number; main?: boolean; width?: number; height?: number }

/** תוצאת חיפוש פרטים לספר קיים. */
export interface LookupResult {
  fields: Record<string, DraftField>; covers: { url: string; source: string }[]; sources: Record<string, string>;
  confidence: string; errors: string[]; cost_usd: number; field_sources?: Record<string, string>;
}
