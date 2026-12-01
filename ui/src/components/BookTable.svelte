<!--
  BookTable.svelte – הטבלה המלאה (תוכנית האב, סעיף 6.1, תצוגה 1).

  - עמודה לכל מאפיין; הצגה/הסתרה וסידור בתפריט "עמודות", גרירה של כותרת
    לשינוי סדר, וגרירת קצה הכותרת לשינוי רוחב.
  - מיון: לחיצה על כותרת = מיון לפיה (שוב = הפוך, שוב = בלי);
    Shift+לחיצה = מיון משני/שלישי (מיון רב-שלבי). המספר ליד החץ = סדר המיון.
  - סינון: שורת שדות מתחת לכותרות, סינון "מכיל" לכל עמודה.
  - גלילה וירטואלית: רק השורות שבחלון מצוירות, כך שאלפי ספרים נגללים חלק.
  - עריכה בתא: לחיצה כפולה על תא שניתן לעריכה; Enter שומר, Esc מבטל.
  - פתיחת ספר בודד: לחיצה על השם, או Enter על שורה מסומנת.
    בחזרה מהספר הטבלה נגללת לאותה שורה.
-->
<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { api } from '../lib/api';
  import { COLUMN_BY_KEY, STATUSES, cellText, type Column } from '../lib/columns';
  import { app, ctx, openBook, persistPrefs, table } from '../lib/state.svelte';
  import type { BookRow } from '../lib/types';
  import ColumnMenu from './ColumnMenu.svelte';

  const ROW_H = 34;
  let scroller: HTMLDivElement | undefined = $state();
  let scrollTop = $state(0);
  let viewH = $state(600);
  let selected: number | null = $state(null);
  let showColumns = $state(false);
  let editing: { rowKey: string; col: string; value: string } | null = $state(null);
  let saveError = $state('');

  const cols = $derived(app.columns.filter((c) => c.visible && COLUMN_BY_KEY[c.key])
    .map((c) => ({ pref: c, def: COLUMN_BY_KEY[c.key] })));
  const totalW = $derived(cols.reduce((s, c) => s + c.pref.width, 0) + 12);
  const first = $derived(Math.max(0, Math.floor(scrollTop / ROW_H) - 5));
  const last = $derived(Math.min(table.rows.length, Math.ceil((scrollTop + viewH) / ROW_H) + 5));
  const slice = $derived(table.rows.slice(first, last));

  /** מפתח ייחודי לשורה (בשורה לכל עותק – לפי העותק). */
  function rowKey(r: BookRow): string {
    return r._copy ? `c${r._copy.id}` : `b${r.id}`;
  }

  onMount(() => {
    const ro = new ResizeObserver(() => { if (scroller) viewH = scroller.clientHeight; });
    if (scroller) ro.observe(scroller);
    if (app.returnTo != null) {
      const target = app.returnTo;
      app.returnTo = null;
      tick().then(() => scrollToBook(target));
    }
    return () => ro.disconnect();
  });

  /** גוללת כך שהספר יופיע באמצע החלון, ומסמנת אותו. */
  function scrollToBook(id: number): void {
    const i = table.rows.findIndex((r) => r.id === id);
    if (i < 0 || !scroller) return;
    selected = id;
    scroller.scrollTop = Math.max(0, i * ROW_H - viewH / 2);
  }

  /** מיון לפי עמודה; עם Shift – מוסיפה מיון משני. מחזור: עולה → יורד → בלי. */
  function sortBy(key: string, add: boolean): void {
    const cur = app.sort.find((s) => s.key === key);
    let next = add ? app.sort.filter((s) => s.key !== key) : [];
    if (!cur) next = [...next, { key, dir: 1 }];
    else if (cur.dir === 1) next = add ? [...next, { key, dir: -1 }] : [{ key, dir: -1 }];
    app.sort = next;
    persistPrefs();
  }

  /** מחווני מיון לכותרת: חץ, ומספר כשיש כמה מיונים. */
  function sortMark(key: string): string {
    const i = app.sort.findIndex((s) => s.key === key);
    if (i < 0) return '';
    const arrow = app.sort[i].dir === 1 ? '▲' : '▼';
    return app.sort.length > 1 ? `${arrow}${i + 1}` : arrow;
  }

  // ---- גרירת עמודות לשינוי סדר
  let dragKey: string | null = null;
  /** מתחילה גרירה של כותרת עמודה. */
  function onDragStart(key: string): void { dragKey = key; }
  /** שחרור כותרת על עמודה אחרת: העמודה הנגררת עוברת למקום שלה. */
  function onDrop(target: string): void {
    if (!dragKey || dragKey === target) return;
    const list = [...app.columns];
    const from = list.findIndex((c) => c.key === dragKey);
    const [moved] = list.splice(from, 1);
    list.splice(list.findIndex((c) => c.key === target), 0, moved);
    app.columns = list;
    dragKey = null;
    persistPrefs();
  }

  // ---- שינוי רוחב
  /** גרירת קצה הכותרת משנה את רוחב העמודה (מינימום 50). */
  function startResize(e: PointerEvent, key: string): void {
    e.preventDefault();
    e.stopPropagation();
    const pref = app.columns.find((c) => c.key === key)!;
    const startX = e.clientX, startW = pref.width;
    const move = (ev: PointerEvent) => { pref.width = Math.max(50, startW + (startX - ev.clientX)); };
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); persistPrefs(); };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  // ---- עריכה בתא
  /** פותחת עריכה בתא (רק לעמודות עם edit, ורק בשורת ספר – לא בשורת עותק לשדות ספר). */
  function startEdit(r: BookRow, col: Column): void {
    if (!col.edit) return;
    const v = col.value(r);
    editing = { rowKey: rowKey(r), col: col.key, value: v == null ? '' : String(v) };
  }

  /** שומרת את הערך הנערך: לספר (PATCH) או לנתונים האישיים (PUT), ומעדכנת את השורה. */
  async function commitEdit(r: BookRow, col: Column): Promise<void> {
    if (!editing || !col.edit) return;
    const raw = String(editing.value ?? "").trim();
    editing = null;
    let value: string | number | null = raw === '' ? null : raw;
    if ((col.edit.kind === 'number' || col.edit.kind === 'rating') && value != null) value = Number(value);
    if (value === col.value(r)) return;
    saveError = '';
    try {
      if (col.edit.target === 'book') await api.patchBook(r.id, { [col.edit.field]: value });
      else await api.personal(r.id, { [col.edit.field]: value });
      for (const row of app.rows) if (row.id === r.id) (row as unknown as Record<string, unknown>)[col.edit.field] = value;
    } catch (e) {
      saveError = `השמירה נכשלה: ${e instanceof Error ? e.message : e}`;
    }
  }

  /** מקשים בטבלה: חצים למעלה/למטה מזיזים סימון, Enter פותח את הספר המסומן. */
  function onKey(e: KeyboardEvent): void {
    if (editing || (e.target as HTMLElement).tagName === 'INPUT') return;
    const rows = table.rows;
    const i = rows.findIndex((r) => r.id === selected);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const j = Math.min(rows.length - 1, Math.max(0, i + (e.key === 'ArrowDown' ? 1 : -1)));
      if (rows[j]) { selected = rows[j].id; ensureVisible(j); }
    } else if (e.key === 'Enter' && selected != null) {
      openBook(selected);
    }
  }

  /** פעולת Svelte: ממקדת את שדה העריכה כשהוא נוצר ובוחרת את התוכן (autofocus לא אמין). */
  function focusOnMount(node: HTMLInputElement | HTMLSelectElement): void {
    node.focus();
    if (node instanceof HTMLInputElement) node.select();
  }

  /** גוללת אם השורה j מחוץ לחלון. */
  function ensureVisible(j: number): void {
    if (!scroller) return;
    const top = j * ROW_H;
    if (top < scroller.scrollTop) scroller.scrollTop = top;
    else if (top + ROW_H > scroller.scrollTop + viewH - ROW_H * 2) scroller.scrollTop = top - viewH + ROW_H * 3;
  }
