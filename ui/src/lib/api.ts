/**
 * api.ts – כל הפניות לשרת המקומי.
 *
 * request() מוסיפה את אסימון הכניסה לכל בקשה, ממירה JSON, ובשגיאה זורקת
 * ApiError עם ההודעה מהשרת (בעברית) ועם הפרטים (למשל רשימת מועמדים
 * כשהשם עמום). כל שאר הפונקציות הן עטיפות דקות לנקודות הקצה ב-api/*.py.
 */
import type {
  ApiKeyInfo, ApiKeysReply, BookDetail, BookRow, EntityListItem, EntityName, EntityPage, GenreRow, Language, PersonInput, Profile, ReadingStatsReply, ReceiptRow, ReviewItem, Suggestion, AiSettings, CoverCandidate, Draft, ImportJobRow, ImportPreview, LookupResult, LookupSettings, CopyRow, PageCompare, PageResult,
} from './types';

/** תשובה של פעולה על שמות ישות: המזהה ורשימת השמות המעודכנת. */
type NamesReply = { code: string; names: EntityName[] };

let token: string | null = null;

/** שגיאה מהשרת: status (401/403/404/409/400) ו-detail כפי שהשרת החזיר. */
export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === 'string' ? detail : JSON.stringify(detail));
  }
}

/** קובעת את האסימון שיישלח בכל בקשה (null = יציאה). */
export function setToken(t: string | null): void {
  token = t;
}

/**
 * שולחת בקשה ל-API ומחזירה את גוף התשובה כ-JSON.
 * @param method GET / POST / PUT / PATCH / DELETE
 * @param path נתיב שמתחיל ב-/api
 * @param body גוף הבקשה (יומר ל-JSON), אופציונלי
 * @throws ApiError כשהתשובה אינה 2xx
 */
export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers['Authorization'] = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? res.statusText);
  return data as T;
}

/**
 * מושכת קובץ (למשל קבלה) עם האסימון ומחזירה כתובת blob: להצגה בתוך האפליקציה.
 * הקורא אחראי לשחרר אותה ב-URL.revokeObjectURL כשהתצוגה נסגרת.
 * @throws ApiError כשהתשובה אינה 2xx (למשל 403 לקבלה פרטית)
 */
export async function fetchBlobUrl(path: string): Promise<string> {
  const res = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => null))?.detail ?? res.statusText);
  return URL.createObjectURL(await res.blob());
}

/** קוראת קובץ מקומי (מבחירת קובץ או גרירה) ל-base64, לשליחה בהעלאת קבלה. */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(',', 2)[1] ?? '');
    r.onerror = () => reject(r.error);
    r.readAsDataURL(file);
  });
}

