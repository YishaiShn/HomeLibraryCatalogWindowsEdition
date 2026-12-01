<!--
  Genres.svelte – ניהול עץ הז'אנרים (תוכנית האב, סעיף 4.6).

  מימין: העץ כולו, מוזח לפי עומק, עם נקודת צבע ומספר הספרים (של הז'אנר
  עצמו). בחירת ז'אנר פותחת לוח עריכה:
    • שם (השם הקודם נשמר כשם חלופי, כדי שמיפוי קטגוריות חיצוניות ימשיך לעבוד)
    • צבע (משמש בשבבי הז'אנר בטבלה ובספר)
    • אב (העברה בעץ; אסור להעביר ז'אנר מתחת לצאצא שלו)
    • מיזוג לתוך ז'אנר אחר (הספרים, השמות והילדים עוברים)
    • מחיקה (רק בלי ספרים; ילדים עוברים לאב)
  "ז'אנר חדש" זמין לכל בני הבית (genre.add); שאר הפעולות למנהל (genre.manage).
-->
<script lang="ts">
  import { api, explain } from '../lib/api';
  import { app, can, genrePath, reloadGenres, reloadRows } from '../lib/state.svelte';
  import type { GenreRow } from '../lib/types';

  let selected: number | null = $state(null);
  let error = $state('');
  let name = $state('');
  let mergeInto: number | '' = $state('');

  /** העץ כרשימה שטוחה לפי סדר הצגה, עם עומק לכל ז'אנר. */
  const tree = $derived.by(() => {
    const kids = new Map<number | null, GenreRow[]>();
    for (const g of app.genres) kids.set(g.parent_id, [...(kids.get(g.parent_id) ?? []), g]);
    const out: { g: GenreRow; depth: number }[] = [];
    const walk = (pid: number | null, depth: number) => {
      for (const g of kids.get(pid) ?? []) { out.push({ g, depth }); walk(g.id, depth + 1); }
    };
    walk(null, 0);
    return out;
  });

  const current = $derived(app.genres.find((g) => g.id === selected) ?? null);

  /** הצאצאים של ז'אנר (כדי לא להציע אותם כאב חדש). */
  function descendants(id: number): Set<number> {
    const out = new Set<number>([id]);
    let grew = true;
    while (grew) {
      grew = false;
      for (const g of app.genres) if (g.parent_id != null && out.has(g.parent_id) && !out.has(g.id)) { out.add(g.id); grew = true; }
    }
    return out;
  }

  /** בוחרת ז'אנר לעריכה. */
  function pick(id: number): void {
    selected = id;
    error = '';
    mergeInto = '';
    name = app.genres.find((g) => g.id === id)?.name ?? '';
  }

  /** מריצה פעולה ומרעננת את הז'אנרים והטבלה. */
  async function run(fn: () => Promise<unknown>): Promise<void> {
    error = '';
    try {
      await fn();
      await reloadGenres();
      reloadRows();
    } catch (e) {
      error = explain(e);
    }
  }

  /** ז'אנר חדש מתחת לז'אנר הנבחר (או ז'אנר עליון). */
  async function create(): Promise<void> {
    const v = prompt(current ? `ז'אנר חדש מתחת ל"${current.name}":` : "ז'אנר עליון חדש:");
    if (!v?.trim()) return;
    await run(async () => { const r = await api.createGenre(v.trim(), current?.id ?? null); selected = r.id; name = v.trim(); });
  }

  /** מיזוג הנבחר לתוך ז'אנר אחר. */
  function merge(): void {
    if (!current || mergeInto === '') return;
    const target = app.genres.find((g) => g.id === mergeInto);
    if (!confirm(`למזג את "${current.name}" לתוך "${target?.name}"? ${current.count} ספרים יעברו.`)) return;
    run(() => api.mergeGenres(current.id, Number(mergeInto))).then(() => { if (!error) pick(Number(mergeInto)); });
  }

  /** מחיקת הנבחר. */
  function remove(): void {
    if (!current || !confirm(`למחוק את "${current.name}"?`)) return;
    run(() => api.deleteGenre(current.id)).then(() => { if (!error) selected = null; });
  }
</script>

<div class="wrap">
  <aside>
    <div class="head"><b>ז'אנרים</b> <span class="muted">({app.genres.length})</span>
      {#if can('genre.add')}<button onclick={create}>+ ז'אנר חדש</button>{/if}</div>
    <ul>
      {#each tree as { g, depth } (g.id)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
        <li class:on={g.id === selected} style:padding-inline-start={`${6 + depth * 18}px`} onclick={() => pick(g.id)}>
          <span class="dot" style:background={g.color ?? 'transparent'}></span>
          <span class:top={depth === 0}>{g.name}</span>
          {#if g.name_en && g.name_en !== g.name}<span class="muted en">{g.name_en}</span>{/if}
          <span class="count" class:zero={!g.count}>{g.count}</span>
        </li>
      {/each}
    </ul>
  </aside>

  <section class="detail">
    {#if error}<p class="err">{error}</p>{/if}
    {#if current}
      <h1>{genrePath(current.id)} <span class="muted code">{current.code} · {current.count} ספרים</span></h1>
      {#if can('genre.manage')}
        <div class="grid">
          <label>שם
            <span class="row"><input bind:value={name} /><button disabled={!name.trim() || name === current.name}
              onclick={() => run(() => api.patchGenre(current.id, { name: name.trim() }))}>שינוי שם</button></span>
          </label>
          <label>צבע
            <span class="row"><input type="color" value={current.color ?? '#2f6f5e'}
              onchange={(e) => run(() => api.patchGenre(current.id, { color: (e.currentTarget as HTMLInputElement).value }))} />
              {#if current.color}<button onclick={() => run(() => api.patchGenre(current.id, { color: null }))}>בלי צבע</button>{/if}</span>
          </label>
          <label>אב
            <select value={current.parent_id ?? ''} onchange={(e) => { const v = (e.currentTarget as HTMLSelectElement).value; run(() => api.patchGenre(current.id, { parent_id: v ? Number(v) : null })); }}>
              <option value="">— ז'אנר עליון —</option>
              {#each tree.filter(({ g }) => !descendants(current.id).has(g.id)) as { g, depth } (g.id)}
                <option value={g.id}>{'  '.repeat(depth)}{g.name}</option>
              {/each}
            </select>
          </label>
          <label>מיזוג לתוך
            <span class="row"><select bind:value={mergeInto}>
              <option value=""></option>
              {#each tree.filter(({ g }) => g.id !== current.id) as { g, depth } (g.id)}<option value={g.id}>{'  '.repeat(depth)}{g.name}</option>{/each}
            </select><button disabled={mergeInto === ''} onclick={merge}>מיזוג</button></span>
          </label>
        </div>
        <button class="danger" disabled={current.count > 0} title={current.count ? 'יש ספרים – אפשר למזג במקום' : ''} onclick={remove}>מחיקת הז'אנר</button>
      {:else}
        <p class="muted">שינוי, מיזוג ומחיקה של ז'אנרים – למנהל בלבד.</p>
      {/if}
    {:else}
      <p class="muted">בחרו ז'אנר מהעץ.</p>
    {/if}
  </section>
</div>

<style>
  .wrap { flex: 1; display: flex; min-height: 0; }
  aside { flex: 0 0 360px; display: flex; flex-direction: column; border-inline-end: 1px solid var(--line); padding: 10px; min-height: 0; }
  .head { display: flex; gap: 8px; align-items: center; margin-bottom: 6px; } .head button { margin-inline-start: auto; }
  ul { list-style: none; margin: 0; padding: 0; overflow: auto; flex: 1; }
  li { display: flex; gap: 6px; align-items: center; padding: 3px 6px; border-radius: 4px; cursor: pointer; }
  li:hover { background: var(--row-hover); } li.on { background: var(--sel); }
  .top { font-weight: 600; }
  .dot { width: 10px; height: 10px; border-radius: 50%; border: 1px solid var(--line); flex: none; }
  .en { font-size: 12px; }
  .count { margin-inline-start: auto; font-size: 12px; background: var(--accent-weak); border-radius: 8px; padding: 0 6px; }
  .count.zero { background: none; color: var(--muted); }
  .detail { flex: 1; overflow: auto; padding: 14px 22px; max-width: 700px; }
  h1 { font-size: 20px; margin: 0 0 14px; } .code { font-size: 13px; font-weight: 400; }
  .grid { display: grid; gap: 12px; margin-bottom: 16px; }
  .grid label { display: flex; flex-direction: column; gap: 3px; font-size: 13px; color: var(--muted); }
  .row { display: flex; gap: 6px; align-items: center; } .row input:not([type=color]) { flex: 1; }
  .err { color: var(--danger); }
  .danger { color: var(--danger); border-color: var(--danger); }
</style>
