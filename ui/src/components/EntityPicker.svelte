<!--
  EntityPicker.svelte – שדה בחירה של אנשים או הוצאה עם השלמה אוטומטית
  (תוכנית האב, סעיף 4.5).

  כל בחירה מוצגת כ"שבב" (chip). מקלידים שם → מופיעות הצעות מהשרת
  (/api/entities/{kind}): השם שתאם, שאר השמות של אותה ישות באפור ומספר
  הספרים. בחירת הצעה שומרת {code, name} – כלומר "זה האדם הזה, בשם הזה".
  Enter בלי הצעה מסומנת (או "+ חדש") שומר את הטקסט כמחרוזת: השרת יקשר
  לישות אם יש בדיוק אחת בשם הזה, ייצור חדשה אם אין, ויחזיר "עמום" אם יש
  כמה (ואז צריך לבחור מההצעות).

  Props:
    kind      author / translator / editor / publisher
    value     רשימת PersonInput (bindable); לסדר יש משמעות – הראשון ראשי
    single    רק פריט אחד (הוצאה)
    withRole  לכל פריט שדה תפקיד (עורכים)
    placeholder טקסט עזר בשדה
-->
<script lang="ts">
  import { api } from '../lib/api';
  import type { PersonInput, Suggestion } from '../lib/types';

  let { kind, value = $bindable([]), single = false, withRole = false, placeholder = '' }:
    { kind: string; value: PersonInput[]; single?: boolean; withRole?: boolean; placeholder?: string } = $props();

  const ROLES = ['עורך', 'עורך ראשי', 'עורך משנה', 'עורך תרגום', 'ליקוט ועריכה'];

  let text = $state('');
  let suggestions: Suggestion[] = $state([]);
  let active = $state(-1);
  let open = $state(false);
  let seq = 0;

  /** השם להצגה של פריט (מחרוזת או ישות). */
  function label(v: PersonInput): string {
    return typeof v === 'string' ? v : v.name;
  }

  /** מביאה הצעות לטקסט הנוכחי; מתעלמת מתשובות ישנות שהגיעו באיחור. */
  async function fetchSuggestions(): Promise<void> {
    const q = text.trim();
    const my = ++seq;
    if (!q) { suggestions = []; return; }
    try {
      const res = await api.suggest(kind, q);
      if (my === seq) { suggestions = res; active = res.length ? 0 : -1; open = true; }
    } catch { /* השלמה היא עזר; שגיאה לא חוסמת הקלדה */ }
  }

  /** מוסיפה פריט (מחליפה, אם single) ומנקה את השדה. */
  function add(v: PersonInput): void {
    if (withRole && typeof v !== 'string') v = { ...v, role: 'עורך' };
    value = single ? [v] : [...value, v];
    text = '';
    suggestions = [];
    open = false;
  }

  /** בחירת הצעה מההשלמה. */
  function pick(s: Suggestion): void {
    add({ code: s.code, name: s.matched });
  }

  /** מוחקת פריט לפי מיקום. */
  function remove(i: number): void {
    value = value.filter((_, j) => j !== i);
  }

  /** מזיזה פריט צעד אחד קדימה (לראשי). */
  function moveUp(i: number): void {
    if (i === 0) return;
    const next = [...value];
    [next[i - 1], next[i]] = [next[i], next[i - 1]];
    value = next;
  }

  /** קובעת תפקיד לעורך; פריט שהיה מחרוזת הופך לאובייקט בלי code. */
  function setRole(i: number, role: string): void {
    const v = value[i];
    const next = [...value];
    next[i] = typeof v === 'string' ? ({ code: '', name: v, role } as PersonInput) : { ...v, role };
    value = next;
  }

  /** מקלדת: חצים בין ההצעות, Enter בוחר, Backspace בשדה ריק מוחק אחרון, Esc סוגר. */
  function onKey(e: KeyboardEvent): void {
    if (e.key === 'ArrowDown') { e.preventDefault(); active = Math.min(active + 1, suggestions.length); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(active - 1, 0); }
    else if (e.key === 'Enter') {
      e.preventDefault();
      if (open && active >= 0 && active < suggestions.length) pick(suggestions[active]);
      else if (text.trim()) add(text.trim());
    } else if (e.key === 'Backspace' && !text && value.length) remove(value.length - 1);
    else if (e.key === 'Escape') { open = false; e.stopPropagation(); }
  }
