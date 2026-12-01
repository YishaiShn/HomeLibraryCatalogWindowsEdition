<!--
  ReviewQueue.svelte – מסך התור "לאישור" (שמות, ז'אנרים וספרים כפולים שלא זוהו בייבוא).

  לכל שם: הספר שבו הוא מופיע, הצעות (סופרים קיימים בשם דומה), חיפוש חופשי
  של סופר קיים, "סופר חדש" או "דילוג". פתרון אחד מקשר את כל הספרים עם אותו
  שם בדיוק, ולכן הרשימה מקובצת לפי שם. "סופר חדש לכל השמות" יוצר בבת אחת
  ישות לכל שם שנשאר.

  פריטים נוספים:
    • ז'אנר שלא קיים בעץ – בחירת ז'אנר קיים (השם יישמר כשם חלופי שלו),
      ז'אנר חדש, או דילוג;
    • ספר כפול מהייבוא (קיים רק בקטלוג שהועבר מגרסת ה-Mac) – עותק נוסף
      לספר הקיים, או התעלמות.
  מהדורת Windows: אין סנכרון עם Notion.
  עטיפות שממתינות להורדה מוצגות לידיעה (שלב 5).
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api } from '../lib/api';
  import { app, countReview, openBook, reloadRows } from '../lib/state.svelte';
  import type { ReviewItem, Suggestion } from '../lib/types';

  let items: ReviewItem[] = $state([]);
  let busy = $state(false);
  let message = $state('');
  let searchFor: string | null = $state(null);
  let query = $state('');
  let results: Suggestion[] = $state([]);

  const ROLE: Record<string, string> = { author: 'סופר', translator: 'מתרגם', editor: 'עורך' };

  /** הפריטים של אנשים, מקובצים לפי תפקיד+שם (כמה ספרים לכל שם). */
  const groups = $derived.by(() => {
    const m = new Map<string, ReviewItem[]>();
    for (const it of items.filter((i) => i.kind.startsWith('person'))) {
      const k = `${it.payload.role}|${it.payload.name}`;
      m.set(k, [...(m.get(k) ?? []), it]);
    }
    return [...m.values()];
  });
  const duplicates = $derived(items.filter((i) => i.kind === 'notion_duplicate'));
  const covers = $derived(items.filter((i) => i.kind === 'cover_pending'));
  /** ז'אנרים לא מוכרים, מקובצים לפי שם (פתרון אחד חל על כל הספרים עם אותו שם). */
  const genreGroups = $derived.by(() => {
    const m = new Map<string, ReviewItem[]>();
    for (const it of items.filter((i) => i.kind === 'genre_unknown')) m.set(it.payload.name ?? '', [...(m.get(it.payload.name ?? '') ?? []), it]);
    return [...m.values()];
  });
  /** הז'אנר שנבחר לכל שם לא מוכר. */
  let genrePick: Record<string, string> = $state({});

  onMount(refresh);

  /** טוענת את התור מחדש ומעדכנת את המונה בסרגל העליון. */
  async function refresh(): Promise<void> {
    items = await api.review();
    app.reviewCount = countReview(items);
  }

  /** פעולה על פריט שאינו אדם (ז'אנר / עמוד כפול / עמוד בפח). */
  async function act(item: ReviewItem, body: { use_genre?: number; create?: boolean; skip?: boolean; action?: string },
                     done: string): Promise<void> {
    busy = true;
    try {
      await api.resolve(item.id, body);
      message = done;
      await refresh();
      reloadRows();
    } catch (e) {
      message = `שגיאה: ${e instanceof Error ? e.message : e}`;
    } finally {
      busy = false;
    }
  }

  /** פותרת קבוצה (דרך הפריט הראשון בה – השאר נפתרים יחד איתו). */
  async function resolve(group: ReviewItem[], action: { use?: string; create?: boolean; skip?: boolean }): Promise<void> {
    busy = true;
    try {
      const res = await api.resolve(group[0].id, action);
      message = action.skip ? `"${group[0].payload.name}" דולג` : `"${group[0].payload.name}" קושר ל-${res.code}`;
      searchFor = null;
      await refresh();
      reloadRows();
    } catch (e) {
      message = `שגיאה: ${e instanceof Error ? e.message : e}`;
    } finally {
      busy = false;
    }
  }

  /** יוצרת סופר חדש לכל השמות שנשארו, אחרי אישור. */
  async function createAll(): Promise<void> {
    if (!confirm(`ליצור ישות חדשה לכל ${groups.length} השמות שנשארו?`)) return;
    busy = true;
    const res = await api.createAll();
    message = `נוצרו ${res.created} ישויות`;
    await refresh();
    reloadRows();
    busy = false;
  }

  /** חיפוש חופשי של ישות קיימת לקבוצה מסוימת. */
  async function search(role: string): Promise<void> {
    results = query.trim() ? await api.suggest(role, query) : [];
  }
</script>

