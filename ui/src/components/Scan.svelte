<!--
  Scan.svelte – סריקה רציפה וטיוטות (תוכנית האב, 5.4).

  שדה הסריקה למעלה מקבל את הפוקוס תמיד: סורק ה-USB "מקליד" את הברקוד
  ולוחץ Enter, הטיוטה נוצרת מיד והשדה מתרוקן ומוכן לספר הבא – בלי לגעת
  במקלדת. לחיצה על אזור ריק בדף מחזירה את הפוקוס לשדה; כשהשדה לא בפוקוס
  (למשל בזמן תיקון טיוטה) מופיע "לחצו כאן כדי לסרוק".

  "שייך ל" נבחר מראש לכל הסריקות (אני / משותף / פרופיל אחר).

  "ספר מצילום עמוד…" – ספר בלי ברקוד (או כשרוצים גם מהדורה והדפסה): צילום של
  עמוד הקרדיטים נקרא עם AI והופך לטיוטה (לפי ה-ISBN שבעמוד, אם יש).

  מתחת: הטיוטות הפתוחות (DraftCard), מהחדשה לישנה, עם סינון לפי מצב ו"אישור
  כל הטיוטות בביטחון גבוה". הרשימה מתרעננת כל 2 שניות כל עוד יש טיוטות
  שמחכות לחיפוש. טיוטות של ייבוא קובץ מוצגות כאן גם הן (עם שם הקובץ).

  Props:
    jobId – להציג רק טיוטות של ייבוא אחד (ממסך הייבוא); בלי – הכול.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api, explain } from '../lib/api';
  import { app, reloadRows } from '../lib/state.svelte';
  import type { Draft } from '../lib/types';
  import DraftCard from './DraftCard.svelte';
  import PageScan from './PageScan.svelte';

  let { jobId = undefined }: { jobId?: number } = $props();

  let code = $state('');
  let input: HTMLInputElement | undefined = $state();
  let focused = $state(false);
  let drafts: Draft[] = $state([]);
  let filter = $state('all');
  let owner = $state('me');
  let message = $state('');
  let error = $state('');
  let last: string[] = $state([]);
  let showPage = $state(false);

  const FILTERS: [string, string][] = [['all', 'הכול'], ['ready', 'מוכנות'], ['queued', 'בחיפוש'],
    ['not_found', 'לא נמצאו'], ['exists', 'כבר בקטלוג'], ['error', 'שגיאה']];

  const shown = $derived(filter === 'all' ? drafts : drafts.filter((d) => d.status === filter));
  const counts = $derived(Object.fromEntries(FILTERS.map(([k]) => [k, k === 'all' ? drafts.length : drafts.filter((d) => d.status === k).length])));

  onMount(() => {
    load();
    input?.focus();
    const t = setInterval(() => { if (drafts.some((d) => d.status === 'queued' || d.status === 'error')) load(); }, 2000);
    return () => clearInterval(t);
  });

  /** טוענת את הטיוטות. */
  async function load(): Promise<void> {
    try {
      drafts = await api.drafts(jobId);
    } catch (e) {
      error = explain(e);
    }
  }

  /** "שייך ל" לפי הבחירה (null = אני; [] = משותף; [id] = פרופיל). */
  function owners(): number[] | null {
    if (owner === 'me') return null;
    if (owner === 'shared') return [];
    return [Number(owner)];
  }

  /** Enter בשדה הסריקה: טיוטה חדשה, ריקון השדה, והשדה מוכן לבא. */
  async function submit(): Promise<void> {
    const c = code.trim();
    code = '';
    if (!c) return;
    error = '';
    try {
      const d = await api.scan(c, owners());
      last = [c, ...last].slice(0, 5);
      message = d.status === 'exists' ? `${c} – כבר בקטלוג` : `${c} – נוסף לטיוטות`;
      await load();
    } catch (e) {
      error = `${c}: ${explain(e)}`;
    }
    input?.focus();
  }

  /** לחיצה על אזור ריק בדף מחזירה את הפוקוס לשדה הסריקה. */
  function refocus(e: MouseEvent): void {
    const t = e.target as HTMLElement;
    if (!t.closest('input, textarea, select, button, a')) input?.focus();
  }

  /** אישור גורף. */
  async function approveHigh(): Promise<void> {
    try {
      const r = await api.approveHigh(jobId);
      message = `נוספו ${r.approved} ספרים`;
      await load();
      reloadRows();
    } catch (e) {
      error = explain(e);
    }
  }
