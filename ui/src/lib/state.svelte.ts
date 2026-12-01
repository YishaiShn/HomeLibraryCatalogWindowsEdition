/**
 * state.svelte.ts – המצב המשותף של הממשק (Svelte 5 runes).
 *
 * app – כל מה שכמה רכיבים צריכים לראות: הפרופיל, השורות, התצוגה, החיפוש,
 * הסינונים, המיון, העמודות, המסך הנוכחי והספר הפתוח.
 * table.rows – השורות אחרי תצוגה + חיפוש + סינון + מיון (+ שורה לכל עותק).
 *
 * העדפות התצוגה (עמודות, מיון, תצוגה, תצוגות שמורות) נשמרות לכל פרופיל
 * בשרת (/api/prefs) אוטומטית, שנייה אחרי כל שינוי.
 */
import { api, setToken } from './api';
import { COLUMN_BY_KEY, COLUMNS, DEFAULT_VISIBLE, cellText, type ColumnContext } from './columns';
import { compareValues, normalize } from './text';
import type { BookRow, GenreRow, Language, Profile } from './types';

export interface ColumnPref { key: string; visible: boolean; width: number; }
export interface SortKey { key: string; dir: 1 | -1; }
/** הגדרות ייצוא (כמו שנשלחות ל-/api/export), עם שם – לייצוא שמור. */
export interface ExportConfig {
  format: 'csv' | 'xlsx'; mode: 'user' | 'unified'; profile_id: number | null; only_owned: boolean;
  columns: string[] | null; params: { key: string; value?: string; low?: string; high?: string }[]; include_ids: boolean;
}
export interface SavedExport { name: string; config: ExportConfig; }
export interface SavedView {
  name: string; columns: ColumnPref[]; sort: SortKey[]; filters: Record<string, string>; view: string; perCopy: boolean;
}

/** סדר העמודות ההתחלתי: המוצגות לפי DEFAULT_VISIBLE, ואחריהן כל השאר מוסתרות. */
function defaultColumns(): ColumnPref[] {
  const shown = DEFAULT_VISIBLE.map((k) => ({ key: k, visible: true, width: COLUMN_BY_KEY[k].width }));
  const rest = COLUMNS.filter((c) => !DEFAULT_VISIBLE.includes(c.key)).map((c) => ({ key: c.key, visible: false, width: c.width }));
  return [...shown, ...rest];
}

export const app = $state({
  user: null as Profile | null,
  users: [] as Profile[],
  languages: [] as Language[],
  /** כל הז'אנרים (לבוחר הז'אנרים ולמסך הניהול); נטען בכניסה ואחרי כל שינוי. */
  genres: [] as GenreRow[],
  rows: [] as BookRow[],
  loading: false,
  error: '' as string,
  /** "all" = כל הספרים שבבית, "mine" = הספרים שלי, "owner:<id>" = לפי בעלים, "shared" = משותפים */
  view: 'all',
  search: '',
  filters: {} as Record<string, string>,
  sort: [{ key: 'title', dir: 1 }] as SortKey[],
  columns: defaultColumns(),
  perCopy: false,
  savedViews: [] as SavedView[],
  /** ייצואים שמורים של הפרופיל (כולל הפורמט), להרצה חוזרת. */
  savedExports: [] as SavedExport[],
  screen: 'login' as 'login' | 'table' | 'book' | 'review' | 'add' | 'entities' | 'genres' | 'receipts' | 'stats' | 'keys' | 'scan' | 'import' | 'lookup',
  bookId: null as number | null,
  /** סדר הטבלה שהוקפא בכניסה לספר בודד (ציר הדפדוף "טבלה"). */
  frozenOrder: [] as number[],
  /** השורה שצריך לגלול אליה בחזרה לטבלה. */
  returnTo: null as number | null,
  reviewCount: 0,
  /** טיוטות שמחכות להחלטה (מוכנות / לא נמצאו / קיימות) – למונה ליד "סריקה". */
  draftCount: 0,
});

/** הקשר לעמודות: שם שפה בעברית לפי קוד. */
export const ctx: ColumnContext = {
  languageName: (code) => app.languages.find((l) => l.code === code)?.name_he ?? code ?? '',
};

