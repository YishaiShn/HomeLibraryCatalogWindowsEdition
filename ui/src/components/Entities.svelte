<!--
  Entities.svelte – ניהול סופרים, מתרגמים, עורכים והוצאות (תוכנית האב, סעיף 4.5).

  משמאל לימין: לשוניות לסוג הישות, חיפוש ורשימה (שם ראשי, שמות נוספים
  באפור, מספר ספרים). בחירת ישות פותחת לוח עם:
    • השמות – תיקון כתיב (✎), הפיכה לשם הראשי (★), מחיקת שם (✕, רק שם
      שאינו בשימוש ואינו האחרון), הוספת שם נוסף.
    • הספרים של הישות (לחיצה פותחת ספר).
    • פעולות מנהל: מיזוג לתוך ישות אחרת (בוחרים מההשלמה), פיצול (מסמנים
      שמות → הם והספרים שקושרו דרכם עוברים לישות חדשה), מחיקה (רק בלי ספרים).
  כל פעולה מרעננת את הרשימה ואת טבלת הספרים.
-->
<script lang="ts">
  import { api, explain } from '../lib/api';
  import { can, openBook, reloadRows } from '../lib/state.svelte';
  import type { EntityListItem, EntityPage, PersonInput } from '../lib/types';
  import EntityPicker from './EntityPicker.svelte';

  const KINDS = [['author', 'סופרים'], ['translator', 'מתרגמים'], ['editor', 'עורכים'], ['publisher', 'הוצאות']] as const;

  let kind: string = $state('author');
  let q = $state('');
  let list: EntityListItem[] = $state([]);
  let total = $state(0);
  let page: EntityPage | null = $state(null);
  let error = $state('');
  let newName = $state('');
  let mergeTarget: PersonInput[] = $state([]);
  let splitIds: number[] = $state([]);
  let timer: ReturnType<typeof setTimeout> | undefined;

  // טעינת הרשימה מחדש כשמשתנים הסוג או החיפוש (עם השהיה קצרה בהקלדה)
  $effect(() => {
    const k = kind, text = q;
    clearTimeout(timer);
    timer = setTimeout(() => loadList(k, text), 200);
  });

  /** טוענת את הרשימה (200 הראשונות שתואמות לחיפוש). */
  async function loadList(k: string, text: string): Promise<void> {
    try {
      const res = await api.entityList(k, text);
      if (k !== kind) return;
      list = res.items;
      total = res.total;
    } catch (e) {
      error = explain(e);
    }
  }

  /** פותחת ישות בלוח הפרטים. */
  async function select(code: string): Promise<void> {
    error = '';
    splitIds = [];
    mergeTarget = [];
    page = await api.entity(kind, code);
  }

  /** מריצה פעולה, מציגה שגיאה אם נכשלה, ומרעננת לוח, רשימה וטבלה. */
  async function run(fn: () => Promise<unknown>, reopen: string | null = page?.code ?? null): Promise<void> {
    error = '';
    try {
      await fn();
      if (reopen) page = await api.entity(kind, reopen); else page = null;
      loadList(kind, q);
      reloadRows();
    } catch (e) {
      error = explain(e);
    }
  }

  /** תיקון כתיב של שם. */
  function rename(id: number, current: string): void {
    const v = prompt('הכתיב הנכון:', current);
    if (v && v.trim() && v.trim() !== current) run(() => api.editName(kind, page!.code, id, { name: v.trim() }));
  }

  /** שם נוסף לישות. */
  function addName(): void {
    const v = newName.trim();
    if (!v) return;
    newName = '';
    run(() => api.addName(kind, page!.code, v));
  }

  /** מיזוג הישות הפתוחה לתוך הישות שנבחרה בהשלמה. */
  function merge(): void {
    const t = mergeTarget[0];
    if (!page || !t || typeof t === 'string' || !t.code) { error = 'בחרו את הרשומה שאליה ממזגים מתוך ההשלמה'; return; }
    if (t.code === page.code) { error = 'אי אפשר למזג רשומה לעצמה'; return; }
    if (!confirm(`למזג את ${page.code} לתוך ${t.code} (${t.name})? כל השמות והספרים יעברו, ו-${page.code} יימחק.`)) return;
    run(() => api.mergeEntities(kind, page!.code, t.code), t.code);
  }

  /** פיצול: השמות המסומנים עוברים לרשומה חדשה. */
  async function split(): Promise<void> {
    if (!page || !splitIds.length) return;
    if (!confirm('השמות המסומנים, והספרים שקושרו דרכם, יעברו לרשומה חדשה. להמשיך?')) return;
    try {
      const res = await api.splitEntity(kind, page.code, splitIds);
      await run(async () => {}, res.code);
    } catch (e) {
      error = explain(e);
    }
  }

  /** מחיקת ישות בלי ספרים. */
  function remove(): void {
    if (page && confirm(`למחוק את ${page.code}?`)) run(() => api.deleteEntity(kind, page!.code), null);
  }

  /** רשומה חדשה (בלי ספר). */
  async function create(): Promise<void> {
    const v = prompt('שם:', q);
    if (!v?.trim()) return;
    try {
      const res = await api.createEntity(kind, v.trim());
      loadList(kind, q);
      select(res.code);
    } catch (e) {
      error = explain(e);
    }
  }
</script>