<div class="page">
  <div class="top">
    <h2>לאישור</h2>
    <span class="muted">{groups.length} שמות שלא זוהו ({items.filter((i) => i.kind.startsWith('person')).length} ספרים)</span>
    {#if groups.length}<button onclick={createAll} disabled={busy}>חדש לכל השמות</button>{/if}
    {#if message}<span class="msg">{message}</span>{/if}
  </div>

  {#each groups as g (g[0].id)}
    {@const p = g[0].payload}
    <div class="card">
      <div class="head">
        <strong>{p.name}</strong> <span class="muted">{ROLE[p.role ?? 'author']}{g[0].kind === 'person_ambiguous' ? ' · שם עמום' : ''}</span>
        <span class="books">
          {#each g as it (it.id)}
            {#if it.book}<button class="link" onclick={() => openBook(it.book!.id)}>{it.book.title}</button>{/if}
          {/each}
        </span>
      </div>
      <div class="actions">
        {#each p.candidates ?? p.suggestions ?? [] as s (s.code)}
          <button onclick={() => resolve(g, { use: s.code })} disabled={busy} title={s.code}>קישור ל{s.name}</button>
        {/each}
        <button onclick={() => { searchFor = `${g[0].id}`; query = p.name ?? ''; search(p.role ?? 'author'); }}>חיפוש…</button>
        <button class="primary" onclick={() => resolve(g, { create: true })} disabled={busy}>{ROLE[p.role ?? 'author']} חדש</button>
        <button onclick={() => resolve(g, { skip: true })} disabled={busy}>דילוג</button>
      </div>
      {#if searchFor === `${g[0].id}`}
        <div class="search">
          <input bind:value={query} oninput={() => search(p.role ?? 'author')} placeholder="שם של {ROLE[p.role ?? 'author']} קיים" />
          {#each results as r (r.code)}
            <button onclick={() => resolve(g, { use: r.code })}>{r.matched} <span class="muted">{r.others.slice(0, 2).join(' · ')} · {r.books} ספרים · {r.code}</span></button>
          {/each}
          {#if query && !results.length}<span class="muted">לא נמצא</span>{/if}
        </div>
      {/if}
    </div>
  {/each}

  {#if genreGroups.length}
    <h3>ז'אנרים שלא קיימים בעץ</h3>
    {#each genreGroups as g (g[0].id)}
      {@const name = g[0].payload.name ?? ''}
      <div class="card">
        <div class="head"><strong>{name}</strong>
          <span class="books">{#each g as it (it.id)}{#if it.book}<button class="link" onclick={() => openBook(it.book!.id)}>{it.book.title}</button>{/if}{/each}</span>
        </div>
        <div class="actions">
          <select bind:value={genrePick[name]}>
            <option value="">ז'אנר קיים…</option>
            {#each app.genres as gr (gr.id)}<option value={String(gr.id)}>{gr.name}</option>{/each}
          </select>
          <button disabled={busy || !genrePick[name]} onclick={() => act(g[0], { use_genre: Number(genrePick[name]) }, `"${name}" מופה לז'אנר קיים`)}>שיוך</button>
          <button class="primary" disabled={busy} onclick={() => act(g[0], { create: true }, `נוצר ז'אנר "${name}"`)}>ז'אנר חדש</button>
          <button disabled={busy} onclick={() => act(g[0], { skip: true }, `"${name}" דולג`)}>דילוג</button>
        </div>
      </div>
    {/each}
  {/if}

  {#if duplicates.length}
    <h3>ספרים כפולים מהייבוא</h3>
    {#each duplicates as d (d.id)}
      <div class="card">
        <div class="head"><strong>{d.payload.title}</strong>
          <span class="muted">נראה כמו הספר הקיים</span>
          {#if d.payload.existing_book_id}<button class="link" onclick={() => openBook(d.payload.existing_book_id!)}>{d.payload.existing_code}</button>{/if}
        </div>
        <div class="actions">
          <button class="primary" disabled={busy} onclick={() => act(d, { action: 'copy' }, `נוסף עותק ל-${d.payload.existing_code}`)}>עותק נוסף לספר הקיים</button>
          <button disabled={busy} onclick={() => act(d, { action: 'ignore' }, 'הכפול לא ייובא')}>התעלמות</button>
        </div>
      </div>
    {/each}
  {/if}

  {#if covers.length}
    <p class="muted">{covers.length} עטיפות ממתינות להורדה (שלב 5).</p>
  {/if}
  {#if !items.length}<p class="muted">אין פריטים בתור.</p>{/if}
</div>

<style>
  .page { flex: 1; overflow: auto; padding: 12px 20px 40px; max-width: 1100px; }
  .top { display: flex; gap: 14px; align-items: center; }
  .top h2 { margin: 0; }
  .msg { color: var(--accent); }
  .card { border: 1px solid var(--line); background: var(--panel); border-radius: 8px; padding: 10px 12px; margin: 10px 0; }
  .head { display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; }
  .books { display: flex; gap: 8px; flex-wrap: wrap; font-size: 13px; }
  .link { border: none; background: none; padding: 0; color: var(--accent); cursor: pointer; }
  .actions, .search { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
  .search input { width: 240px; }
  h3 { margin: 22px 0 4px; font-size: 16px; }
</style>