</script>

{#if showPage}<PageScan mode="new" owners={owners()} onclose={(changed) => { showPage = false; if (changed) { message = 'נוצרה טיוטה מצילום העמוד'; load(); } input?.focus(); }} />{/if}

<!-- svelte-ignore a11y_click_events_have_key_events -->
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="page" onclick={refocus}>
  {#if jobId === undefined}
    <div class="scanbox" class:focused>
      <input bind:this={input} bind:value={code} onkeydown={(e) => e.key === 'Enter' && (e.preventDefault(), submit())}
        onfocus={() => (focused = true)} onblur={() => (focused = false)} class="ltr" placeholder="סורקים ברקוד…" autocomplete="off" />
      <span class="state">{focused ? '● מוכן לסריקה' : 'לחצו כאן כדי לסרוק'}</span>
      <button onclick={() => (showPage = true)} title="ספר בלי ברקוד, או כשרוצים גם מהדורה והדפסה: צילום של עמוד הקרדיטים, נקרא עם AI">ספר מצילום עמוד…</button>
      <label>שייך ל
        <select bind:value={owner}>
          <option value="me">{app.user?.name} (אני)</option>
          <option value="shared">משותף לכל הבית</option>
          {#each app.users.filter((u) => u.id !== app.user?.id) as u (u.id)}<option value={String(u.id)}>{u.name}</option>{/each}
        </select>
      </label>
    </div>
    {#if last.length}<p class="muted small ltr">{last.join(' · ')}</p>{/if}
  {/if}
  {#if message}<p class="ok">{message}</p>{/if}
  {#if error}<p class="err">{error}</p>{/if}

  <div class="bar">
    {#each FILTERS as [k, label] (k)}
      <button class:on={filter === k} onclick={() => (filter = k)}>{label} <span class="muted">{counts[k]}</span></button>
    {/each}
    <span class="spacer"></span>
    <button class="primary" disabled={!drafts.some((d) => d.status === 'ready' && d.confidence === 'high')} onclick={approveHigh}>
      אישור כל הטיוטות בביטחון גבוה
    </button>
  </div>

  {#each shown as d (d.id)}
    <DraftCard draft={d} onchange={load} />
  {/each}
  {#if !shown.length}<p class="muted">אין טיוטות{filter !== 'all' ? ' במצב הזה' : ''}.</p>{/if}
</div>

<style>
  .page { flex: 1; overflow: auto; padding: 14px 22px 40px; max-width: 1000px; }
  .scanbox { display: flex; gap: 12px; align-items: center; padding: 12px; border: 2px dashed var(--line); border-radius: 10px; }
  .scanbox.focused { border-color: var(--accent); background: var(--accent-weak); }
  .scanbox input { font-size: 20px; width: 260px; padding: 6px 10px; }
  .state { font-weight: 600; }
  .scanbox.focused .state { color: var(--accent); }
  .scanbox label { margin-inline-start: auto; display: flex; gap: 6px; align-items: center; }
  .bar { display: flex; gap: 4px; align-items: center; margin: 12px 0 4px; flex-wrap: wrap; }
  .bar button.on { background: var(--accent-weak); border-color: var(--accent); }
  .spacer { flex: 1; } .small { font-size: 12px; }
  .ok { color: var(--accent); } .err { color: var(--danger); }
</style>