<div class="wrap">
  <aside>
    <div class="tabs">
      {#each KINDS as [k, label] (k)}
        <button class:on={kind === k} onclick={() => { kind = k; page = null; }}>{label}</button>
      {/each}
    </div>
    <div class="searchrow">
      <input type="search" placeholder="חיפוש לפי כל שם…" bind:value={q} />
      {#if can('entity.add')}<button onclick={create} title="רשומה חדשה">+</button>{/if}
    </div>
    <div class="muted small">{total.toLocaleString('he')} רשומות{total > list.length ? ` (מוצגות ${list.length})` : ''}</div>
    <ul class="list">
      {#each list as it (it.code)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
        <li class:on={page?.code === it.code} onclick={() => select(it.code)}>
          <span class="name">{it.name}</span>
          {#if it.others.length}<span class="muted others">{it.others.join(' · ')}</span>{/if}
          <span class="count" class:zero={!it.books}>{it.books}</span>
        </li>
      {/each}
    </ul>
  </aside>

  <section class="detail">
    {#if error}<p class="err">{error}</p>{/if}
    {#if page}
      <h1>{page.names.find((n) => n.primary)?.name ?? page.names[0]?.name} <span class="muted code">{page.code}</span></h1>

      <h3>שמות</h3>
      <table class="names"><tbody>
        {#each page.names as n (n.id)}
          <tr>
            {#if can('entity.split')}<td><input type="checkbox" title="לפיצול" checked={splitIds.includes(n.id)}
              onchange={(e) => (splitIds = (e.currentTarget as HTMLInputElement).checked ? [...splitIds, n.id] : splitIds.filter((x) => x !== n.id))} /></td>{/if}
            <td class:primary={n.primary}>{n.name}</td>
            <td class="muted">{n.language ?? ''}{n.primary ? ' · ראשי' : ''}</td>
            <td class="ops">
              {#if can('entity.edit')}
                <button onclick={() => rename(n.id, n.name)} title="תיקון כתיב">✎</button>
                {#if !n.primary}<button onclick={() => run(() => api.editName(kind, page!.code, n.id, { primary: true }))} title="להפוך לשם הראשי">★</button>{/if}
                {#if page.names.length > 1}<button onclick={() => run(() => api.deleteName(kind, page!.code, n.id))} title="מחיקת השם">✕</button>{/if}
              {/if}
            </td>
          </tr>
        {/each}
      </tbody></table>
      {#if can('entity.edit')}
        <div class="row"><input placeholder="שם נוסף (למשל באנגלית)" bind:value={newName} onkeydown={(e) => e.key === 'Enter' && addName()} /><button onclick={addName}>הוספת שם</button></div>
      {/if}

      <h3>ספרים ({page.books.length})</h3>
      <ul class="books">
        {#each page.books as b (b.id)}
          <!-- svelte-ignore a11y_click_events_have_key_events -->
          <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
          <li onclick={() => openBook(b.id)}>{b.title} <span class="muted">{b.year ?? ''}</span></li>
        {/each}
      </ul>

      {#if can('entity.merge') || can('entity.split') || can('entity.delete')}
        <h3>פעולות מנהל</h3>
        {#if can('entity.merge')}
          <div class="row"><span>מיזוג לתוך:</span><div class="grow"><EntityPicker {kind} single bind:value={mergeTarget} /></div><button onclick={merge}>מיזוג</button></div>
        {/if}
        {#if can('entity.split')}
          <div class="row"><button disabled={!splitIds.length || splitIds.length === page.names.length} onclick={split}>פיצול השמות המסומנים לרשומה חדשה</button></div>
        {/if}
        {#if can('entity.delete')}
          <div class="row"><button class="danger" disabled={page.books.length > 0} onclick={remove} title={page.books.length ? 'יש ספרים – אפשר למזג במקום' : ''}>מחיקת הרשומה</button></div>
        {/if}
      {/if}
    {:else}
      <p class="muted">בחרו רשומה מהרשימה.</p>
    {/if}
  </section>
</div>

<style>
  .wrap { flex: 1; display: flex; min-height: 0; }
  aside { flex: 0 0 380px; display: flex; flex-direction: column; border-inline-end: 1px solid var(--line); padding: 10px; gap: 6px; min-height: 0; }
  .tabs { display: flex; gap: 4px; }
  .tabs button.on { background: var(--accent-weak); border-color: var(--accent); }
  .searchrow { display: flex; gap: 4px; } .searchrow input { flex: 1; }
  .small { font-size: 12px; }
  .list { list-style: none; margin: 0; padding: 0; overflow: auto; flex: 1; }
  .list li { display: flex; gap: 6px; align-items: baseline; padding: 4px 6px; border-radius: 4px; cursor: pointer; }
  .list li:hover { background: var(--row-hover); } .list li.on { background: var(--sel); }
  .name { white-space: nowrap; }
  .others { font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }
  .count { margin-inline-start: auto; font-size: 12px; background: var(--accent-weak); border-radius: 8px; padding: 0 6px; }
  .count.zero { background: none; color: var(--muted); }
  .detail { flex: 1; overflow: auto; padding: 14px 22px; max-width: 760px; }
  h1 { font-size: 22px; margin: 0 0 8px; } .code { font-size: 13px; font-weight: 400; }
  h3 { font-size: 15px; margin: 18px 0 6px; border-top: 1px solid var(--line); padding-top: 10px; }
  .names td { padding: 3px 8px 3px 0; } .primary { font-weight: 600; }
  .ops button { padding: 0 6px; }
  .row { display: flex; gap: 8px; align-items: center; margin: 6px 0; } .grow { flex: 1; }
  .books { list-style: none; padding: 0; margin: 0; columns: 2; }
  .books li { cursor: pointer; padding: 2px 0; } .books li:hover { text-decoration: underline; }
  .err { color: var(--danger); }
  .danger { color: var(--danger); border-color: var(--danger); }
</style>
