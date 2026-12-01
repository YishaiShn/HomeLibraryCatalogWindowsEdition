<!--
  BookView.svelte – תצוגת ספר בודד (תוכנית האב, סעיף 6.1, תצוגה 2).

  שלושה צירי דפדוף, כל אחד עם זוג חיצים, אייקון ומונה "X מתוך Y":
    טבלה  – הסדר שהיה בטבלה ברגע הכניסה (מוקפא; כולל מיון וסינון).  ←/→
    הוצאה – ספרי אותה הוצאה לפי שם כותר.                              Shift+←/→
    סופר  – ספרי אותו סופר לפי שנה ואז שם (בוחרים סופר אם יש כמה).   Alt+←/→
  בכיוון מימין לשמאל "הבא" הוא שמאלה (←). הדפדוף לא מחזורי: בקצה הציר החץ
  אפור. ריחוף על חץ מראה את שם הספר הבא ואת קיצור המקלדת. חיצים גדולים
  שקופים לצדי העטיפה מדפדפים בציר הטבלה. Esc חוזר לטבלה, לאותה שורה.

  בדף: עטיפה, פרטי הספר (עם מצב עריכה: שדות, מזהים, שפה, אנשים עם השלמה
  אוטומטית, הוצאה וז'אנרים), הנתונים האישיים של
  הפרופיל (סטטוס, דירוג, הערות, משאלה), כל הקריאות שלו עם ימי קריאה
  ומהירות, והעותקים עם הבעלים והקבלות (צפייה, ביטול קישור, והעלאת קבלה
  חדשה שמקושרת ישר לעותק).
-->
<script lang="ts">
  import { api, explain, fileToBase64 } from '../lib/api';
  import { STATUSES, dmy, peopleText, stars } from '../lib/columns';
  import { app, backToTable, can, ctx, reloadGenres, reloadRows } from '../lib/state.svelte';
  import type { BookDetail, PersonInput, PersonRef, ReceiptRow } from '../lib/types';
  import ReceiptViewer from './ReceiptViewer.svelte';
  import BookLookup from './BookLookup.svelte';
  import PageScan from './PageScan.svelte';
  import CoverGallery from './CoverGallery.svelte';
  import EntityPicker from './EntityPicker.svelte';
  import GenrePicker from './GenrePicker.svelte';

  type Axis = 'table' | 'publisher' | 'author';

  let book: BookDetail | null = $state(null);
  let error = $state('');
  let authorCode: string | null = $state(null);
  let editMode = $state(false);
  let draft: Record<string, string> = $state({});
  /** טיוטת האנשים, ההוצאה והז'אנרים במצב עריכה. */
  let people: { authors: PersonInput[]; translators: PersonInput[]; editors: PersonInput[]; publisher: PersonInput[]; genres: string[] } =
    $state({ authors: [], translators: [], editors: [], publisher: [], genres: [] });
  /** הערך המקורי (JSON) של כל רשימה – כדי לשלוח רק מה שהשתנה. */
  let original: Record<string, string> = {};
  /** הקבלות של כל עותק (לפי מזהה עותק), רק אלה שהפרופיל רשאי לראות. */
  let receiptsByCopy: Record<number, ReceiptRow[]> = $state({});
  let viewing: ReceiptRow | null = $state(null);
  /** חלונות שלב 5: גלריית עטיפות וחיפוש פרטים; coverVersion – לרענון התמונה אחרי החלפה. */
  let showCovers = $state(false);
  let showLookup = $state(false);
  let showPage = $state(false);
  let coverVersion = $state(0);
  let copiedIsbn = $state(false);

  /** פותחת את הקטלוג הישראלי (icl.org.il) ומעתיקה את ה-ISBN ללוח (אין להם API ציבורי). */
  async function openIcl(): Promise<void> {
    if (book?.isbn) {
      try { await navigator.clipboard.writeText(book.isbn); copiedIsbn = true; } catch { /* אין גישה ללוח */ }
    }
    window.open('https://www.icl.org.il/', '_blank', 'noopener');
  }

  const titles = $derived(new Map(app.rows.map((r) => [r.id, r.title])));

  // טעינת הספר בכל פעם שהספר הפתוח משתנה
  $effect(() => {
    const id = app.bookId;
    if (id == null) return;
    load(id);
  });

  /** טוענת את פרטי הספר; שומרת את הסופר שנבחר לציר אם הוא גם סופר של הספר החדש. */
  async function load(id: number): Promise<void> {
    error = '';
    try {
      const b = await api.book(id);
      if (app.bookId !== id) return;
      book = b;
      loadReceipts(b);
      if (!b.axes.authors.some((a) => a.code === authorCode)) authorCode = b.axes.authors[0]?.code ?? null;
      editMode = false;
    } catch (e) {
      error = String(e);
    }
  }

  /** טוענת את הקבלות של כל העותקים של הספר. */
  async function loadReceipts(b: BookDetail): Promise<void> {
    const entries = await Promise.all(b.copy_list.map(async (c) => [c.id, await api.copyReceipts(c.id).catch(() => [])] as const));
    if (app.bookId === b.id) receiptsByCopy = Object.fromEntries(entries);
  }

  /** מעלה קבלה ומקשרת אותה לעותק; תאריך ומחיר הרכישה יתמלאו אם ריקים. */
  async function attachReceipt(copyId: number, input: HTMLInputElement): Promise<void> {
    const file = input.files?.[0];
    input.value = '';
    if (!file || !book) return;
    try {
      const r = await api.uploadReceipt({ filename: file.name, data: await fileToBase64(file) });
      const amount = prompt('כמה שולם עבור העותק הזה? (ריק = לא ידוע)', '');
      await api.linkReceipt(r.id, copyId, amount && amount.trim() ? Number(amount) : null);
      await load(book.id);
      reloadRows();
    } catch (e) {
      error = explain(e);
    }
  }

  /** רשימת הספרים בציר, לפי הסדר שלו. */
  function axisIds(axis: Axis): number[] {
    if (axis === 'table') return app.frozenOrder;
    if (!book) return [];
    if (axis === 'publisher') return book.axes.publisher;
    return book.axes.authors.find((a) => a.code === authorCode)?.ids ?? [];
  }

  /** מיקום הספר הנוכחי בציר: index (0..) ו-total; index = -1 אם הספר לא בציר. */
  function position(axis: Axis): { index: number; total: number } {
    const ids = axisIds(axis);
    return { index: app.bookId == null ? -1 : ids.indexOf(app.bookId), total: ids.length };
  }

  /** הספר ה"שכן" בציר (delta=+1 הבא, -1 הקודם), או null בקצה. */
  function neighbor(axis: Axis, delta: number): number | null {
    const ids = axisIds(axis);
    const { index } = position(axis);
    if (index < 0) return null;
    return ids[index + delta] ?? null;
  }

  /** מדפדפת בציר. */
  function go(axis: Axis, delta: number): void {
    const next = neighbor(axis, delta);
    if (next != null) app.bookId = next;
  }

  const SHORTCUT: Record<Axis, string> = { table: '', publisher: 'Shift+', author: 'Alt+' };

  /** טקסט הרמז לחץ: שם הספר שאליו יעבור, וקיצור המקלדת. */
  function arrowTip(axis: Axis, delta: number): string {
    const n = neighbor(axis, delta);
    const key = `${SHORTCUT[axis]}${delta > 0 ? '←' : '→'}`;
    return n == null ? `סוף הציר (${key})` : `${titles.get(n) ?? ''} (${key})`;
  }

  /** קיצורי מקלדת: ← הבא, → הקודם; Shift = הוצאה, Alt = סופר; Esc = חזרה לטבלה.
   (ב-Windows Alt+חץ הוא גם "אחורה" בדפדפן – main.ts חוסם את זה בכל החלון.) */
  function onKey(e: KeyboardEvent): void {
    const tag = (e.target as HTMLElement).tagName;
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return;
    if (showCovers || showLookup || showPage || viewing) return; // חלון פתוח – Esc ומקשי החיצים שייכים לו
    if (e.key === 'Escape') { backToTable(); return; }
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault();
    const axis: Axis = e.shiftKey ? 'publisher' : e.altKey ? 'author' : 'table';
    go(axis, e.key === 'ArrowLeft' ? 1 : -1);
  }

  /** שומרת שינוי בנתונים האישיים ומרעננת. */
  async function savePersonal(patch: Record<string, unknown>): Promise<void> {
    if (!book) return;
    await api.personal(book.id, patch);
    await load(book.id);
    reloadRows();
  }

  /** ממירה אדם מהספר לפריט בבוחר: הישות והשם ששימש בספר (ותפקיד לעורך). */
  function asInput(p: PersonRef): PersonInput {
    return p.role ? { code: p.code, name: p.name, role: p.role } : { code: p.code, name: p.name };
  }

  /** נכנסת למצב עריכה: שדות פשוטים, מזהים, שפה, אנשים, הוצאה וז'אנרים. */
  function startEdit(): void {
    if (!book) return;
    const f = ['title', 'subtitle', 'original_title', 'year', 'pages', 'actual_pages', 'series', 'series_number',
      'format', 'danacode', 'summary', 'isbn', 'barcode', 'edition'] as const;
    draft = Object.fromEntries(f.map((k) => [k, book![k] == null ? '' : String(book![k])]));
    draft.language_code = book.language ?? '';
    draft.original_language_code = book.original_language ?? '';
    people = {
      authors: book.authors.map(asInput), translators: book.translators.map(asInput), editors: book.editors.map(asInput),
      publisher: book.publisher ? [{ code: book.publisher.code, name: book.publisher.name }] : [], genres: [...book.genres],
    };
    original = Object.fromEntries(Object.entries(people).map(([k, v]) => [k, JSON.stringify(v)]));
    editMode = true;
  }

  /** שומרת את מה שהשתנה בלבד. מספרים נשמרים כמספרים; שם עמום או מזהה כפול → הודעה ברורה. */
  async function saveEdit(): Promise<void> {
    if (!book) return;
    const numeric = new Set(['year', 'pages', 'actual_pages']);
    const current: Record<string, unknown> = { ...book, language_code: book.language, original_language_code: book.original_language };
    const patch: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(draft)) {
      const val = v.trim() === '' ? null : numeric.has(k) ? Number(v) : v.trim();
      if (val !== current[k]) patch[k] = val;
    }
    for (const k of ['authors', 'translators', 'editors', 'genres'] as const) {
      if (JSON.stringify(people[k]) !== original[k]) patch[k] = $state.snapshot(people[k]);
    }
    if (JSON.stringify(people.publisher) !== original.publisher) patch.publisher = people.publisher[0] ?? null;
    try {
      if (Object.keys(patch).length) book = await api.patchBook(book.id, patch);
      editMode = false;
      error = '';
      reloadRows();
      if ('genres' in patch) reloadGenres();
    } catch (e) {
      error = `השמירה נכשלה: ${explain(e)}`;
    }
  }

  /** מוחקת את הספר (מנהל), אחרי אישור, וחוזרת לטבלה. */
  async function deleteBook(): Promise<void> {
    if (!book || !confirm(`למחוק את "${book.title}" עם כל העותקים והקריאות שלו? אי אפשר לבטל.`)) return;
    try {
      await api.deleteBook(book.id);
      app.frozenOrder = app.frozenOrder.filter((x) => x !== book!.id);
      await reloadRows();
      app.screen = 'table';
    } catch (e) {
      error = explain(e);
    }
  }

  /** מוסיפה קריאה שמתחילה היום. */
  async function addReading(): Promise<void> {
    if (!book) return;
    await api.addReading(book.id, { start_date: new Date().toISOString().slice(0, 10) });
    await load(book.id);
    reloadRows();
  }

  /** מעדכנת תאריך בקריאה; סיום לפני התחלה → הודעת שגיאה. */
  async function setReadingDate(rid: number, field: 'start_date' | 'finish_date', value: string): Promise<void> {
    if (!book) return;
    try {
      await api.patchReading(rid, { [field]: value || null });
      await load(book.id);
      reloadRows();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
  }

  /** מוחקת קריאה. */
  async function deleteReading(rid: number): Promise<void> {
    if (!book || !confirm('למחוק את הקריאה?')) return;
    await api.deleteReading(rid);
    await load(book.id);
    reloadRows();
  }

  /** שומרת מספר הדפסה / שנת הדפסה של עותק (ריק = ניקוי). */
  async function saveCopy(copyId: number, field: 'printing_number' | 'print_year', value: string): Promise<void> {
    if (!book) return;
    try {
      await api.patchCopy(copyId, { [field]: value.trim() === '' ? null : Number(value) });
      error = '';
      await load(book.id);
    } catch (e) {
      error = explain(e);
    }
  }

  /** מסמנת / מבטלת בעלים של עותק (רשימה ריקה = משותף). */
  async function toggleOwner(copyId: number, owners: number[], userId: number): Promise<void> {
    if (!book) return;
    const next = owners.includes(userId) ? owners.filter((u) => u !== userId) : [...owners, userId];
    await api.setOwners(copyId, next);
    await load(book.id);
    reloadRows();
  }
</script>

<svelte:window onkeydown={onKey} />

{#if viewing}<ReceiptViewer receipt={viewing} onclose={() => (viewing = null)} />{/if}
{#if showCovers && book}<CoverGallery bookId={book.id} onclose={(changed) => { showCovers = false; if (changed && book) { coverVersion++; load(book.id); reloadRows(); } }} />{/if}
{#if showPage && book}<PageScan mode="book" {book} onclose={(changed) => { showPage = false; if (changed && book) { load(book.id); reloadRows(); } }} />{/if}
{#if showLookup && book}<BookLookup {book} onclose={(changed) => { showLookup = false; if (changed && book) { load(book.id); reloadRows(); } }} />{/if}

{#snippet axisNav(axis: Axis, icon: string, label: string)}
  {@const pos = position(axis)}
  <div class="axis" class:off={pos.total === 0}>
    <button onclick={() => go(axis, -1)} disabled={neighbor(axis, -1) == null} title={arrowTip(axis, -1)}>→</button>
    <span class="axis-label"><span class="icon">{icon}</span> {label}
      <span class="muted">{pos.index >= 0 ? `${pos.index + 1} מתוך ${pos.total}` : pos.total ? `— מתוך ${pos.total}` : '—'}</span></span>
    <button onclick={() => go(axis, 1)} disabled={neighbor(axis, 1) == null} title={arrowTip(axis, 1)}>←</button>
  </div>
{/snippet}

<div class="page">
  <div class="navbar">
    <button onclick={backToTable} title="חזרה לטבלה (Esc)">חזרה לטבלה</button>
    {@render axisNav('table', '☰', 'טבלה')}
    {@render axisNav('publisher', '🏛', book?.publisher?.name ?? 'הוצאה')}
    <div class="author-axis">
      {#if book && book.axes.authors.length > 1}
        <select bind:value={authorCode} title="לפי איזה סופר לדפדף">
          {#each book.axes.authors as a (a.code)}<option value={a.code}>{a.name}</option>{/each}
        </select>
      {/if}
      {@render axisNav('author', '✒', book?.axes.authors.find((a) => a.code === authorCode)?.name ?? 'סופר')}
    </div>
  </div>

  {#if error}<p class="err">{error}</p>{/if}

  {#if book}
    <div class="content">
      <div class="cover-col">
        <div class="cover">
          <button class="big prev" onclick={() => go('table', -1)} disabled={neighbor('table', -1) == null} title={arrowTip('table', -1)}>›</button>
          {#if book.has_cover}
            <img src={`/api/books/${book.id}/cover?v=${coverVersion}`} alt={book.title} />
          {:else}
            <div class="placeholder" dir={book.direction}>{book.title}</div>
          {/if}
          <button class="big next" onclick={() => go('table', 1)} disabled={neighbor('table', 1) == null} title={arrowTip('table', 1)}>‹</button>
        </div>
        <div class="muted code">{book.code}</div>
        {#if can('book.edit')}
          <div class="tools">
            <button onclick={() => (showCovers = true)}>עטיפה…</button>
            <button onclick={() => (showLookup = true)}>חיפוש פרטים…</button>
            <button onclick={() => (showPage = true)} title="צילום של עמוד הקרדיטים: מהדורה, הדפסה, שנה, ISBN, מתרגם – נקראים עם AI">צילום עמוד…</button>
            <button onclick={openIcl} title="אין לקטלוג הישראלי API ציבורי – הכפתור פותח את האתר ומעתיק את ה-ISBN">הקטלוג הישראלי ↗</button>
          </div>
          {#if copiedIsbn}<p class="muted small">ה-ISBN הועתק – הדביקו בחיפוש באתר.</p>{/if}
        {/if}
      </div>

      <div class="details">
        {#if editMode}
          <div class="form">
            {#each [['title', 'שם'], ['subtitle', 'כותר משנה'], ['original_title', 'שם מקורי'], ['year', 'שנה'], ['pages', 'עמודים'], ['actual_pages', 'עמודים בפועל'], ['series', 'סדרה'], ['series_number', "מס' בסדרה"], ['format', 'פורמט'], ['edition', 'מהדורה']] as [k, label] (k)}
              <label>{label}<input bind:value={draft[k]} /></label>
            {/each}
            <label class="wide">מחבר<EntityPicker kind="author" bind:value={people.authors} /></label>
            <label class="wide">תרגום<EntityPicker kind="translator" bind:value={people.translators} /></label>
            <label class="wide">עריכה<EntityPicker kind="editor" withRole bind:value={people.editors} /></label>
            <label>הוצאה<EntityPicker kind="publisher" single bind:value={people.publisher} /></label>
            <label>ז'אנר<GenrePicker bind:value={people.genres} /></label>
            <label>שפה<select bind:value={draft.language_code}><option value=""></option>{#each app.languages as l (l.code)}<option value={l.code}>{l.name_he}</option>{/each}</select></label>
            <label>שפת מקור<select bind:value={draft.original_language_code}><option value=""></option>{#each app.languages as l (l.code)}<option value={l.code}>{l.name_he}</option>{/each}</select></label>
            <label>ISBN<input class="ltr" bind:value={draft.isbn} /></label>
            <label>ברקוד<input class="ltr" bind:value={draft.barcode} /></label>
            <label>דאנאקוד<input class="ltr" bind:value={draft.danacode} /></label>
            <label class="wide">תקציר<textarea rows="5" bind:value={draft.summary}></textarea></label>
            <div class="actions">
              <button class="primary" onclick={saveEdit}>שמירה</button><button onclick={() => (editMode = false)}>ביטול</button>
              {#if can('book.delete')}<span class="spacer"></span><button class="danger" onclick={deleteBook}>מחיקת הספר</button>{/if}
            </div>
          </div>
        {:else}
          <h1 dir={book.direction}>{book.title}</h1>
          {#if book.subtitle}<h2 dir={book.direction}>{book.subtitle}</h2>{/if}
          {#if can('book.edit')}<button class="edit" onclick={startEdit}>עריכה</button>{/if}
          <dl>
            {#if book.authors.length}<dt>מחבר</dt><dd>{book.authors.map((a) => a.name).join(', ')}</dd>{/if}
            {#if book.translators.length}<dt>תרגום</dt><dd>{peopleText(book.translators)}</dd>{/if}
            {#if book.editors.length}<dt>עריכה</dt><dd>{book.editors.map((e) => `${e.name}${e.role && e.role !== 'עורך' ? ` (${e.role})` : ''}`).join(', ')}</dd>{/if}
            {#if book.publisher}<dt>הוצאה</dt><dd>{#if book.publisher.icon}<img class="picon" src={`/api/publisher-icons/${book.publisher.icon.split('/').pop()}`} alt="" />{/if}{book.publisher.name}</dd>{/if}
            {#if book.year}<dt>שנה</dt><dd>{book.year}</dd>{/if}
            {#if book.edition}<dt>מהדורה</dt><dd>{book.edition}</dd>{/if}
            {#if book.genres.length}<dt>ז'אנר</dt><dd>{#each book.genres as g}<span class="chip">{g}</span>{/each}</dd>{/if}
            {#if book.language}<dt>שפה</dt><dd>{ctx.languageName(book.language)}{#if book.original_language} (מקור: {ctx.languageName(book.original_language)}){/if}</dd>{/if}
            {#if book.pages || book.actual_pages}<dt>עמודים</dt><dd>{book.pages ?? '—'}{#if book.actual_pages} · בפועל {book.actual_pages}{/if}</dd>{/if}
            {#if book.series}<dt>סדרה</dt><dd>{book.series}{#if book.series_number} #{book.series_number}{/if}</dd>{/if}
            {#if book.isbn}<dt>ISBN</dt><dd class="ltr">{book.isbn}</dd>{/if}
            {#if book.barcode && book.barcode !== book.isbn}<dt>ברקוד</dt><dd class="ltr">{book.barcode}</dd>{/if}
            {#if book.danacode}<dt>דאנאקוד</dt><dd class="ltr">{book.danacode}</dd>{/if}
            {#if book.original_title}<dt>שם מקורי</dt><dd>{book.original_title}</dd>{/if}
          </dl>
          {#if book.summary}<p class="summary" dir={book.direction}>{book.summary}</p>{/if}
        {/if}

        <section>
          <h3>שלי – {app.user?.name}</h3>
          <div class="personal">
            <label>סטטוס
              <select value={book.status ?? ''} onchange={(e) => savePersonal({ status: (e.currentTarget as HTMLSelectElement).value || null })}>
                <option value=""></option>
                {#each STATUSES as s}<option value={s}>{s}</option>{/each}
              </select>
            </label>
            <span class="stars" title="דירוג">
              {#each [1, 2, 3, 4, 5] as n}
                <button class="star" class:on={(book.rating ?? 0) >= n} onclick={() => savePersonal({ rating: book!.rating === n ? null : n })}>★</button>
              {/each}
              <span class="muted">{stars(book.rating) ? book.rating : ''}</span>
            </span>
            <label class="wish"><input type="checkbox" checked={book.wishlist} onchange={(e) => savePersonal({ wishlist: (e.currentTarget as HTMLInputElement).checked })} /> ברשימת המשאלות</label>
          </div>
          <textarea rows="2" placeholder="הערות" value={book.notes ?? ''} onblur={(e) => { const v = (e.currentTarget as HTMLTextAreaElement).value; if (v !== (book!.notes ?? '')) savePersonal({ notes: v || null }); }}></textarea>
        </section>

        <section>
          <h3>קריאות <button onclick={addReading}>+ קריאה חדשה</button></h3>
          {#if !book.readings.length}<p class="muted">אין קריאות רשומות.</p>{/if}
          <table class="readings"><tbody>
            {#each book.readings as r (r.id)}
              <tr>
                <td>התחלה <input type="date" value={r.start_date ?? ''} onchange={(e) => setReadingDate(r.id, 'start_date', (e.currentTarget as HTMLInputElement).value)} /></td>
                <td>סיום <input type="date" value={r.finish_date ?? ''} onchange={(e) => setReadingDate(r.id, 'finish_date', (e.currentTarget as HTMLInputElement).value)} /></td>
                <td class:muted={r.in_progress} title={r.hint ?? ''}>{r.days != null ? `${r.days} ימים${r.in_progress ? ' (בקריאה)' : ''}` : '—'}</td>
                <td title={r.hint ?? ''}>{r.pages_per_day != null ? `${r.pages_per_day} עמ' ליום` : ''}</td>
                <td><button onclick={() => deleteReading(r.id)} title="מחיקת הקריאה">✕</button></td>
              </tr>
            {/each}
          </tbody></table>
        </section>

        <section>
          <h3>עותקים ({book.copy_list.length})</h3>
          {#each book.copy_list as c (c.id)}
            <div class="copy">
              <span class="ltr">{c.code}</span>
              <span class="printing" title="מספר ההדפסה ושנת ההדפסה של העותק הזה">הדפסה
                <input type="number" min="1" value={c.printing_number ?? ''} disabled={!can('copy.edit')}
                  onchange={(e) => saveCopy(c.id, 'printing_number', (e.currentTarget as HTMLInputElement).value)} />
                שנה
                <input type="number" min="1450" max="2100" value={c.print_year ?? ''} disabled={!can('copy.edit')}
                  onchange={(e) => saveCopy(c.id, 'print_year', (e.currentTarget as HTMLInputElement).value)} />
              </span>
              {#if c.purchase_date || c.purchase_price != null}<span class="muted">נקנה {dmy(c.purchase_date)} {c.purchase_price != null ? `₪${c.purchase_price}` : ''}</span>{/if}
              <span class="owners">שייך ל:
                {#each app.users.filter((u) => u.is_active !== false) as u (u.id)}
                  <label><input type="checkbox" checked={c.owners.includes(u.id)} disabled={!can('owner.change')} onchange={() => toggleOwner(c.id, c.owners, u.id)} /> {u.name}</label>
                {/each}
                {#if !c.owners.length}<span class="muted">(משותף)</span>{/if}
              </span>
              <span class="receipts">
                {#each receiptsByCopy[c.id] ?? [] as r (r.id)}
                  <button class="rc" onclick={() => (viewing = r)} title="צפייה בקבלה">🧾 {r.store ?? 'קבלה'} {r.receipt_date ? dmy(r.receipt_date) : ''}</button>
                {/each}
                {#if can('receipt.add') && can('copy.edit')}
                  <label class="rc add" title="העלאת קבלה לעותק הזה">+ קבלה<input type="file" accept=".pdf,.html,.htm,.png,.jpg,.jpeg,.webp,.gif,.heic"
                    onchange={(e) => attachReceipt(c.id, e.currentTarget as HTMLInputElement)} /></label>
                {/if}
              </span>
            </div>
          {/each}
        </section>
      </div>
    </div>
  {/if}
</div>

<style>
  .page { flex: 1; overflow: auto; padding: 12px 20px 40px; }
  .navbar { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; margin-bottom: 14px; }
  .axis { display: flex; align-items: center; gap: 6px; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 3px 6px; }
  .axis.off { opacity: .5; }
  .axis button { padding: 2px 10px; font-size: 16px; }
  .axis-label { font-size: 13px; min-width: 130px; text-align: center; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 260px; }
  .icon { opacity: .7; }
  .author-axis { display: flex; gap: 6px; align-items: center; }
  .err { color: var(--danger); }
  .content { display: flex; gap: 28px; align-items: flex-start; }
  .cover-col { flex: 0 0 300px; }
  .tools { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 8px; } .tools button { font-size: 12px; padding: 2px 8px; }
  .cover { position: relative; width: 300px; height: 440px; border-radius: 6px; overflow: hidden; background: var(--accent-weak);
    display: flex; align-items: center; justify-content: center; box-shadow: 0 4px 18px rgba(0,0,0,.12); }
  .cover img { width: 100%; height: 100%; object-fit: contain; background: var(--panel); }
  .placeholder { padding: 24px; font-size: 22px; font-weight: 600; text-align: center; color: var(--accent); }
  .big { position: absolute; top: 0; height: 100%; width: 56px; border: none; border-radius: 0; font-size: 46px;
    background: transparent; color: transparent; }
  .big:hover:not(:disabled) { background: rgba(0,0,0,.18); color: #fff; }
  .big.prev { right: 0; } .big.next { left: 0; }
  .code { margin-top: 6px; font-size: 12px; text-align: center; }
  .details { flex: 1; min-width: 0; max-width: 820px; }
  h1 { margin: 0 0 4px; font-size: 26px; } h2 { margin: 0 0 8px; font-weight: 400; font-size: 17px; color: var(--muted); }
  .edit { float: left; }
  dl { display: grid; grid-template-columns: 110px 1fr; gap: 6px 12px; margin: 14px 0; }
  dt { color: var(--muted); } dd { margin: 0; }
  .picon { width: 18px; height: 18px; object-fit: contain; vertical-align: middle; margin-inline-end: 6px; }
  .chip { display: inline-block; background: var(--accent-weak); border-radius: 10px; padding: 0 8px; margin-inline-end: 4px; font-size: 13px; }
  .summary { line-height: 1.6; white-space: pre-wrap; }
  section { border-top: 1px solid var(--line); margin-top: 16px; padding-top: 10px; }
  h3 { margin: 0 0 8px; font-size: 15px; display: flex; gap: 10px; align-items: center; }
  .personal { display: flex; gap: 18px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; }
  .stars .star { border: none; background: none; padding: 0 1px; font-size: 20px; color: var(--line); }
  .stars .star.on { color: #e0a100; }
  textarea { width: 100%; }
  .readings td { padding: 3px 8px 3px 0; }
  .printing { display: inline-flex; gap: 4px; align-items: center; color: var(--muted); font-size: 13px; }
  .printing input { width: 64px; }
  .copy { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; padding: 4px 0; }
  .receipts { display: flex; gap: 6px; align-items: center; }
  .rc { font-size: 12px; padding: 1px 8px; border-radius: 10px; }
  .rc.add { border: 1px dashed var(--line); cursor: pointer; color: var(--muted); } .rc.add input { display: none; }
  .owners { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .form { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 14px; }
  .form label { display: flex; flex-direction: column; font-size: 13px; color: var(--muted); }
  .form .wide { grid-column: 1 / -1; }
  .actions { grid-column: 1 / -1; display: flex; gap: 8px; }
  .actions .spacer { flex: 1; }
  .danger { color: var(--danger); border-color: var(--danger); }
</style>
