<!--
  ColumnMenu.svelte – תפריט העמודות: סימון אילו עמודות מוצגות, הזזה
  למעלה/למטה בסדר, ואיפוס לברירת המחדל. כל שינוי נשמר להעדפות הפרופיל.
-->
<script lang="ts">
  import { COLUMN_BY_KEY, COLUMNS, DEFAULT_VISIBLE } from '../lib/columns';
  import { app, persistPrefs } from '../lib/state.svelte';

  let { onclose }: { onclose: () => void } = $props();

  /** מזיזה עמודה מקום אחד (delta = -1 למעלה, +1 למטה). */
  function move(i: number, delta: number): void {
    const j = i + delta;
    if (j < 0 || j >= app.columns.length) return;
    const list = [...app.columns];
    [list[i], list[j]] = [list[j], list[i]];
    app.columns = list;
    persistPrefs();
  }

  /** מחזירה את העמודות לברירת המחדל. */
  function reset(): void {
    app.columns = [
      ...DEFAULT_VISIBLE.map((k) => ({ key: k, visible: true, width: COLUMN_BY_KEY[k].width })),
      ...COLUMNS.filter((c) => !DEFAULT_VISIBLE.includes(c.key)).map((c) => ({ key: c.key, visible: false, width: c.width })),
    ];
    persistPrefs();
  }
</script>

<div class="menu">
  <div class="top">
    <strong>עמודות</strong>
    <button onclick={() => app.columns.forEach((c) => (c.visible = true))}>הכול</button>
    <button onclick={reset}>איפוס</button>
    <button onclick={onclose}>סגירה</button>
  </div>
  <ul>
    {#each app.columns as c, i (c.key)}
      <li>
        <label><input type="checkbox" bind:checked={c.visible} onchange={persistPrefs} /> {COLUMN_BY_KEY[c.key]?.label}</label>
        <span>
          <button onclick={() => move(i, -1)} disabled={i === 0} title="למעלה">↑</button>
          <button onclick={() => move(i, 1)} disabled={i === app.columns.length - 1} title="למטה">↓</button>
        </span>
      </li>
    {/each}
  </ul>
</div>

<style>
  .menu { position: absolute; z-index: 10; top: 96px; right: 12px; width: 280px; max-height: 70vh; overflow: auto;
    background: var(--panel); border: 1px solid var(--line); border-radius: 8px; box-shadow: 0 6px 24px rgba(0,0,0,.12); padding: 8px; }
  .top { display: flex; gap: 6px; align-items: center; margin-bottom: 6px; }
  .top strong { flex: 1; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { display: flex; justify-content: space-between; align-items: center; padding: 2px 0; }
  li button { padding: 0 6px; }
</style>