</script>

<div class="picker">
  {#each value as v, i (i)}
    <span class="chip" class:new={typeof v === 'string' || !v.code} title={typeof v === 'string' || !v.code ? 'שם חדש / לא מקושר – השרת יקשר או ייצור' : v.code}>
      {#if !single && i > 0}<button class="mini" onclick={() => moveUp(i)} title="הקדמה">↑</button>{/if}
      {label(v)}
      {#if withRole}
        <select value={typeof v === 'string' ? 'עורך' : v.role ?? 'עורך'} onchange={(e) => setRole(i, (e.currentTarget as HTMLSelectElement).value)}>
          {#each ROLES as r}<option>{r}</option>{/each}
        </select>
      {/if}
      <button class="mini" onclick={() => remove(i)} title="הסרה">✕</button>
    </span>
  {/each}
  {#if !single || value.length === 0}
    <span class="field">
      <input bind:value={text} oninput={fetchSuggestions} onkeydown={onKey} onblur={() => setTimeout(() => (open = false), 150)}
        onfocus={() => text && (open = true)} {placeholder} />
      {#if open && text.trim()}
        <ul class="menu">
          {#each suggestions as s, i (s.code)}
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
            <li class:on={i === active} onmousedown={(e) => { e.preventDefault(); pick(s); }}>
              <b>{s.matched}</b>
              {#if s.others.length}<span class="muted"> · {s.others.slice(0, 3).join(' · ')}</span>{/if}
              <span class="muted small">{s.code} · {s.books} ספרים</span>
            </li>
          {/each}
          <!-- svelte-ignore a11y_click_events_have_key_events -->
          <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
          <li class:on={active === suggestions.length} onmousedown={(e) => { e.preventDefault(); add(text.trim()); }}>
            + {suggestions.some((s) => s.exact) ? 'בדיוק הטקסט' : 'חדש'}: <b>{text.trim()}</b>
          </li>
        </ul>
      {/if}
    </span>
  {:else}
    <span></span>
  {/if}
</div>

<style>
  .picker { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; border: 1px solid var(--line); border-radius: 6px;
    padding: 3px; background: var(--panel); min-height: 32px; }
  .chip { display: inline-flex; gap: 4px; align-items: center; background: var(--accent-weak); border-radius: 12px; padding: 1px 8px; font-size: 13px; }
  .chip.new { background: #fff4d6; }
  .chip select { padding: 0 2px; font-size: 12px; }
  .mini { border: none; background: none; padding: 0 2px; font-size: 11px; color: var(--muted); }
  .field { position: relative; flex: 1; min-width: 140px; }
  .field input { border: none; width: 100%; outline: none; padding: 3px 4px; }
  .menu { position: absolute; top: 100%; inset-inline-start: 0; z-index: 30; list-style: none; margin: 2px 0 0; padding: 4px 0;
    background: var(--panel); border: 1px solid var(--line); border-radius: 6px; box-shadow: 0 6px 18px rgba(0,0,0,.15);
    min-width: 280px; max-height: 300px; overflow: auto; }
  .menu li { padding: 4px 10px; cursor: pointer; display: flex; gap: 6px; flex-wrap: wrap; align-items: baseline; }
  .menu li.on, .menu li:hover { background: var(--sel); }
  .small { font-size: 11px; margin-inline-start: auto; }
  @media (prefers-color-scheme: dark) { .chip.new { background: #4a3f1e; } }
</style>
