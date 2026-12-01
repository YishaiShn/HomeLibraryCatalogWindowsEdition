/**
 * columns.ts – הגדרת העמודות של הטבלה המלאה (תוכנית האב, סעיף 6.1).
 *
 * לכל מאפיין של ספר יש עמודה. לכל עמודה:
 *   key      – מזהה קבוע (נשמר בהעדפות הפרופיל)
 *   label    – הכותרת בעברית
 *   width    – רוחב ברירת מחדל בפיקסלים
 *   value    – הערך למיון ולסינון (מספר, מחרוזת או null)
 *   text     – הטקסט שמוצג בתא (ברירת מחדל: value כמחרוזת)
 *   edit     – אם אפשר לערוך בתא: איזה סוג קלט, ולאן נשמר (ספר / אישי)
 *   muted    – האם להציג באפור (למשל ימי קריאה של ספר שעדיין בקריאה)
 *   tip      – טקסט רמז במעבר עכבר (למשל למה ערך מחושב חסר)
 *   numeric  – יישור ומיון מספרי
 */
import type { BookRow } from './types';

/** מידע נוסף שעמודות צריכות לתצוגה: שמות שפות ושמות פרופילים. */
export interface ColumnContext {
  languageName: (code: string | null) => string;
}

export type EditKind = 'text' | 'number' | 'status' | 'rating' | 'textarea';

export interface Column {
  key: string;
  label: string;
  width: number;
  value: (r: BookRow) => string | number | null;
  text?: (r: BookRow, ctx: ColumnContext) => string;
  edit?: { kind: EditKind; target: 'book' | 'personal'; field: string };
  muted?: (r: BookRow) => boolean;
  tip?: (r: BookRow) => string | null;
  numeric?: boolean;
}

export const STATUSES = ['לא התחיל', 'בקריאה', 'נקרא'];

/** שמות של אנשים לתצוגה בתא: שניים ראשונים ועוד "ועוד N". */
export function peopleText(list: { name: string }[]): string {
  if (!list.length) return '';
  const first = list.slice(0, 2).map((p) => p.name).join(', ');
  return list.length > 2 ? `${first} ועוד ${list.length - 2}` : first;
}

/** דירוג כמחרוזת כוכבים: 4.5 → "★★★★½". */
export function stars(rating: number | null): string {
  if (rating == null) return '';
  const full = Math.floor(rating);
  return '★'.repeat(full) + (rating - full >= 0.5 ? '½' : '');
}

/** תאריך ISO → dd/mm/yyyy (תצוגה ישראלית). */
export function dmy(iso: string | null): string {
  if (!iso) return '';
  const [y, m, d] = iso.slice(0, 10).split('-');
  return `${d}/${m}/${y}`;
}

const s = (v: string | null | undefined) => v ?? null;

