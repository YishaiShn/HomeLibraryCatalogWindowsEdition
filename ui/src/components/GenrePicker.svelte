<!--
  GenrePicker.svelte – בחירת ז'אנרים לספר (תוכנית האב, סעיף 4.6).

  הז'אנרים הנבחרים מוצגים כשבבים בצבע הז'אנר; הראשון הוא הז'אנר הראשי
  (מסומן ★, ואפשר להקדים כל ז'אנר ב-↑). מקלידים → רשימה מסוננת מכל העץ,
  כל שורה עם הנתיב המלא ("ספרות יפה › מתח ובלש"). אם אין ז'אנר בשם שהוקלד
  מופיעה האפשרות "+ ז'אנר חדש"; השרת ייצור אותו בשמירה (genre.add).

  Props:
    value  רשימת שמות ז'אנרים (bindable); הראשון ראשי.
-->
<script lang="ts">
  import { normalize } from '../lib/text';
  import { app, genrePath } from '../lib/state.svelte';

  let { value = $bindable([]) }: { value: string[] } = $props();

  let text = $state('');
  let open = $state(false);
  let active = $state(0);

  /** ז'אנרים שתואמים לטקסט (לפי שם עברי, אנגלי או נתיב) ושעוד לא נבחרו. */
  const matches = $derived.by(() => {
    const q = normalize(text);
    return app.genres
      .filter((g) => !value.includes(g.name))
      .filter((g) => !q || normalize(`${g.name} ${g.name_en ?? ''} ${genrePath(g.id)}`).includes(q))
      .slice(0, 40);
  });

  /** האם הטקסט שהוקלד הוא שם של ז'אנר קיים. */
  const exists = $derived(app.genres.some((g) => normalize(g.name) === normalize(text) || normalize(g.name_en ?? '') === normalize(text)));

  /** צבע של ז'אנר לפי שם (לשבב). */
  function color(name: string): string | null {
    return app.genres.find((g) => g.name === name)?.color ?? null;
  }

  /** מוסיפה ז'אנר לרשימה. */
  function add(name: string): void {
    if (!name.trim() || value.includes(name)) return;
    value = [...value, name.trim()];
    text = '';
    active = 0;
  }

  /** מסירה ז'אנר. */
  function remove(i: number): void {
    value = value.filter((_, j) => j !== i);
  }

  /** הופכת ז'אנר לראשי (מעבירה לראש הרשימה). */
  function makePrimary(i: number): void {
    value = [value[i], ...value.filter((_, j) => j !== i)];
  }

  /** מקלדת: חצים, Enter בוחר (או יוצר חדש), Esc סוגר. */
  function onKey(e: KeyboardEvent): void {
    const total = matches.length + (text.trim() && !exists ? 1 : 0);
    if (e.key === 'ArrowDown') { e.preventDefault(); open = true; active = Math.min(active + 1, total - 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(active - 1, 0); }
    else if (e.key === 'Enter') {
      e.preventDefault();
      if (active < matches.length && matches[active]) add(matches[active].name);
      else if (text.trim()) add(text.trim());
    } else if (e.key === 'Backspace' && !text && value.length) remove(value.length - 1);
    else if (e.key === 'Escape') { open = false; e.stopPropagation(); }
  }
</script>

<div class="picker">
  {#each value as g, i (g)}
    <span class="chip" style:border-color={color(g)} title={i === 0 ? "ז'אנר ראשי" : ''}>
      {#if i === 0}★{:else}<button class="mini" onclick={() => makePrimary(i)} title="להפוך לראשי">↑</button>{/if}
      {g}
      <button class="mini" onclick={() => remove(i)} title="הסרה">✕</button>
    </span>
  {/each}
  <span class="field">
    <input bind:value={text} onkeydown={onKey} onfocus={() => (open = true)} oninput={() => { open = true; active = 0; }}
      onblur={() => setTimeout(() => (open = false), 150)} placeholder={value.length ? '' : "ז'אנר…"} />
    {#if open}
      <ul class="menu">
        {#each matches as g, i (g.id)}
          <!-- svelte-ignore a11y_click_events_have_key_events -->
          <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
          <li class:on={i === active} onmousedown={(e) => { e.preventDefault(); add(g.name); }}>
            {#if g.color}<span class="dot" style:background={g.color}></span>{/if}
            <span>{genrePath(g.id)}</span><span class="muted small">{g.count}</span>
          </li>
        {/each}
        {#if text.trim() && !exists}
          <!-- svelte-ignore a11y_click_events_have_key_events -->
          <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
          <li class:on={active === matches.length} onmousedown={(e) => { e.preventDefault(); add(text.trim()); }}>+ ז'אנר חדש: <b>{text.trim()}</b></li>
        {/if}
      </ul>
    {/if}
  </span>
</div>

<style>
  .picker { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; border: 1px solid var(--line); border-radius: 6px;
    padding: 3px; background: var(--panel); min-height: 32px; }
  .chip { display: inline-flex; gap: 4px; align-items: center; background: var(--accent-weak); border: 2px solid transparent;
    border-radius: 12px; padding: 0 8px; font-size: 13px; }
  .mini { border: none; background: none; padding: 0 2px; font-size: 11px; color: var(--muted); }
  .field { position: relative; flex: 1; min-width: 120px; }
  .field input { border: none; width: 100%; outline: none; padding: 3px 4px; }
  .menu { position: absolute; top: 100%; inset-inline-start: 0; z-index: 30; list-style: none; margin: 2px 0 0; padding: 4px 0;
    background: var(--panel); border: 1px solid var(--line); border-radius: 6px; box-shadow: 0 6px 18px rgba(0,0,0,.15);
    min-width: 300px; max-height: 320px; overflow: auto; }
  .menu li { padding: 4px 10px; cursor: pointer; display: flex; gap: 6px; align-items: center; }
  .menu li.on, .menu li:hover { background: var(--sel); }
  .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
  .small { font-size: 11px; margin-inline-start: auto; }
</style>