</script>

<svelte:window onkeydown={onKey} />

<div class="bar">
  <button onclick={() => (showColumns = !showColumns)}>עמודות ▾</button>
  {#if Object.values(app.filters).some(Boolean)}
    <button onclick={() => (app.filters = {})}>ניקוי סינון</button>
  {/if}
  {#if app.loading}<span class="muted">טוען…</span>{/if}
  {#if saveError}<span class="err">{saveError}</span>{/if}
  <span class="muted hint">Shift+לחיצה על כותרת = מיון נוסף · לחיצה כפולה על תא = עריכה · לחיצה על שם = פתיחה</span>
</div>
{#if showColumns}<ColumnMenu onclose={() => (showColumns = false)} />{/if}

<div class="scroller" bind:this={scroller} onscroll={() => (scrollTop = scroller!.scrollTop)}>
  <div class="inner" style:width="{totalW}px">
    <div class="head">
      <div class="tr">
        {#each cols as c (c.pref.key)}
          <!-- svelte-ignore a11y_click_events_have_key_events -->
          <div class="th" class:num={c.def.numeric} style:width="{c.pref.width}px" draggable="true"
               ondragstart={() => onDragStart(c.pref.key)} ondragover={(e) => e.preventDefault()}
               ondrop={() => onDrop(c.pref.key)} onclick={(e) => sortBy(c.pref.key, e.shiftKey)}
               role="columnheader" tabindex="-1">
            <span class="label">{c.def.label}</span><span class="sort">{sortMark(c.pref.key)}</span>
            <span class="resize" onpointerdown={(e) => startResize(e, c.pref.key)} role="separator"></span>
          </div>
        {/each}
      </div>
      <div class="tr filters">
        {#each cols as c (c.pref.key)}
          <div class="th" style:width="{c.pref.width}px">
            <input placeholder="סינון" value={app.filters[c.pref.key] ?? ''}
                   oninput={(e) => (app.filters = { ...app.filters, [c.pref.key]: (e.currentTarget as HTMLInputElement).value })} />
          </div>
        {/each}
      </div>
    </div>

    <div class="body" style:height="{table.rows.length * ROW_H}px">
      {#each slice as r, i (rowKey(r))}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="tr row" class:sel={r.id === selected} style:top="{(first + i) * ROW_H}px"
             onclick={() => (selected = r.id)} role="row" tabindex="-1">
          {#each cols as c (c.pref.key)}
            {@const editingHere = editing?.rowKey === rowKey(r) && editing?.col === c.pref.key}
            <div class="td" class:num={c.def.numeric} class:muted={c.def.muted?.(r)} class:editable={!!c.def.edit}
                 style:width="{c.pref.width}px" title={c.def.tip?.(r) ?? cellText(c.def, r, ctx)}
                 ondblclick={() => startEdit(r, c.def)} role="cell" tabindex="-1">
              {#if editingHere && editing}
                {#if c.def.edit?.kind === 'status'}
                  <select bind:value={editing.value} onchange={() => commitEdit(r, c.def)} onblur={() => commitEdit(r, c.def)} use:focusOnMount>
                    <option value=""></option>
                    {#each STATUSES as st}<option value={st}>{st}</option>{/each}
                  </select>
                {:else}
                  <input bind:value={editing.value} type={c.def.edit?.kind === 'text' ? 'text' : 'number'}
                         step={c.def.edit?.kind === 'rating' ? '0.5' : '1'} min={c.def.edit?.kind === 'rating' ? 0 : undefined}
                         max={c.def.edit?.kind === 'rating' ? 5 : undefined} use:focusOnMount
                         onkeydown={(e) => { if (e.key === 'Enter') commitEdit(r, c.def); if (e.key === 'Escape') editing = null; }}
                         onblur={() => commitEdit(r, c.def)} />
                {/if}
              {:else if c.pref.key === 'title'}
                <button class="link" onclick={(e) => { e.stopPropagation(); openBook(r.id); }}>{r.title}</button>
                {#if r._copy}<span class="muted small">{r._copy.code}</span>{/if}
              {:else if c.pref.key === 'publisher' && r.publisher?.icon}
                <img class="icon" src={`/api/publisher-icons/${r.publisher.icon.split('/').pop()}`} alt="" />{r.publisher.name}
              {:else}
                {cellText(c.def, r, ctx)}
              {/if}
            </div>
          {/each}
        </div>
      {/each}
    </div>
  </div>
  {#if !app.loading && table.rows.length === 0}
    <p class="empty muted">אין ספרים שמתאימים לתצוגה ולסינון.</p>
  {/if}
</div>

<style>
  .bar { display: flex; gap: 10px; align-items: center; padding: 6px 12px; }
  .hint { font-size: 12px; margin-inline-start: auto; }
  .err { color: var(--danger); }
  .scroller { flex: 1; overflow: auto; position: relative; background: var(--panel); border-top: 1px solid var(--line); }
  .inner { position: relative; min-width: 100%; }
  .head { position: sticky; top: 0; z-index: 2; background: var(--panel); border-bottom: 1px solid var(--line); }
  .tr { display: flex; }
  .th { position: relative; padding: 6px 8px; font-weight: 600; font-size: 13px; cursor: pointer; user-select: none;
    white-space: nowrap; overflow: hidden; border-inline-start: 1px solid transparent; }
  .th .sort { color: var(--accent); margin-inline-start: 4px; font-size: 11px; }
  .filters .th { padding: 2px 4px 6px; cursor: default; }
  .filters input { width: 100%; padding: 2px 6px; font-size: 12px; }
  .resize { position: absolute; top: 0; left: 0; width: 6px; height: 100%; cursor: col-resize; }
  .body { position: relative; }
  .row { position: absolute; right: 0; left: 0; height: 34px; border-bottom: 1px solid var(--line); }
  .row:hover { background: var(--row-hover); }
  .row.sel { background: var(--sel); }
  .td { padding: 0 8px; line-height: 34px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .num { text-align: left; direction: ltr; }
  .td.editable { cursor: text; }
  .td input, .td select { width: 100%; height: 28px; margin-top: 3px; }
  .link { border: none; background: none; padding: 0; color: inherit; text-align: start; cursor: pointer; font-weight: 500; }
  .link:hover { color: var(--accent); text-decoration: underline; background: none; }
  .icon { width: 18px; height: 18px; object-fit: contain; vertical-align: middle; margin-inline-end: 6px; }
  .small { font-size: 11px; margin-inline-start: 6px; }
  .empty { position: absolute; top: 120px; width: 100%; text-align: center; }
</style>