export const api = {
  /** הפרופילים למסך הכניסה. */
  profiles: () => request<Profile[]>('GET', '/api/profiles'),
  /** כניסה לפרופיל; מחזירה אסימון ואת הפרופיל. */
  login: (user_id: number, pin?: string) =>
    request<{ token: string; user: Profile }>('POST', '/api/login', { user_id, pin }),
  /** יציאה (החלפת פרופיל). */
  logout: () => request('POST', '/api/logout'),
  /** הפרופיל הפעיל וההרשאות שלו. */
  me: () => request<Profile>('GET', '/api/me'),
  /** כל הפרופילים (גם מושבתים) – לשמות הבעלים ולתצוגה "לפי בעלים". */
  users: () => request<Profile[]>('GET', '/api/users'),
  /** כל הספרים כשורות טבלה. */
  books: () => request<BookRow[]>('GET', '/api/books'),
  /** ספר בודד עם כל הפרטים. */
  book: (id: number) => request<BookDetail>('GET', `/api/books/${id}`),
  /** עריכת ספר; מחזירה את הספר המעודכן. */
  patchBook: (id: number, patch: Record<string, unknown>) => request<BookDetail>('PATCH', `/api/books/${id}`, patch),
  /** סטטוס / דירוג / הערות / משאלה של הפרופיל. */
  personal: (id: number, patch: Record<string, unknown>) => request('PUT', `/api/books/${id}/personal`, patch),
  /** קריאה חדשה. */
  addReading: (id: number, r: { start_date: string | null; finish_date?: string | null }) =>
    request<{ id: number }>('POST', `/api/books/${id}/readings`, r),
  /** עדכון קריאה. */
  patchReading: (rid: number, patch: Record<string, unknown>) => request('PATCH', `/api/readings/${rid}`, patch),
  /** מחיקת קריאה. */
  deleteReading: (rid: number) => request('DELETE', `/api/readings/${rid}`),
  /** קביעת בעלי עותק (ריק = משותף). */
  setOwners: (copyId: number, user_ids: number[]) => request('PUT', `/api/copies/${copyId}/owners`, { user_ids }),
  /** השלמה אוטומטית לישויות. */
  suggest: (kind: string, q: string) =>
    request<Suggestion[]>('GET', `/api/entities/${kind}?q=${encodeURIComponent(q)}&limit=8`),
  /** העדפות התצוגה של הפרופיל. */
  prefs: () => request<Record<string, unknown>>('GET', '/api/prefs'),
  /** שמירת העדפות התצוגה. */
  savePrefs: (p: Record<string, unknown>) => request('PUT', '/api/prefs', p),
  /** השפות. */
  languages: () => request<Language[]>('GET', '/api/languages'),
  /** התור "לאישור". */
  review: () => request<ReviewItem[]>('GET', '/api/review'),
  /** פתרון פריט בתור. */
  resolve: (id: number, action: { use?: string; create?: boolean; skip?: boolean; use_genre?: number; action?: string }) =>
    request<{ ok: boolean; code: string | null; pending: number }>('POST', `/api/review/${id}/resolve`, action),
  /** ישות חדשה לכל שם שלא נמצא. */
  createAll: () => request<{ created: number; pending: number }>('POST', '/api/review/create-all', {}),

  // ---------------------------------------------------------------- הוספת ספר
  /**
   * ספר חדש. on_duplicate: "error" (ברירת מחדל – 409 עם הספר הקיים),
   * "open" (לא יוצר, מחזיר את הקיים) או "copy" (עותק נוסף לספר הקיים).
   */
  createBook: (data: Record<string, unknown> & { authors?: PersonInput[]; on_duplicate?: string }) =>
    request<{ id: number; code: string; outcome: string }>('POST', '/api/books', data),
  /** מחיקת ספר (מנהל). */
  deleteBook: (id: number) => request('DELETE', `/api/books/${id}`),

  // ---------------------------------------------------------------- ז'אנרים
  /** כל הז'אנרים (שטוח; העץ נבנה לפי parent_id). */
  genres: () => request<GenreRow[]>('GET', '/api/genres'),
  /** ז'אנר חדש. */
  createGenre: (name: string, parent_id: number | null) =>
    request<{ id: number; code: string }>('POST', '/api/genres', { name, parent_id }),
  /** שינוי שם / צבע / אב (מנהל). */
  patchGenre: (id: number, patch: { name?: string; color?: string | null; parent_id?: number | null }) =>
    request('PATCH', `/api/genres/${id}`, patch),
  /** מיזוג ז'אנר לתוך אחר (מנהל). */
  mergeGenres: (source: number, target: number) => request('POST', '/api/genres/merge', { source, target }),
  /** מחיקת ז'אנר בלי ספרים (מנהל). */
  deleteGenre: (id: number) => request('DELETE', `/api/genres/${id}`),

  // ---------------------------------------------------------------- ישויות
  /** רשימה למסך הניהול, עם סינון ודפדוף. */
  entityList: (kind: string, q: string, offset = 0) =>
    request<{ total: number; items: EntityListItem[] }>(
      'GET', `/api/entity-list/${kind}?q=${encodeURIComponent(q)}&offset=${offset}&limit=200`),
  /** דף ישות. */
  entity: (kind: string, code: string) => request<EntityPage>('GET', `/api/entities/${kind}/${code}`),
  /** ישות חדשה. */
  createEntity: (kind: string, name: string) => request<NamesReply>('POST', `/api/entities/${kind}`, { name }),
  /** שם נוסף לישות. */
  addName: (kind: string, code: string, name: string) =>
    request<NamesReply>('POST', `/api/entities/${kind}/${code}/names`, { name }),
  /** תיקון כתיב של שם ו/או הפיכתו לראשי. */
  editName: (kind: string, code: string, id: number, patch: { name?: string; primary?: boolean }) =>
    request<NamesReply>('PATCH', `/api/entities/${kind}/${code}/names/${id}`, patch),
  /** מחיקת שם נוסף. */
  deleteName: (kind: string, code: string, id: number) =>
    request<NamesReply>('DELETE', `/api/entities/${kind}/${code}/names/${id}`),
  /** פיצול: השמות שנבחרו עוברים לישות חדשה (מנהל). */
  splitEntity: (kind: string, code: string, name_ids: number[]) =>
    request<NamesReply>('POST', `/api/entities/${kind}/${code}/split`, { name_ids }),
  /** מיזוג source לתוך target (מנהל). */
  mergeEntities: (kind: string, source: string, target: string) =>
    request<NamesReply>('POST', `/api/entities/${kind}/merge`, { source, target }),
  /** מחיקת ישות בלי ספרים (מנהל). */
  deleteEntity: (kind: string, code: string) => request('DELETE', `/api/entities/${kind}/${code}`),

  // ---------------------------------------------------------------- קבלות
  /** הקבלות הגלויות לפרופיל (unlinked = רק שלא קושרו). */
  receipts: (unlinked = false) => request<ReceiptRow[]>('GET', `/api/receipts${unlinked ? '?unlinked=1' : ''}`),
  /** העלאת קבלה; data = תוכן הקובץ ב-base64. */
  uploadReceipt: (r: { filename: string; data: string; receipt_date?: string | null; store?: string | null;
    total?: number | null; currency?: string; notes?: string | null; shared?: boolean }) =>
    request<ReceiptRow>('POST', '/api/receipts', r),
  /** עדכון פרטי קבלה. */
  patchReceipt: (id: number, patch: Record<string, unknown>) => request<ReceiptRow>('PATCH', `/api/receipts/${id}`, patch),
  /** מחיקת קבלה והקובץ שלה. */
  deleteReceipt: (id: number) => request('DELETE', `/api/receipts/${id}`),
  /** קישור קבלה לעותק עם סכום. */
  linkReceipt: (id: number, copy_id: number, amount: number | null) =>
    request<ReceiptRow>('POST', `/api/receipts/${id}/links`, { copy_id, amount }),
  /** ביטול קישור. */
  unlinkReceipt: (id: number, copy_id: number) => request<ReceiptRow>('DELETE', `/api/receipts/${id}/links/${copy_id}`),
  /** הקבלות של עותק. */
  copyReceipts: (copy_id: number) => request<ReceiptRow[]>('GET', `/api/copies/${copy_id}/receipts`),

  // ---------------------------------------------------------------- סטטיסטיקה
  /** סטטיסטיקות קריאה: סיכום לפרופילים ופירוט לפרופיל (ברירת מחדל: הפעיל). */
  readingStats: (profileId?: number) =>
    request<ReadingStatsReply>('GET', `/api/reading-stats${profileId ? `?profile_id=${profileId}` : ''}`),

  // ---------------------------------------------------------------- מפתחות API
  /** המפתחות המוכרים ומצבם (בלי הערכים). */
  keys: () => request<ApiKeysReply>('GET', '/api/keys'),
  /** שמירה / החלפה של מפתח במנהל האישורים של Windows (מנהל). */
  keySet: (name: string, value: string) =>
    request<ApiKeyInfo & { saved_in: 'keychain' | 'memory' }>('PUT', `/api/keys/${name}`, { value }),
  /** מחיקת מפתח ממנהל האישורים (מנהל). */
  keyDelete: (name: string) => request<ApiKeyInfo>('DELETE', `/api/keys/${name}`),
  /** בדיקת חיבור – עם value (לפני שמירה) או עם המפתח השמור. */
  keyTest: (name: string, value?: string) =>
    request<{ ok: boolean; message: string }>('POST', `/api/keys/${name}/test`, value ? { value } : {}),
  /** העברת המפתחות מ-secrets.env למנהל האישורים (וריקון הערכים בקובץ). */
  keysImportFile: (clear = true) =>
    request<{ imported: string[]; skipped: string[]; saved_in: string; cleared: boolean; file: string | null }>(
      'POST', '/api/keys/import-file', { clear }),

  // ---------------------------------------------------------------- ייצוא
  /** העמודות שאפשר לייצא (מחירים רק לפרופיל מורשה). */
  exportColumns: () => request<{ key: string; label: string; personal: boolean; kind: string }[]>('GET', '/api/export/columns'),
  /** ייצוא ששומר את הקובץ בתיקיית ההורדות במחשב (לחלון האפליקציה). */
  exportToDownloads: (config: unknown) =>
    request<{ path: string; filename: string; rows: number }>('POST', '/api/export?save=1', config),

  // ---------------------------------------------------------------- סריקה וטיוטות (שלב 5)
  /** ברקוד מהסורק → טיוטה חדשה. */
  scan: (code: string, owners?: number[] | null) => request<Draft>('POST', '/api/scan', { code, owners }),
  /** הטיוטות הפתוחות (אפשר רק של ייבוא אחד). */
  drafts: (jobId?: number) => request<Draft[]>('GET', `/api/drafts${jobId ? `?job_id=${jobId}` : ''}`),
  /** יצירת ספר מטיוטה; edits – שדות מתוקנים, cover_url, as_copy. */
  approveDraft: (id: number, edits: Record<string, unknown> = {}) =>
    request<{ book_id: number; code: string; outcome: string }>('POST', `/api/drafts/${id}/approve`, { edits }),
  /** דילוג על טיוטה. */
  skipDraft: (id: number) => request('POST', `/api/drafts/${id}/skip`, {}),
  /** חיפוש חוזר (force_ai – גם AI). */
  retryDraft: (id: number, force_ai = false) => request<Draft>('POST', `/api/drafts/${id}/retry`, { force_ai }),
  /** אישור גורף של כל הטיוטות בביטחון גבוה. */
  approveHigh: (job_id?: number) => request<{ approved: number }>('POST', '/api/drafts/approve-high', { job_id }),

  // ---------------------------------------------------------------- ייבוא ברקודים
  importPreview: (filename: string, data: string) => request<ImportPreview>('POST', '/api/imports/preview', { filename, data }),
  importStart: (body: { filename: string; data: string; owners: number[] | null; duplicates: string; existing: string; free_only: boolean; use_ai: boolean }) =>
    request<ImportJobRow>('POST', '/api/imports', body),
  imports: () => request<ImportJobRow[]>('GET', '/api/imports'),
  importAction: (id: number, action: 'pause' | 'resume') => request<ImportJobRow>('POST', `/api/imports/${id}/${action}`, {}),

  // ---------------------------------------------------------------- ספקים ו-AI
  lookupSettings: () => request<LookupSettings>('GET', '/api/lookup/settings'),
  putLookupSettings: (patch: { ai_enabled?: boolean; model?: string; cap_usd?: number; max_searches?: number; scan_use_ai?: boolean }) =>
    request<LookupSettings>('PUT', '/api/lookup/settings', patch),
  /** חיפוש פרטים לספר קיים (ספקים, ו-AI אם use_ai). */
  bookLookup: (id: number, use_ai = false) => request<LookupResult>('POST', `/api/books/${id}/lookup`, { use_ai }),
  /** גלריית עטיפות. */
  coverCandidates: (id: number) => request<CoverCandidate[]>('GET', `/api/books/${id}/cover-candidates`),
  /** קביעת עטיפה: מכתובת / מקובץ (base64) / מעטיפה שמורה. */
  setCover: (id: number, body: { url?: string; source?: string; data?: string; cover_id?: number }) =>
    request<{ cover_id: number }>('POST', `/api/books/${id}/cover`, body),

  // ---------------------------------------------------------------- צילום עמוד
  /** קריאת עמוד לספר קיים (AI) + השוואה; לא שומר בספר. */
  pageScanBook: (id: number, images: string[], copy_id: number | null = null) =>
    request<PageCompare & { result: PageResult; cost_usd: number }>('POST', `/api/books/${id}/page-scan`, { images, copy_id }),
  /** השוואה מחדש לעותק אחר (בלי קריאה נוספת). */
  pageCompare: (id: number, result: PageResult, copy_id: number) =>
    request<PageCompare>('POST', `/api/books/${id}/page-scan/compare`, { result, copy_id }),
  /** שמירת השדות שאושרו. */
  pageApply: (id: number, values: Record<string, unknown>, copy_id: number | null, evidence: Record<string, string>) =>
    request<{ applied: string[]; copy_id: number | null; book: BookDetail }>('POST', `/api/books/${id}/page-scan/apply`, { values, copy_id, evidence }),
  /** קריאת עמוד לטיוטה פתוחה. */
  pageScanDraft: (id: number, images: string[]) => request<Draft>('POST', `/api/drafts/${id}/page-scan`, { images }),
  /** ספר חדש מצילום עמוד (טיוטה). */
  pageNewDraft: (images: string[], owners: number[] | null) =>
    request<Draft>('POST', '/api/page-scan/new-draft', { images, owners }),
  /** עריכת פרטי עותק (הדפסה, שנת הדפסה...). */
  patchCopy: (id: number, patch: Record<string, unknown>) => request<CopyRow>('PATCH', `/api/copies/${id}`, patch),
};