/** האם שורה שייכת לתצוגה הנוכחית (כל הבית / שלי / בעלים מסוים / משותפים). */
function inView(r: BookRow): boolean {
  const owners = r._copy ? r._copy.owners : r.owners;
  if (app.view === 'all') return true;
  if (app.view === 'shared') return owners.length === 0;
  if (app.view === 'mine') return !!app.user && owners.includes(app.user.id);
  if (app.view.startsWith('owner:')) return owners.includes(Number(app.view.slice(6)));
  return true;
}

/** טקסט החיפוש של שורה: שם, שמות אנשים, הוצאה, ז'אנרים, סדרה ומזהים. */
function haystack(r: BookRow): string {
  return normalize([r.title, r.subtitle, r.original_title, ...r.authors.map((a) => a.name),
    ...r.translators.map((a) => a.name), ...r.editors.map((a) => a.name), r.publisher?.name,
    ...r.genres, r.series, r.isbn, r.barcode, r.danacode, r.code].filter(Boolean).join(' '));
}

const searchIndex = $derived(new Map(app.rows.map((r) => [r.id, haystack(r)])));

/** השורות להצגה: פירוק לעותקים (אם נבחר), תצוגה, חיפוש, סינון לפי עמודה ומיון רב-שלבי. */
const visibleRows = $derived.by(() => {
  let rows: BookRow[] = app.perCopy
    ? app.rows.flatMap((r) => (r.copy_list.length ? r.copy_list.map((c) => ({ ...r, _copy: c })) : [r]))
    : app.rows;
  rows = rows.filter(inView);
  const words = normalize(app.search).split(' ').filter(Boolean);
  if (words.length) rows = rows.filter((r) => { const h = searchIndex.get(r.id) ?? ''; return words.every((w) => h.includes(w)); });
  for (const [key, f] of Object.entries(app.filters)) {
    const col = COLUMN_BY_KEY[key];
    const q = normalize(f);
    if (!col || !q) continue;
    rows = rows.filter((r) => normalize(cellText(col, r, ctx)).includes(q));
  }
  const sorts = app.sort.filter((s) => COLUMN_BY_KEY[s.key]);
  if (sorts.length) {
    rows = [...rows].sort((a, b) => {
      for (const s of sorts) {
        const col = COLUMN_BY_KEY[s.key];
        const c = compareValues(col.value(a), col.value(b), s.dir);
        if (c) return c;
      }
      return a.id - b.id;
    });
  }
  return rows;
});

export const table = {
  /** השורות אחרי כל הסינונים והמיון. */
  get rows() { return visibleRows; },
};

/** טוענת מחדש את כל השורות מהשרת (אחרי עריכה, או בכניסה). */
export async function reloadRows(): Promise<void> {
  app.loading = true;
  try {
    app.rows = await api.books();
    app.reviewCount = countReview(await api.review());
    refreshDraftBadge();
  } catch (e) {
    app.error = String(e);
  } finally {
    app.loading = false;
  }
}

let saveTimer: ReturnType<typeof setTimeout> | undefined;

/** שומרת את העדפות התצוגה בשרת, שנייה אחרי השינוי האחרון. */
export function persistPrefs(): void {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    api.savePrefs({ columns: app.columns, sort: app.sort, view: app.view, perCopy: app.perCopy, savedViews: app.savedViews,
      savedExports: app.savedExports })
      .catch(() => {});
  }, 1000);
}

/** טוענת העדפות שנשמרו; עמודה חדשה שלא הייתה בהעדפות נוספת בסוף כמוסתרת. */
function applyPrefs(p: Record<string, unknown>): void {
  const cols = (p.columns as ColumnPref[] | undefined)?.filter((c) => COLUMN_BY_KEY[c.key]);
  if (cols?.length) {
    const known = new Set(cols.map((c) => c.key));
    app.columns = [...cols, ...COLUMNS.filter((c) => !known.has(c.key)).map((c) => ({ key: c.key, visible: false, width: c.width }))];
  }
  if (Array.isArray(p.sort)) app.sort = p.sort as SortKey[];
  if (typeof p.view === 'string') app.view = p.view;
  if (typeof p.perCopy === 'boolean') app.perCopy = p.perCopy;
  if (Array.isArray(p.savedViews)) app.savedViews = p.savedViews as SavedView[];
  app.savedExports = Array.isArray(p.savedExports) ? (p.savedExports as SavedExport[]) : [];
}

