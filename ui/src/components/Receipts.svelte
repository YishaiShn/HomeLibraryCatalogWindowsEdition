<!--
  Receipts.svelte – מסך הקבלות (תוכנית האב, סעיף 4.7).

  • העלאה: בחירת קבצים או גרירה לאזור ההעלאה (PDF / HTML / תמונה, כמה
    יחד). כל קובץ נשמר מיד; קובץ שכבר קיים לא נשמר שוב ("כבר קיימת").
  • רשימה: כל הקבלות הגלויות לפרופיל, או רק "שלא קושרו". לכל קבלה:
    תאריך, חנות, סכום, מטבע, הערות ושיתוף לכל הבית – נערכים במקום (שמירה
    ביציאה מהשדה); מי הוסיף; העותקים המקושרים עם הסכום של כל אחד; אזהרה
    כשסכום הקישורים שונה מסכום הקבלה.
  • קישור לעותק: מחפשים ספר לפי שם, בוחרים עותק (אם יש כמה) ומזינים סכום.
    בעותק מתמלאים תאריך ומחיר רכישה אם היו ריקים.
  • צפייה בקובץ בחלון בתוך האפליקציה (ReceiptViewer).
-->
<script lang="ts">
  import { api, explain, fileToBase64 } from '../lib/api';
  import { normalize } from '../lib/text';
  import { app, can, openBook, reloadRows } from '../lib/state.svelte';
  import type { BookRow, ReceiptRow } from '../lib/types';
  import ReceiptViewer from './ReceiptViewer.svelte';

  let list: ReceiptRow[] = $state([]);
  let unlinkedOnly = $state(false);
  let error = $state('');
  let info = $state('');
  let viewing: ReceiptRow | null = $state(null);
  let dragging = $state(false);
  /** מצב טופס הקישור לכל קבלה: טקסט החיפוש, הספר והעותק שנבחרו, והסכום. */
  let linkForm: Record<number, { q: string; book: BookRow | null; copy: number | null; amount: string }> = $state({});

  // טעינה מחדש כשמשנים את המסנן
  $effect(() => { load(unlinkedOnly); });

  /** טוענת את הקבלות מהשרת. */
  async function load(onlyUnlinked: boolean): Promise<void> {
    try {
      setList(await api.receipts(onlyUnlinked));
    } catch (e) {
      error = explain(e);
    }
  }

  /** מעלה קבצים אחד אחרי השני ומדווחת כמה נשמרו וכמה כבר היו קיימים. */
  async function upload(files: FileList | File[]): Promise<void> {
    error = '';
    let added = 0, existed = 0;
    for (const f of Array.from(files)) {
      try {
        const r = await api.uploadReceipt({ filename: f.name, data: await fileToBase64(f) });
        if (r.created) added++; else existed++;
      } catch (e) {
        error = `${f.name}: ${explain(e)}`;
      }
    }
    info = `נשמרו ${added} קבלות${existed ? `, ${existed} כבר היו קיימות` : ''}.`;
    await load(unlinkedOnly);
  }

  /** שומרת שדה של קבלה (ביציאה מהשדה), רק אם השתנה. */
  async function saveField(r: ReceiptRow, key: string, value: unknown): Promise<void> {
    if ((r as unknown as Record<string, unknown>)[key] === value) return;
    try {
      const updated = await api.patchReceipt(r.id, { [key]: value });
      replace(updated);
    } catch (e) {
      error = explain(e);
    }
  }

  /** ספרים שתואמים לחיפוש בטופס הקישור (עד 8). */
  function bookMatches(q: string): BookRow[] {
    const n = normalize(q);
    if (!n) return [];
    return app.rows.filter((b) => normalize(`${b.title} ${b.authors.map((a) => a.name).join(' ')} ${b.code}`).includes(n)).slice(0, 8);
  }

  /**
   * מחליפה את רשימת הקבלות, ודואגת שלכל קבלה יהיה טופס קישור (ריק) לפני
   * שהתבנית מציגה אותה – יצירת מצב בזמן ההצגה אסורה ב-Svelte 5.
   */
  function setList(rows: ReceiptRow[]): void {
    for (const r of rows) if (!linkForm[r.id]) linkForm[r.id] = { q: '', book: null, copy: null, amount: '' };
    list = rows;
  }

  /** מחליפה קבלה אחת ברשימה בגרסה המעודכנת מהשרת. */
  function replace(updated: ReceiptRow): void {
    setList(list.map((x) => (x.id === updated.id ? updated : x)));
  }

  /** מקשרת את הקבלה לעותק שנבחר; מדווחת אילו פרטים מולאו בעותק. */
  async function link(r: ReceiptRow): Promise<void> {
    const f = linkForm[r.id];
    const copy = f.copy ?? f.book?.copy_list[0]?.id ?? null;
    if (copy == null) { error = 'בחרו ספר'; return; }
    try {
      const updated = await api.linkReceipt(r.id, copy, f.amount.trim() ? Number(f.amount) : null);
      replace(updated);
      linkForm[r.id] = { q: '', book: null, copy: null, amount: '' };
      info = updated.filled?.length ? `מולאו בעותק: ${updated.filled.map((k) => (k === 'purchase_date' ? 'תאריך רכישה' : 'מחיר רכישה')).join(' ו')}.` : '';
      reloadRows();
    } catch (e) {
      error = explain(e);
    }
  }

  /** מבטלת קישור לעותק. */
  async function unlink(r: ReceiptRow, copyId: number): Promise<void> {
    try {
      const updated = await api.unlinkReceipt(r.id, copyId);
      replace(updated);
    } catch (e) {
      error = explain(e);
    }
  }

  /** מוחקת קבלה (אחרי אישור). */
  async function remove(r: ReceiptRow): Promise<void> {
    if (!confirm(`למחוק את הקבלה${r.store ? ` מ${r.store}` : ''}? גם הקובץ יימחק.`)) return;
    try {
      await api.deleteReceipt(r.id);
      setList(list.filter((x) => x.id !== r.id));
    } catch (e) {
      error = explain(e);
    }
  }

  /** האם הפרופיל יכול לערוך את הקבלה (המוסיף או מנהל). */
  const mine = (r: ReceiptRow) => app.user?.role === 'admin' || r.added_by === app.user?.id;
  const money = (v: number | null, cur: string | null) => (v == null ? '' : `${cur === 'ILS' || !cur ? '₪' : cur + ' '}${v.toLocaleString('he')}`);