/**
 * ייצוא כהורדה רגילה בדפדפן: מושך את הקובץ עם האסימון ומפעיל הורדה בשם
 * שהשרת קבע (Unicode). מחזיר את שם הקובץ ומספר השורות.
 */
export async function downloadExport(config: unknown): Promise<{ filename: string; rows: number }> {
  const res = await fetch('/api/export', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(config),
  });
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => null))?.detail ?? res.statusText);
  const filename = decodeURIComponent(res.headers.get('X-Export-Filename') ?? 'export');
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
  return { filename, rows: Number(res.headers.get('X-Export-Rows') ?? 0) };
}

const KIND_HE: Record<string, string> = { author: 'הסופר', translator: 'המתרגם', editor: 'העורך', publisher: 'ההוצאה' };

/**
 * הופכת שגיאה מהשרת להודעה קריאה בעברית: שם עמום, מזהה שמתנגש בספר אחר,
 * כפילות, או ההודעה שהשרת שלח.
 * @param e השגיאה שנתפסה
 */
export function explain(e: unknown): string {
  if (!(e instanceof ApiError)) return String(e);
  const d = e.detail as Record<string, unknown> | string;
  if (typeof d === 'string') return d;
  if (d?.error === 'ambiguous') {
    return `${KIND_HE[String(d.kind)] ?? ''} "${d.name}" תואם ל-${(d.candidates as unknown[]).length} רשומות שונות – בחרו את הנכון מתוך ההשלמה האוטומטית.`;
  }
  if (d?.error === 'key_conflict') return `הברקוד / ISBN / המהדורה כבר שייכים לספר ${d.other}.`;
  if (d?.error === 'duplicate') return 'הספר כבר קיים בקטלוג.';
  return e.message;
}
