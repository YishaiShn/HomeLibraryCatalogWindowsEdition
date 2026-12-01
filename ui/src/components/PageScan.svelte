<!--
  PageScan.svelte – "צילום עמוד": קריאת עמוד הקרדיטים / השער עם AI והכנסת
  הנתונים למקום הנכון (core/page_scan, providers/vision).

  בחירת תמונות (עד 4): גרירה לחלון, בחירת קבצים, או הדבקה (Ctrl+V) – למשל
  צילום בטלפון שהגיע למחשב (Phone Link / OneDrive / מייל), או צילום מסך של
  סריקה (Win+Shift+S). לפני השליחה
  התמונה מוקטנת בדפדפן (צלע ארוכה עד 2000 פיקסלים, JPEG) כדי שההעלאה תהיה
  מהירה; HEIC שהדפדפן לא מצליח לפתוח נשלח כמו שהוא והשרת ממיר אותו.

  שלושה מצבים (mode):
    book  – ספר קיים: אחרי הקריאה – טבלת השוואה. לכל שדה: האם לשמור (שדה
            שריק עכשיו מסומן מראש), לאן הוא נכנס (ספר / עותק), הערך עכשיו,
            הערך שנקרא (אפשר לתקן), והטקסט כפי שהוא מודפס בעמוד – לבדיקה
            בעין. בספר עם כמה עותקים בוחרים לאיזה עותק שייכים פרטי ההדפסה.
            "שמירה" שומרת רק את מה שסומן.
    draft – טיוטה פתוחה: מה שנקרא נכנס לטיוטה, והחלון נסגר (הטיוטה מתעדכנת).
    new   – ספר חדש מצילום: נוצרת טיוטה (לפי ה-ISBN שבעמוד, או בלי קוד).

  כל קריאה עולה כסף ונספרת בתקרה החודשית; מעל הכפתור מוצגים ההוצאה החודש
  והתקרה.

  Props:
    mode, book (במצב book), draftId (במצב draft), owners (במצב new),
    onclose(changed) – changed=true אם משהו נשמר / נוצר.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api, explain } from '../lib/api';
  import { app } from '../lib/state.svelte';
  import type { AiSettings, BookDetail, PageCompare, PageResult } from '../lib/types';

  let { mode, book = undefined, draftId = undefined, owners = null, onclose }: {
    mode: 'book' | 'draft' | 'new'; book?: BookDetail; draftId?: number; owners?: number[] | null;
    onclose: (changed: boolean) => void;
  } = $props();

  const MAX = 4;
  const SIDE = 2000;
  const LIST = new Set(['authors', 'translators', 'editors']);
  const NUM = new Set(['year', 'printing_number', 'print_year']);

  let images: { url: string; data: string; name: string }[] = $state([]);
  let ai: AiSettings | null = $state(null);
  let busy = $state(false);
  let error = $state('');
  let dragging = $state(false);
  let result = $state<PageResult | null>(null);
  let cmp = $state<PageCompare | null>(null);
  let cost = $state(0);
  let edits: Record<string, string> = $state({});
  let use: Record<string, boolean> = $state({});
  let copyId: number | null = $state(null);
  let fileInput: HTMLInputElement | undefined = $state();

  onMount(async () => {
    try { ai = (await api.lookupSettings()).ai; } catch { /* לא חוסם */ }
  });

  /** ערך לתצוגה ולעריכה: רשימה מופרדת בפסיקים; עורך – "שם (תפקיד)". */
  function text(v: unknown): string {
    if (v == null) return '';
    if (Array.isArray(v)) {
      return v.map((x) => (x && typeof x === 'object'
        ? `${(x as { name: string }).name}${(x as { role?: string }).role && (x as { role?: string }).role !== 'עורך' ? ` (${(x as { role: string }).role})` : ''}`
        : String(x))).join(', ');
    }
    return String(v);
  }

  /** קורא קובץ כ-base64 (בלי הקידומת data:). */
  function readRaw(file: File): Promise<string> {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result).split(',', 2)[1] ?? '');
      r.onerror = () => reject(r.error);
      r.readAsDataURL(file);
    });
  }

  /** מקטינה תמונה בדפדפן ל-JPEG; אם הדפדפן לא מצליח לפתוח אותה – הקובץ המקורי. */
  async function shrink(file: File): Promise<{ url: string; data: string }> {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const i = new Image();
        i.onload = () => resolve(i);
        i.onerror = reject;
        i.src = url;
      });
      const scale = Math.min(1, SIDE / Math.max(img.naturalWidth, img.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(img.naturalWidth * scale);
      canvas.height = Math.round(img.naturalHeight * scale);
      canvas.getContext('2d')!.drawImage(img, 0, 0, canvas.width, canvas.height);
      const dataUrl = canvas.toDataURL('image/jpeg', 0.9);
      return { url: dataUrl, data: dataUrl.split(',', 2)[1] };
    } catch {
      return { url: '', data: await readRaw(file) };
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  /** מוסיפה קבצים (עד MAX). */
  async function add(files: FileList | File[] | null | undefined): Promise<void> {
    error = '';
    for (const f of Array.from(files ?? [])) {
      if (images.length >= MAX) { error = `עד ${MAX} תמונות`; break; }
      if (!f.type.startsWith('image/') && !/\.(heic|heif)$/i.test(f.name)) { error = `${f.name} אינו תמונה`; continue; }
      const { url, data } = await shrink(f);
      images = [...images, { url, data, name: f.name || 'הדבקה' }];
    }
  }

  /** הדבקה (Ctrl+V) של תמונה מהלוח. */
  function onPaste(e: ClipboardEvent): void {
    const files = Array.from(e.clipboardData?.files ?? []).filter((f) => f.type.startsWith('image/'));
    if (files.length) { e.preventDefault(); add(files); }
  }

  /** קריאה עם AI. */
  async function read(): Promise<void> {
    if (!images.length) return;
    busy = true; error = '';
    const data = images.map((i) => i.data);
    try {
      if (mode === 'book' && book) {
        const r = await api.pageScanBook(book.id, data);
        result = r.result; cost = r.cost_usd;
        setCompare(r);
        if (!r.rows.length) error = r.result.notes || 'לא נמצאו בעמוד נתונים – נסו תמונה חדה יותר של עמוד הקרדיטים';
      } else if (mode === 'draft' && draftId != null) {
        await api.pageScanDraft(draftId, data);
        onclose(true);
      } else {
        await api.pageNewDraft(data, owners);
        onclose(true);
      }
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }

  /** מציגה טבלת השוואה (גם אחרי החלפת עותק – בלי לאבד תיקונים שהמשתמש הקליד). */
  function setCompare(c: PageCompare): void {
    cmp = c;
    copyId = c.copy_id;
    for (const r of c.rows) {
      if (!(r.field in edits)) edits[r.field] = text(r.found);
      if (r.target === 'copy' || !(r.field in use)) use[r.field] = r.checked;
    }
  }

  /** החלפת העותק שאליו נכנסים פרטי ההדפסה. */
  async function changeCopy(id: number): Promise<void> {
    if (!book || !result) return;
    try { setCompare(await api.pageCompare(book.id, result, id)); } catch (e) { error = explain(e); }
  }

  /** הערך לשמירה מתוך מה שבתיבה. */
  function valueOf(field: string): unknown {
    const v = (edits[field] ?? '').trim();
    if (LIST.has(field)) return v ? v.split(',').map((x) => x.trim()).filter(Boolean) : [];
    if (NUM.has(field)) return v ? Number(v) : null;
    return v || null;
  }

  /** שמירת השדות שסומנו. */
  async function apply(): Promise<void> {
    if (!book || !cmp) return;
    const values: Record<string, unknown> = {};
    const evidence: Record<string, string> = {};
    for (const r of cmp.rows) {
      if (!use[r.field]) continue;
      values[r.field] = valueOf(r.field);
      if (r.evidence) evidence[r.field] = r.evidence;
    }
    if (!Object.keys(values).length) return onclose(false);
    busy = true; error = '';
    try {
      await api.pageApply(book.id, values, copyId, evidence);
      onclose(true);
    } catch (e) {
      error = `השמירה נכשלה: ${explain(e)}`;
    } finally {
      busy = false;
    }
  }

  const title = $derived(mode === 'book' ? `צילום עמוד – ${book?.title ?? ''}` : mode === 'draft' ? 'צילום עמוד לטיוטה' : 'ספר חדש מצילום עמוד');
  const checkedCount = $derived(cmp ? cmp.rows.filter((r) => use[r.field]).length : 0);
</script>

<svelte:window onpaste={onPaste} onkeydown={(e) => e.key === 'Escape' && !busy && onclose(false)} />

<div class="backdrop">
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="dialog" role="dialog" aria-modal="true" tabindex="-1" class:drag={dragging}
    ondragover={(e) => { e.preventDefault(); dragging = true; }} ondragleave={() => (dragging = false)}
    ondrop={(e) => { e.preventDefault(); dragging = false; add(e.dataTransfer?.files); }}>
    <header><h2>{title}</h2><span class="spacer"></span><button disabled={busy} onclick={() => onclose(false)}>סגירה</button></header>

    {#if !result}
      <p class="muted">צלמו את <b>עמוד הקרדיטים</b> (בדרך כלל מאחורי עמוד השער – שם מודפסים ©, ה-ISBN, המהדורה וההדפסה),
        ואם צריך גם את עמוד השער. גררו לכאן, בחרו קבצים, או הדביקו תמונה (Ctrl+V).</p>
      <div class="drop">
        {#each images as im, i (i)}
          <figure>
            {#if im.url}<img src={im.url} alt={im.name} />{:else}<div class="noprev">{im.name}</div>{/if}
            <button class="x" title="הסרה" onclick={() => (images = images.filter((_, j) => j !== i))}>✕</button>
          </figure>
        {/each}
        {#if images.length < MAX}
          <button class="pick" onclick={() => fileInput?.click()}>+ תמונה</button>
        {/if}
        <input bind:this={fileInput} type="file" accept="image/*,.heic,.heif" multiple hidden
          onchange={(e) => { add((e.currentTarget as HTMLInputElement).files); (e.currentTarget as HTMLInputElement).value = ''; }} />
      </div>
      {#if ai}
        {#if !ai.has_key}<p class="err">צריך מפתח Claude – מסך "מפתחות API".</p>
        {:else if !ai.enabled}<p class="err">ה-AI כבוי בהגדרות החיפוש.</p>
        {:else}<p class="muted small">קריאה עם {ai.model} · עולה כמה סנטים · הוצאו החודש {ai.spent_usd.toFixed(2)}$ מתוך {ai.cap_usd.toFixed(2)}$</p>{/if}
      {/if}
      <div class="actions">
        <button class="primary" disabled={busy || !images.length || (ai != null && !ai.enabled)} onclick={read}>
          {busy ? 'קורא…' : mode === 'book' ? 'קריאת העמוד' : mode === 'draft' ? 'קריאה והוספה לטיוטה' : 'קריאה ויצירת טיוטה'}
        </button>
      </div>
    {:else if cmp}
      <p class="muted small">
        {result.page_kind === 'copyright' ? 'עמוד קרדיטים' : result.page_kind === 'title' ? 'עמוד שער' : 'עמוד'}
        · ודאות {Math.round(result.confidence * 100)}% · עלות {cost.toFixed(3)}$
        {#if result.notes}<br /><span class="warn">{result.notes}</span>{/if}
      </p>
      {#if cmp.copies.length > 1 && cmp.rows.some((r) => r.target === 'copy')}
        <label class="copysel">פרטי ההדפסה שייכים לעותק
          <select value={copyId} onchange={(e) => changeCopy(Number((e.currentTarget as HTMLSelectElement).value))}>
            {#each cmp.copies as c (c.id)}
              <option value={c.id}>{c.code}{c.printing_number || c.print_year ? ` (הדפסה ${c.printing_number ?? '?'}, ${c.print_year ?? '?'})` : ''}</option>
            {/each}
          </select>
        </label>
      {/if}
      <table>
        <thead><tr><th></th><th>שדה</th><th>עכשיו</th><th>בעמוד</th><th>כפי שמודפס</th></tr></thead>
        <tbody>
          {#each cmp.rows as r (r.field)}
            <tr class:same={r.same}>
              <td><input type="checkbox" bind:checked={use[r.field]} disabled={r.same && text(r.found) === edits[r.field]} /></td>
              <th>{r.label}{#if r.target === 'copy'} <span class="tag">עותק</span>{/if}</th>
              <td class="cur">{text(r.current) || '—'}</td>
              <td>
                {#if r.field === 'language' || r.field === 'original_language'}
                  <select bind:value={edits[r.field]} onchange={() => (use[r.field] = true)}>
                    <option value=""></option>
                    {#each app.languages as l (l.code)}<option value={l.code}>{l.name_he}</option>{/each}
                    {#if edits[r.field] && !app.languages.some((l) => l.code === edits[r.field])}<option value={edits[r.field]}>{edits[r.field]} (לא בקטלוג)</option>{/if}
                  </select>
                {:else}
                  <input class:ltr={r.field === 'isbn13' || r.field === 'danacode'} bind:value={edits[r.field]}
                    oninput={() => (use[r.field] = true)} />
                {/if}
                {#if r.same}<span class="muted small">זהה</span>{/if}
              </td>
              <td class="ev" dir="auto">{r.evidence ?? ''}</td>
            </tr>
          {/each}
        </tbody>
      </table>
      <p class="muted small">שדה שריק עכשיו מסומן מראש; שדה שיש בו ערך אחר – רק אם תסמנו. רשימות מופרדות בפסיק; עורך עם תפקיד: "שם (עורך לשון)".</p>
      <div class="actions">
        <button class="primary" disabled={busy || !checkedCount} onclick={apply}>שמירת {checkedCount} שדות</button>
        <button disabled={busy} onclick={() => { result = null; cmp = null; edits = {}; use = {}; }}>צילום אחר</button>
      </div>
    {/if}
    {#if error}<p class="err">{error}</p>{/if}
  </div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.35); display: flex; align-items: center; justify-content: center; z-index: 50; }
  .dialog { background: var(--panel); border-radius: 10px; padding: 14px 18px; width: min(1000px, 95vw); max-height: 90vh; overflow: auto; border: 2px solid transparent; }
  .dialog.drag { border-color: var(--accent); background: var(--accent-weak); }
  header { display: flex; gap: 8px; align-items: center; } h2 { margin: 0; font-size: 18px; } .spacer { flex: 1; }
  .drop { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; min-height: 170px; padding: 10px;
    border: 2px dashed var(--line); border-radius: 8px; margin: 8px 0; }
  figure { position: relative; margin: 0; }
  figure img, .noprev { height: 160px; max-width: 220px; object-fit: contain; border: 1px solid var(--line); border-radius: 4px; background: #fff; }
  .noprev { width: 120px; display: flex; align-items: center; justify-content: center; font-size: 12px; color: var(--muted); padding: 4px; text-align: center; }
  .x { position: absolute; top: 2px; inset-inline-end: 2px; padding: 0 6px; font-size: 12px; }
  .pick { height: 160px; width: 120px; border-style: dashed; }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 14px; }
  th, td { text-align: start; padding: 4px 6px; border-bottom: 1px solid var(--line); vertical-align: top; }
  thead th { color: var(--muted); font-weight: 500; font-size: 12px; }
  tbody th { font-weight: 500; white-space: nowrap; }
  td input, td select { width: 100%; }
  .cur { color: var(--muted); max-width: 220px; }
  .ev { color: var(--muted); font-size: 12px; max-width: 260px; }
  tr.same td, tr.same th { opacity: .6; }
  .tag { font-size: 11px; background: var(--accent-weak); border-radius: 4px; padding: 0 5px; font-weight: 400; }
  .copysel { display: flex; gap: 8px; align-items: center; margin: 6px 0; }
  .actions { margin-top: 12px; display: flex; gap: 8px; }
  .small { font-size: 12px; } .err { color: var(--danger); } .warn { color: #a66a00; }
</style>
