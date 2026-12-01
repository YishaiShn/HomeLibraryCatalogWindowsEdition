<!--
  Stats.svelte – סטטיסטיקות קריאה (תוכנית האב, סעיף 4.11).

  למעלה: שורה לכל פרופיל (מנהל רואה את כולם, אחר – רק את עצמו): כמה
  ספרים נקראו, סך עמודים, ממוצע ימי קריאה, ממוצע עמודים ליום ובקריאה עכשיו.
  לחיצה על פרופיל (למנהל) מחליפה את הפירוט שמתחת:
    • לפי שנת סיום – טבלה עם עמודת פסים לגודל (ספרים בשנה)
    • לפי ז'אנר – אותו דבר
    • 5 המהירים ו-5 האיטיים ביותר (עמודים ליום); לחיצה פותחת את הספר.
  רק קריאות שהסתיימו נכנסות לממוצעים, ומהירות רק כשיש "עמודים בפועל".
-->
<script lang="ts">
  import { api, explain } from '../lib/api';
  import { dmy } from '../lib/columns';
  import { app, openBook } from '../lib/state.svelte';
  import type { ReadingStatsReply } from '../lib/types';

  let data: ReadingStatsReply | null = $state(null);
  let profileId: number | undefined = $state(app.user?.id);
  let error = $state('');

  // טעינה מחדש כשמחליפים פרופיל
  $effect(() => {
    const id = profileId;
    api.readingStats(id).then((d) => (data = d)).catch((e) => (error = explain(e)));
  });

  const fmt = (v: number | null) => (v == null ? '—' : v.toLocaleString('he'));
  const maxOf = (rows: { finished: number }[]) => Math.max(1, ...rows.map((r) => r.finished));
</script>

<div class="page">
  <h1>סטטיסטיקות קריאה</h1>
  {#if error}<p class="err">{error}</p>{/if}
  {#if data}
    <table class="grid">
      <thead><tr><th>פרופיל</th><th>נקראו</th><th>עמודים</th><th>ממוצע ימים</th><th>עמודים ליום</th><th>בקריאה</th></tr></thead>
      <tbody>
        {#each data.profiles as p (p.id)}
          <tr class:on={p.id === data.detail.id} onclick={() => (profileId = p.id)}>
            <td>{p.name}</td><td>{p.finished}</td><td>{fmt(p.pages)}</td><td>{fmt(p.avg_days)}</td><td>{fmt(p.avg_pages_per_day)}</td><td>{p.in_progress}</td>
          </tr>
        {/each}
      </tbody>
    </table>

    <h2>{data.detail.name}</h2>
    {#if !data.detail.finished}<p class="muted">אין עדיין קריאות שהסתיימו.</p>{/if}

    <div class="cols">
      <section>
        <h3>לפי שנת סיום</h3>
        <table class="grid">
          <thead><tr><th>שנה</th><th>ספרים</th><th></th><th>ממוצע ימים</th><th>עמודים ליום</th></tr></thead>
          <tbody>
            {#each data.detail.by_year as y (y.year)}
              {@const m = maxOf(data.detail.by_year)}
              <tr><td>{y.year}</td><td>{y.finished}</td><td class="barcell"><span class="bar" style:width={`${(y.finished / m) * 100}%`}></span></td>
                <td>{fmt(y.avg_days)}</td><td>{fmt(y.avg_pages_per_day)}</td></tr>
            {/each}
          </tbody>
        </table>
      </section>
      <section>
        <h3>לפי ז'אנר</h3>
        <table class="grid">
          <thead><tr><th>ז'אנר</th><th>ספרים</th><th></th><th>ממוצע ימים</th><th>עמודים ליום</th></tr></thead>
          <tbody>
            {#each data.detail.by_genre as g (g.genre_id)}
              {@const m = maxOf(data.detail.by_genre)}
              <tr><td>{g.genre}</td><td>{g.finished}</td><td class="barcell"><span class="bar" style:width={`${(g.finished / m) * 100}%`}></span></td>
                <td>{fmt(g.avg_days)}</td><td>{fmt(g.avg_pages_per_day)}</td></tr>
            {/each}
          </tbody>
        </table>
      </section>
    </div>

    <div class="cols">
      {#each [['המהירים ביותר', data.detail.fastest], ['האיטיים ביותר', data.detail.slowest]] as const as [title, list] (title)}
        <section>
          <h3>{title}</h3>
          <ol>
            {#each list as e (e.book_id + e.finish_date)}
              <!-- svelte-ignore a11y_click_events_have_key_events -->
              <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
              <li onclick={() => openBook(e.book_id)}><b>{e.title}</b> <span class="muted">{e.pages_per_day} עמ' ליום · {e.days} ימים · {dmy(e.finish_date)}</span></li>
            {/each}
          </ol>
          {#if !list.length}<p class="muted small">אין קריאות עם "עמודים בפועל".</p>{/if}
        </section>
      {/each}
    </div>
  {/if}
</div>

<style>
  .page { flex: 1; overflow: auto; padding: 14px 22px 40px; max-width: 1100px; }
  h1 { font-size: 22px; margin: 0 0 12px; } h2 { font-size: 18px; margin: 22px 0 6px; }
  h3 { font-size: 15px; margin: 14px 0 6px; }
  .grid { border-collapse: collapse; width: 100%; font-size: 13px; }
  .grid th { text-align: start; color: var(--muted); font-weight: 500; border-bottom: 1px solid var(--line); padding: 4px 8px; }
  .grid td { padding: 4px 8px; border-bottom: 1px solid var(--line); }
  tbody tr { cursor: pointer; } tbody tr:hover { background: var(--row-hover); } tr.on { background: var(--sel); }
  .cols { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
  .barcell { width: 30%; } .bar { display: block; height: 10px; background: var(--accent); border-radius: 3px; opacity: .7; }
  ol { padding-inline-start: 20px; margin: 0; } li { cursor: pointer; padding: 2px 0; } li:hover b { text-decoration: underline; }
  .small { font-size: 12px; } .err { color: var(--danger); }
</style>
