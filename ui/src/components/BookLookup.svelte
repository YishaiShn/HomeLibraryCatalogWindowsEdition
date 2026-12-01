<!--
  BookLookup.svelte – "חיפוש פרטים" לספר קיים: השוואה שדה-שדה ואישור (5.3, 5.5).

  שואל את הספקים החינמיים לפי ה-ISBN של הספר (ו-AI – רק בלחיצה על "חיפוש עם
  AI", כי זה עולה כסף). לכל שדה שנמצא: הערך הנוכחי בספר מול הערך שנמצא,
  המקור (עם קישור כשיש), וחלופות מספקים אחרים. מסמנים אילו שדות להחליף,
  ו"החלה" שומרת רק אותם (דרך עריכת הספר הרגילה). שדה שהערך שלו זהה לקיים
  לא מסומן מראש.

  Props:
    book (BookDetail), onclose(changed).
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api, explain } from '../lib/api';
  import type { BookDetail, LookupResult } from '../lib/types';

  let { book, onclose }: { book: BookDetail; onclose: (changed: boolean) => void } = $props();

  const LABELS: Record<string, string> = {
    title: 'שם', subtitle: 'כותר משנה', authors: 'מחבר', translators: 'תרגום', editors: 'עריכה', publisher: 'הוצאה',
    year: 'שנה', edition: 'מהדורה', pages: 'עמודים', language: 'שפה', series: 'סדרה', summary: 'תקציר', genres: "ז'אנר",
  };
  const SOURCE: Record<string, string> = { nli: 'ספרייה לאומית', googlebooks: 'Google', openlibrary: 'Open Library', ai: 'AI', map: 'מיפוי' };

  let res: LookupResult | null = $state(null);
  let chosen: Record<string, unknown> = $state({});
  let use: Record<string, boolean> = $state({});
  let loading = $state(false);
  let error = $state('');

  const text = (v: unknown) => (v == null ? '' : Array.isArray(v) ? v.join(', ') : String(v));

  /** הערך הנוכחי בספר לשדה. */
  function currentOf(f: string): unknown {
    const b = book as unknown as Record<string, unknown>;
    if (f === 'authors' || f === 'translators' || f === 'editors') return (b[f] as { name: string }[]).map((p) => p.name);
    if (f === 'publisher') return book.publisher?.name ?? null;
    return b[f] ?? null;
  }

  onMount(() => run(false));

  /** חיפוש (עם AI או בלי). */
  async function run(ai: boolean): Promise<void> {
    loading = true; error = '';
    try {
      res = await api.bookLookup(book.id, ai);
      for (const [f, v] of Object.entries(res.fields)) {
        chosen[f] = v.value;
        use[f] = text(v.value) !== text(currentOf(f)) && !text(currentOf(f));
      }
    } catch (e) {
      error = explain(e);
    } finally {
      loading = false;
    }
  }

  /** שמירת השדות שסומנו. */
  async function apply(): Promise<void> {
    const patch: Record<string, unknown> = {};
    for (const [f, on] of Object.entries(use)) {
      if (!on) continue;
      const v = chosen[f];
      if (f === 'language') patch.language_code = v;
      else patch[f] = v;
    }
    if (!Object.keys(patch).length) return onclose(false);
    try {
      await api.patchBook(book.id, patch);
      onclose(true);
    } catch (e) {
      error = explain(e);
    }
  }
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && onclose(false)} />

<div class="backdrop">
  <div class="dialog" role="dialog" aria-modal="true">
    <header><h2>חיפוש פרטים – {book.title}</h2><span class="spacer"></span>
      <button disabled={loading} onclick={() => run(true)} title="עולה כסף; נספר בתקרה החודשית">חיפוש עם AI</button>
      <button onclick={() => onclose(false)}>סגירה</button></header>
    {#if !book.isbn}<p class="muted">לספר אין ISBN – הספקים החינמיים מחפשים רק לפי ISBN. אפשר לנסות AI.</p>{/if}
    {#if loading}<p class="muted">מחפש…</p>{/if}
    {#if error}<p class="err">{error}</p>{/if}
    {#if res}
      {#each res.errors as e}<p class="muted small">• {e}</p>{/each}
      {#if res.cost_usd}<p class="muted small">עלות AI: {res.cost_usd.toFixed(3)}$</p>{/if}
      {#if !Object.keys(res.fields).length}<p class="muted">לא נמצא מידע.</p>{/if}
      <table>
        <thead><tr><th></th><th>שדה</th><th>עכשיו</th><th>נמצא</th><th>מקור</th></tr></thead>
        <tbody>
          {#each Object.entries(res.fields) as [f, v] (f)}
            <tr>
              <td><input type="checkbox" bind:checked={use[f]} /></td>
              <th>{LABELS[f] ?? f}</th>
              <td class="cur">{text(currentOf(f)) || '—'}</td>
              <td>
                <span class:same={text(chosen[f]) === text(currentOf(f))}>{text(chosen[f])}</span>
                {#each [{ value: v.value, source: v.source }, ...v.alts] as a (text(a.value) + a.source)}
                  {#if text(a.value) !== text(chosen[f])}<button class="alt" onclick={() => { chosen[f] = a.value; use[f] = true; }}>{text(a.value)}</button>{/if}
                {/each}
              </td>
              <td class="small">{#if res.field_sources?.[f]}<a href={res.field_sources[f]} target="_blank" rel="noreferrer">{SOURCE[v.source] ?? v.source} ↗</a>{:else}{SOURCE[v.source] ?? v.source}{/if}</td>
            </tr>
          {/each}
        </tbody>
      </table>
      <div class="actions"><button class="primary" onclick={apply}>החלת השדות שסומנו</button></div>
    {/if}
  </div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.35); display: flex; align-items: center; justify-content: center; z-index: 50; }
  .dialog { background: var(--panel); border-radius: 10px; padding: 14px 18px; width: min(950px, 95vw); max-height: 88vh; overflow: auto; }
  header { display: flex; gap: 8px; align-items: center; } h2 { margin: 0; font-size: 18px; } .spacer { flex: 1; }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 14px; }
  th, td { text-align: start; padding: 5px 6px; border-bottom: 1px solid var(--line); vertical-align: top; }
  thead th { color: var(--muted); font-weight: 500; font-size: 12px; }
  .cur { color: var(--muted); max-width: 260px; } .same { color: var(--muted); }
  .alt { font-size: 12px; margin: 2px 4px 0 0; padding: 0 6px; border-style: dashed; }
  .actions { margin-top: 12px; } .small { font-size: 12px; } .err { color: var(--danger); }
</style>