</script>

<div class="page">
  <div class="head">
    <h1>קבלות</h1>
    <label><input type="checkbox" bind:checked={unlinkedOnly} /> רק קבלות שלא קושרו</label>
  </div>

  {#if can('receipt.add')}
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="drop" class:on={dragging}
      ondragover={(e) => { e.preventDefault(); dragging = true; }} ondragleave={() => (dragging = false)}
      ondrop={(e) => { e.preventDefault(); dragging = false; if (e.dataTransfer?.files.length) upload(e.dataTransfer.files); }}>
      גררו לכאן קבלות (PDF, HTML או תמונה), או
      <label class="pick">בחרו קבצים<input type="file" multiple accept=".pdf,.html,.htm,.png,.jpg,.jpeg,.webp,.gif,.heic"
        onchange={(e) => { const t = e.currentTarget as HTMLInputElement; if (t.files?.length) upload(t.files); t.value = ''; }} /></label>
    </div>
  {/if}
  {#if error}<p class="err">{error}</p>{/if}
  {#if info}<p class="ok">{info}</p>{/if}
  {#if !list.length}<p class="muted">{unlinkedOnly ? 'כל הקבלות מקושרות.' : 'אין עדיין קבלות.'}</p>{/if}

  {#each list as r (r.id)}
    {@const f = linkForm[r.id]}
    <article class:unlinked={!r.links.length}>
      <div class="top">
        <span class="kind">{r.kind === 'pdf' ? 'PDF' : r.kind === 'html' ? 'HTML' : 'תמונה'}</span>
        <input class="store" placeholder="חנות" value={r.store ?? ''} disabled={!mine(r)} onblur={(e) => saveField(r, 'store', (e.currentTarget as HTMLInputElement).value || null)} />
        <input type="date" value={r.receipt_date ?? ''} disabled={!mine(r)} onchange={(e) => saveField(r, 'receipt_date', (e.currentTarget as HTMLInputElement).value || null)} />
        <input class="num" placeholder="סכום" value={r.total ?? ''} disabled={!mine(r)} onblur={(e) => { const v = (e.currentTarget as HTMLInputElement).value.trim(); saveField(r, 'total', v ? Number(v) : null); }} />
        <select value={r.currency ?? 'ILS'} disabled={!mine(r)} onchange={(e) => saveField(r, 'currency', (e.currentTarget as HTMLSelectElement).value)}>
          {#each ['ILS', 'USD', 'EUR', 'GBP'] as c}<option>{c}</option>{/each}
        </select>
        <label class="small"><input type="checkbox" checked={r.shared} disabled={!mine(r)} onchange={(e) => saveField(r, 'shared', (e.currentTarget as HTMLInputElement).checked)} /> משותפת לכל הבית</label>
        <span class="spacer"></span>
        <button onclick={() => (viewing = r)}>צפייה</button>
        {#if mine(r)}<button class="danger" onclick={() => remove(r)}>מחיקה</button>{/if}
      </div>
      <div class="muted small">{r.original_name ?? ''} · הוסיף/ה: {r.added_by_name ?? '—'}</div>
      <input class="notes" placeholder="הערות" value={r.notes ?? ''} disabled={!mine(r)} onblur={(e) => saveField(r, 'notes', (e.currentTarget as HTMLInputElement).value || null)} />

      {#if r.links.length}
        <ul class="links">
          {#each r.links as l (l.copy_id)}
            <li>
              <!-- svelte-ignore a11y_invalid_attribute -->
              <a href="#" onclick={(e) => { e.preventDefault(); if (l.book_id) openBook(l.book_id); }}>{l.title}</a>
              <span class="muted ltr">{l.copy_code}</span> <span>{money(l.amount, r.currency)}</span>
              {#if can('copy.edit')}<button class="mini" onclick={() => unlink(r, l.copy_id)} title="ביטול הקישור">✕</button>{/if}
            </li>
          {/each}
        </ul>
      {/if}
      {#if r.mismatch != null}
        <p class="warn">⚠ סכום הקבלה {money(r.total, r.currency)}, מקושר {money((r.total ?? 0) - r.mismatch, r.currency)} – הפרש {money(r.mismatch, r.currency)}</p>
      {/if}

      {#if can('copy.edit')}
        <div class="linkrow">
          <span class="field">
            <input placeholder="קישור לספר: הקלידו שם…" bind:value={f.q} oninput={() => (f.book = null)} />
            {#if f.q && !f.book}
              <ul class="menu">
                {#each bookMatches(f.q) as b (b.id)}
                  <!-- svelte-ignore a11y_click_events_have_key_events -->
                  <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
                  <li onmousedown={(e) => { e.preventDefault(); f.book = b; f.q = b.title; f.copy = b.copy_list[0]?.id ?? null; }}>
                    {b.title} <span class="muted">{b.authors.map((a) => a.name).join(', ')} · {b.code}</span>
                  </li>
                {/each}
              </ul>
            {/if}
          </span>
          {#if f.book && f.book.copy_list.length > 1}
            <select bind:value={f.copy}>{#each f.book.copy_list as c (c.id)}<option value={c.id}>{c.code}</option>{/each}</select>
          {/if}
          <input class="num" placeholder="סכום" bind:value={f.amount} />
          <button disabled={!f.book} onclick={() => link(r)}>קישור</button>
        </div>
      {/if}
    </article>
  {/each}
</div>

{#if viewing}<ReceiptViewer receipt={viewing} onclose={() => (viewing = null)} />{/if}

<style>
  .page { flex: 1; overflow: auto; padding: 14px 22px 40px; max-width: 1000px; }
  .head { display: flex; gap: 16px; align-items: center; } h1 { font-size: 22px; margin: 0; }
  .drop { margin: 12px 0; border: 2px dashed var(--line); border-radius: 10px; padding: 18px; text-align: center; color: var(--muted); }
  .drop.on { border-color: var(--accent); background: var(--accent-weak); }
  .pick { color: var(--accent); cursor: pointer; text-decoration: underline; } .pick input { display: none; }
  article { border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; margin: 10px 0; background: var(--panel); }
  article.unlinked { border-inline-start: 4px solid #e0a100; }
  .top { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .kind { font-size: 11px; background: var(--accent-weak); border-radius: 4px; padding: 1px 6px; }
  .store { width: 180px; } .num { width: 90px; } .notes { width: 100%; margin-top: 6px; }
  .small { font-size: 12px; } .spacer { flex: 1; }
  .links { list-style: none; padding: 0; margin: 8px 0 0; }
  .links li { display: flex; gap: 10px; align-items: center; padding: 2px 0; }
  .mini { border: none; background: none; color: var(--muted); padding: 0 4px; }
  .warn { color: #a66a00; margin: 6px 0 0; font-size: 13px; }
  .linkrow { display: flex; gap: 6px; align-items: center; margin-top: 8px; }
  .field { position: relative; flex: 1; } .field input { width: 100%; }
  .menu { position: absolute; top: 100%; inset-inline-start: 0; z-index: 30; list-style: none; margin: 2px 0 0; padding: 4px 0;
    background: var(--panel); border: 1px solid var(--line); border-radius: 6px; box-shadow: 0 6px 18px rgba(0,0,0,.15); width: 100%; max-height: 260px; overflow: auto; }
  .menu li { padding: 4px 10px; cursor: pointer; } .menu li:hover { background: var(--sel); }
  .err { color: var(--danger); } .ok { color: var(--accent); }
  .danger { color: var(--danger); border-color: var(--danger); }
</style>
