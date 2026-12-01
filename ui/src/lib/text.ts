/**
 * text.ts – נרמול טקסט לחיפוש ולמיון בממשק.
 *
 * normalize() מקבילה ל-core/normalize.normalize_name בצד השרת: בלי ניקוד
 * וסימנים דיאקריטיים, אותיות סופיות כרגילות, בלי פיסוק, אותיות קטנות.
 * כך חיפוש "גרישם" מוצא גם "גְּרִישַׁם", ו-"ג'ון" מוצא גם "ג׳ון".
 */

const FINALS: Record<string, string> = { 'ך': 'כ', 'ם': 'מ', 'ן': 'נ', 'ף': 'פ', 'ץ': 'צ' };

/** מחזירה צורה מנורמלת של מחרוזת לחיפוש. */
export function normalize(s: string | null | undefined): string {
  if (!s) return '';
  return s
    .normalize('NFKD')
    .replace(/[̀-֑ͯ-ׇ]/g, '')
    .replace(/[ךםןףץ]/g, (c) => FINALS[c])
    .toLowerCase()
    .replace(/["'`׳״.,\-־–—:;!?()[\]{}/\\|]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

const collator = new Intl.Collator('he', { numeric: true, sensitivity: 'base' });

/**
 * משווה שני ערכים למיון: מספרים לפי גודל, מחרוזות לפי סדר עברי.
 * ערך ריק (null / '') תמיד בסוף, בלי קשר לכיוון המיון.
 */
export function compareValues(a: unknown, b: unknown, dir: 1 | -1): number {
  const ea = a == null || a === '';
  const eb = b == null || b === '';
  if (ea || eb) return ea === eb ? 0 : ea ? 1 : -1;
  if (typeof a === 'number' && typeof b === 'number') return (a - b) * dir;
  return collator.compare(String(a), String(b)) * dir;
}