export const COLUMNS: Column[] = [
  { key: 'code', label: 'מזהה', width: 90, value: (r) => r.code },
  { key: 'title', label: 'שם', width: 260, value: (r) => r.title, edit: { kind: 'text', target: 'book', field: 'title' } },
  { key: 'subtitle', label: 'כותר משנה', width: 160, value: (r) => s(r.subtitle), edit: { kind: 'text', target: 'book', field: 'subtitle' } },
  { key: 'original_title', label: 'שם מקורי', width: 160, value: (r) => s(r.original_title), edit: { kind: 'text', target: 'book', field: 'original_title' } },
  { key: 'authors', label: 'מחבר', width: 170, value: (r) => r.authors.map((a) => a.name).join(', ') || (r.editors.length ? r.editors.map((e) => e.name).join(', ') + ' (עורך)' : null), text: (r) => r.authors.length ? peopleText(r.authors) : r.editors.length ? `${peopleText(r.editors)} (עורך)` : '' },
  { key: 'translators', label: 'מתרגם', width: 140, value: (r) => r.translators.map((a) => a.name).join(', ') || null, text: (r) => peopleText(r.translators) },
  { key: 'editors', label: 'עורך', width: 140, value: (r) => r.editors.map((a) => a.name).join(', ') || null, text: (r) => peopleText(r.editors) },
  { key: 'publisher', label: 'הוצאה', width: 140, value: (r) => r.publisher?.name ?? null },
  { key: 'genres', label: "ז'אנר", width: 140, value: (r) => r.genres.join(', ') || null },
  { key: 'language', label: 'שפה', width: 80, value: (r) => r.language, text: (r, c) => c.languageName(r.language) },
  { key: 'original_language', label: 'שפת מקור', width: 90, value: (r) => r.original_language, text: (r, c) => c.languageName(r.original_language) },
  { key: 'year', label: 'שנה', width: 70, value: (r) => r.year, numeric: true, edit: { kind: 'number', target: 'book', field: 'year' } },
  { key: 'edition', label: 'מהדורה', width: 90, value: (r) => s(r.edition) },
  { key: 'pages', label: 'עמודים', width: 80, value: (r) => r.pages, numeric: true, edit: { kind: 'number', target: 'book', field: 'pages' } },
  { key: 'actual_pages', label: 'עמודים בפועל', width: 100, value: (r) => r.actual_pages, numeric: true, edit: { kind: 'number', target: 'book', field: 'actual_pages' } },
  { key: 'isbn', label: 'ISBN', width: 130, value: (r) => r.isbn },
  { key: 'barcode', label: 'ברקוד', width: 130, value: (r) => r.barcode },
  { key: 'danacode', label: 'דאנאקוד', width: 100, value: (r) => r.danacode, edit: { kind: 'text', target: 'book', field: 'danacode' } },
  { key: 'series', label: 'סדרה', width: 130, value: (r) => r.series, edit: { kind: 'text', target: 'book', field: 'series' } },
  { key: 'series_number', label: "מס' בסדרה", width: 80, value: (r) => r.series_number, edit: { kind: 'text', target: 'book', field: 'series_number' } },
  { key: 'format', label: 'פורמט', width: 90, value: (r) => r.format, edit: { kind: 'text', target: 'book', field: 'format' } },
  { key: 'copies', label: 'עותקים', width: 70, value: (r) => r.copies, numeric: true },
  { key: 'owners', label: 'שייך ל', width: 120, value: (r) => (r._copy ? null : r.owner_names.join(', ')) || 'משותף', muted: (r) => !r.owner_names.length },
  { key: 'purchase_date', label: 'תאריך רכישה', width: 105, value: (r) => r._copy?.purchase_date ?? r.purchase_date, text: (r) => dmy(r._copy?.purchase_date ?? r.purchase_date) },
  { key: 'purchase_price', label: 'מחיר', width: 75, value: (r) => r._copy?.purchase_price ?? r.purchase_price, numeric: true, text: (r) => { const p = r._copy?.purchase_price ?? r.purchase_price; return p == null ? '' : `₪${p}`; } },
  { key: 'status', label: 'סטטוס', width: 95, value: (r) => r.status, edit: { kind: 'status', target: 'personal', field: 'status' } },
  { key: 'rating', label: 'דירוג', width: 85, value: (r) => r.rating, numeric: true, text: (r) => stars(r.rating), edit: { kind: 'rating', target: 'personal', field: 'rating' } },
  { key: 'notes', label: 'הערות', width: 180, value: (r) => r.notes, edit: { kind: 'text', target: 'personal', field: 'notes' } },
  { key: 'wishlist', label: 'משאלה', width: 65, value: (r) => (r.wishlist ? 1 : 0), numeric: true, text: (r) => (r.wishlist ? '♥' : '') },
  { key: 'start_date', label: 'התחלה', width: 95, value: (r) => r.start_date, text: (r) => dmy(r.start_date) },
  { key: 'finish_date', label: 'סיום', width: 95, value: (r) => r.finish_date, text: (r) => dmy(r.finish_date) },
  { key: 'reading_days', label: 'ימי קריאה', width: 85, value: (r) => r.reading_days, numeric: true, muted: (r) => r.in_progress, tip: (r) => r.reading_hint },
  { key: 'pages_per_day', label: 'עמודים ליום', width: 95, value: (r) => r.pages_per_day, numeric: true, tip: (r) => r.reading_hint },
  { key: 'created_at', label: 'נוסף', width: 95, value: (r) => r.created_at, text: (r) => dmy(r.created_at) },
];

export const COLUMN_BY_KEY: Record<string, Column> = Object.fromEntries(COLUMNS.map((c) => [c.key, c]));

/** העמודות שמוצגות כברירת מחדל, לפי הסדר. */
export const DEFAULT_VISIBLE = ['title', 'authors', 'publisher', 'genres', 'year', 'status', 'rating',
  'reading_days', 'pages_per_day', 'owners', 'copies'];

/** הטקסט שמוצג בתא. */
export function cellText(col: Column, row: BookRow, ctx: ColumnContext): string {
  if (col.text) return col.text(row, ctx);
  const v = col.value(row);
  return v == null ? '' : String(v);
}