/** כניסה לפרופיל: אסימון, הרשאות, העדפות, שפות, פרופילים ושורות. */
export async function enter(userId: number, pin?: string): Promise<void> {
  const { token } = await api.login(userId, pin);
  setToken(token);
  app.user = await api.me();
  const [prefs, users, languages, genres] = await Promise.all([api.prefs(), api.users(), api.languages(), api.genres()]);
  app.columns = defaultColumns();
  app.sort = [{ key: 'title', dir: 1 }];
  app.view = 'all';
  applyPrefs(prefs);
  app.users = users;
  app.languages = languages;
  app.genres = genres;
  app.screen = 'table';
  await reloadRows();
}

/** יציאה והחלפת פרופיל. */
export async function leave(): Promise<void> {
  await api.logout().catch(() => {});
  setToken(null);
  app.user = null;
  app.rows = [];
  app.screen = 'login';
}

/** האם לפרופיל הפעיל מותרת פעולה (לפי /api/me). */
export function can(action: string): boolean {
  return !!app.user?.can?.includes(action);
}

/** פותחת ספר בודד, ומקפיאה את סדר הטבלה הנוכחי לציר הדפדוף "טבלה". */
export function openBook(id: number): void {
  const seen = new Set<number>();
  app.frozenOrder = table.rows.map((r) => r.id).filter((x) => (seen.has(x) ? false : (seen.add(x), true)));
  app.bookId = id;
  app.screen = 'book';
}

/** חזרה מספר בודד לטבלה, לאותה שורה. */
export function backToTable(): void {
  app.returnTo = app.bookId;
  app.screen = 'table';
}

/** שומרת את מצב הטבלה הנוכחי כתצוגה בשם (מחליפה תצוגה קיימת באותו שם). */
export function saveView(name: string): void {
  const v: SavedView = { name, columns: $state.snapshot(app.columns), sort: $state.snapshot(app.sort),
    filters: $state.snapshot(app.filters), view: app.view, perCopy: app.perCopy };
  app.savedViews = [...app.savedViews.filter((x) => x.name !== name), v];
  persistPrefs();
}

/** מחילה תצוגה שמורה. */
export function applyView(v: SavedView): void {
  app.columns = structuredClone(v.columns);
  app.sort = structuredClone(v.sort);
  app.filters = structuredClone(v.filters);
  app.view = v.view;
  app.perCopy = v.perCopy;
  persistPrefs();
}


/** טוענת מחדש את רשימת הז'אנרים (אחרי יצירה, שינוי שם, מיזוג וכו'). */
export async function reloadGenres(): Promise<void> {
  app.genres = await api.genres();
}

/**
 * הנתיב המלא של ז'אנר בעץ, למשל "ספרות יפה › מתח ובלש".
 * @param id מזהה הז'אנר
 */
export function genrePath(id: number): string {
  const byId = new Map(app.genres.map((g) => [g.id, g]));
  const parts: string[] = [];
  for (let g = byId.get(id); g && parts.length < 10; g = g.parent_id != null ? byId.get(g.parent_id) : undefined) parts.unshift(g.name);
  return parts.join(' › ');
}

/** סוגי פריטים ב"לאישור" שמחכים להחלטה (עטיפות שממתינות להורדה – לא; טיוטות סריקה – במסך "סריקה"). */
export function countReview(items: { kind: string }[]): number {
  return items.filter((i) => i.kind !== 'cover_pending' && i.kind !== 'book_draft').length;
}

/** מעדכנת את מונה הטיוטות שמחכות להחלטה (שגיאה לא מפריעה). */
export async function refreshDraftBadge(): Promise<void> {
  try {
    app.draftCount = (await api.drafts()).filter((d) => ['ready', 'not_found', 'exists'].includes(d.status)).length;
  } catch { /* לא קריטי */ }
}
