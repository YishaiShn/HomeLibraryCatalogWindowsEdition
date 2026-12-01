<!--
  TopBar.svelte – הסרגל העליון: ניווט בין המסכים, בחירת תצוגה (כל הספרים
  שבבית / הספרים שלי / משותפים / לפי בעלים), חיפוש, תצוגות שמורות, מתג
  "שורה לכל עותק", מונה התור "לאישור", סריקה (עם מונה הטיוטות), הוספת ספר,
  תפריט "עוד" (ייבוא ברקודים, אנשים והוצאות, ז'אנרים, קבלות, סטטיסטיקה,
  ספקים ו-AI, ולמנהל – מפתחות API), ייצוא (ExportDialog) והחלפת פרופיל.
  מהדורת Windows: אין Notion.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { app, applyView, backToTable, can, leave, persistPrefs, refreshDraftBadge, saveView, table } from '../lib/state.svelte';
  import ExportDialog from './ExportDialog.svelte';

  let exporting = $state(false);
  let menu = $state(false);

  /** המסכים בתפריט "עוד": [מסך, תווית, למי] ('admin' = מנהל בלבד). */
  const MORE: [string, string, string][] = [
    ['import', 'ייבוא ברקודים', 'all'], ['entities', 'אנשים והוצאות', 'all'], ['genres', "ז'אנרים", 'all'],
    ['receipts', 'קבלות', 'all'], ['stats', 'סטטיסטיקה', 'all'], ['lookup', 'ספקים ו-AI', 'all'],
    ['keys', 'מפתחות API', 'admin'],
  ];

  // מונה הטיוטות מתעדכן כל דקה (העובד ממלא טיוטות ברקע)
  onMount(() => {
    const t = setInterval(refreshDraftBadge, 60_000);
    return () => clearInterval(t);
  });

  /** מחליפה תצוגה ושומרת אותה בהעדפות הפרופיל. */
  function setView(v: string): void {
    app.view = v;
    persistPrefs();
  }

  /** שואלת שם ושומרת את מצב הטבלה הנוכחי כתצוגה. */
  function onSaveView(): void {
    const name = prompt('שם לתצוגה:');
    if (name?.trim()) saveView(name.trim());
  }

  /** מחילה תצוגה שמורה שנבחרה ברשימה. */
  function onPickView(e: Event): void {
    const sel = e.currentTarget as HTMLSelectElement;
    const v = app.savedViews.find((x) => x.name === sel.value);
    if (v) applyView(v);
    sel.value = '';
  }
</script>

<header>
  <nav>
    <button class:on={app.screen === 'table' || app.screen === 'book'} onclick={() => (app.screen === 'book' ? backToTable() : (app.screen = 'table'))}>ספרים</button>
    <button class:on={app.screen === 'review'} onclick={() => (app.screen = 'review')}>
      לאישור {#if app.reviewCount}<span class="badge">{app.reviewCount}</span>{/if}
    </button>
    {#if can('book.add')}
      <button class:on={app.screen === 'scan'} onclick={() => (app.screen = 'scan')} title="סריקה רציפה בסורק וטיוטות">
        סריקה {#if app.draftCount}<span class="badge info">{app.draftCount}</span>{/if}
      </button>
      <button class="add" class:on={app.screen === 'add'} onclick={() => (app.screen = 'add')}>+ ספר</button>
    {/if}
    <span class="more">
      <button class:on={MORE.some(([k]) => k === app.screen)} onclick={() => (menu = !menu)}>
        {MORE.find(([k]) => k === app.screen)?.[1] ?? 'עוד'} ▾
      </button>
      {#if menu}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div class="menu" onclick={() => (menu = false)}>
          {#each MORE.filter(([, , who]) => who !== 'admin' || app.user?.role === 'admin').filter(([k]) => k !== 'import' || can('book.add')) as [k, label] (k)}
            <button class:on={app.screen === k} onclick={() => (app.screen = k as typeof app.screen)}>
              {label}
            </button>
          {/each}
        </div>
      {/if}
    </span>
  </nav>

  {#if app.screen === 'table'}
    <select value={app.view} onchange={(e) => setView((e.currentTarget as HTMLSelectElement).value)}>
      <option value="all">כל הספרים שבבית</option>
      <option value="mine">הספרים שלי</option>
      <option value="shared">משותפים לכל הבית</option>
      {#each app.users.filter((u) => u.id !== app.user?.id) as u (u.id)}
        <option value={`owner:${u.id}`}>של {u.name}</option>
      {/each}
    </select>
    <input class="search" type="search" placeholder="חיפוש: שם, מחבר, הוצאה, ISBN…" bind:value={app.search} />
    <span class="muted count">{table.rows.length.toLocaleString('he')} {app.perCopy ? 'עותקים' : 'ספרים'}</span>
    <label class="toggle"><input type="checkbox" bind:checked={app.perCopy} onchange={persistPrefs} /> שורה לכל עותק</label>
    <select onchange={onPickView} title="תצוגות שמורות">
      <option value="">תצוגות שמורות…</option>
      {#each app.savedViews as v (v.name)}<option value={v.name}>{v.name}</option>{/each}
    </select>
    <button onclick={onSaveView}>שמור תצוגה</button>
    {#if can('export.self')}<button onclick={() => (exporting = true)}>ייצוא…</button>{/if}
  {/if}

  <span class="spacer"></span>
  <button class="who" onclick={leave} title="החלפת פרופיל">{app.user?.name} ⇄</button>
</header>

<svelte:window onclick={(e) => { if (menu && !(e.target as HTMLElement).closest('.more')) menu = false; }} />

{#if exporting}<ExportDialog onclose={() => (exporting = false)} />{/if}

<style>
  header { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-bottom: 1px solid var(--line);
    background: var(--panel); flex-wrap: wrap; }
  nav { display: flex; gap: 4px; }
  nav button.on { background: var(--accent-weak); border-color: var(--accent); }
  .add { font-weight: 600; }
  .more { position: relative; }
  .menu { position: absolute; top: 110%; inset-inline-start: 0; z-index: 40; background: var(--panel); border: 1px solid var(--line);
    border-radius: 8px; box-shadow: 0 8px 24px rgba(0,0,0,.15); display: flex; flex-direction: column; min-width: 170px; padding: 4px; }
  .menu button { border: none; text-align: start; background: none; padding: 6px 10px; border-radius: 4px; }
  .menu button:hover, .menu button.on { background: var(--accent-weak); }
  .badge.info { background: var(--accent); }
  .badge { background: var(--danger); color: #fff; border-radius: 9px; padding: 0 6px; font-size: 12px; margin-inline-start: 4px; }
  .search { width: 280px; }
  .count { font-size: 13px; }
  .toggle { display: flex; align-items: center; gap: 4px; font-size: 13px; }
  .spacer { flex: 1; }
</style>
