<!--
  DraftCard.svelte – כרטיס של טיוטת ספר אחת (מסריקה או מייבוא ברקודים).

  לפי מצב הטיוטה:
    queued      – "מחפש…" (העובד ברקע ממלא אותה);
    ready       – טבלת שדות: לכל שדה הערך שנבחר (אפשר לתקן), מאיזה ספק הוא
                  (תג), וחלופות מספקים אחרים בלחיצה. מעל – מועמדים לעטיפה
                  (בחירה בלחיצה) ותג ביטחון (גבוה / בינוני / נמוך).
                  פעולות: אישור (יוצר ספר), דילוג, חיפוש חוזר.
    not_found   – לא נמצא בחינם: "חיפוש עם AI" (אם מוגדר), "הוספה ידנית", דילוג.
    exists      – הספר כבר בקטלוג: "עותק נוסף" או דילוג.
    error       – אין חיבור; ינוסה שוב אוטומטית.
  טיוטה שהיא כפילות של טיוטה אחרת (אותו ברקוד פעמיים) מסומנת באזהרה.
  "צילום עמוד…" (PageScan) קורא את עמוד הקרדיטים עם AI: השדות נכנסים לטיוטה
  כמקור "צילום עמוד" (גוברים על הספקים; הקודם נשאר חלופה), ומספר ההדפסה ושנת
  ההדפסה נכנסים לעותק שייווצר. ריחוף על שם שדה מציג את הטקסט כפי שמודפס.

  Props:
    draft     הטיוטה
    onchange  נקרא אחרי כל פעולה (כדי לרענן את הרשימה)
-->
<script lang="ts">
  import { api, explain } from '../lib/api';
  import { app, openBook, reloadRows } from '../lib/state.svelte';
  import type { Draft } from '../lib/types';
  import PageScan from './PageScan.svelte';

  let { draft, onchange }: { draft: Draft; onchange: () => void } = $props();

  const LABELS: Record<string, string> = {
    title: 'שם', subtitle: 'כותר משנה', original_title: 'שם מקורי', authors: 'מחבר', translators: 'תרגום', editors: 'עריכה',
    publisher: 'הוצאה', year: 'שנה', edition: 'מהדורה', printing_number: 'הדפסה', print_year: 'שנת הדפסה', pages: 'עמודים',
    language: 'שפה', original_language: 'שפת מקור', danacode: 'דאנאקוד', series: 'סדרה', series_number: "מס' בסדרה",
    summary: 'תקציר', genres: "ז'אנר",
  };
  const SOURCE: Record<string, string> = { nli: 'ספרייה לאומית', googlebooks: 'Google', openlibrary: 'Open Library', ai: 'AI', map: 'מיפוי', page: 'צילום עמוד' };
  const NUMERIC = new Set(['year', 'pages', 'printing_number', 'print_year']);
  const CONF: Record<string, string> = { high: 'ביטחון גבוה', medium: 'ביטחון בינוני', low: 'ביטחון נמוך' };
  const LIST_FIELDS = new Set(['authors', 'translators', 'editors', 'genres']);

  let edits: Record<string, string> = $state({});
  let cover: string | null = $state(null);
  let busy = $state(false);
  let showPage = $state(false);
  let error = $state('');

  /** ערך שדה לתצוגה ולעריכה (רשימה → מופרד בפסיקים). */
  function text(v: unknown): string {
    if (v == null) return '';
    return Array.isArray(v) ? v.join(', ') : String(v);
  }

  /** הערך הנוכחי בשדה: עריכה, אחרת מה שבטיוטה. */
  function current(f: string): string {
    return f in edits ? edits[f] : text(draft.fields[f]?.value);
  }

  /** העריכות כפי שנשלחות לשרת (רשימות מפוצלות, מספרים כמספרים). */
  function payloadEdits(): Record<string, unknown> {
    const out: Record<string, unknown> = {};
    for (const [f, v] of Object.entries(edits)) {
      if (LIST_FIELDS.has(f)) out[f] = v.split(',').map((x) => x.trim()).filter(Boolean);
      else if (NUMERIC.has(f)) out[f] = v.trim() ? Number(v) : null;
      else out[f] = v.trim() || null;
    }
    if (cover !== null) out.cover_url = cover;
    return out;
  }

  /** מריצה פעולה עם מצב עסוק ושגיאה, ואז מרעננת. */
  async function act(fn: () => Promise<unknown>): Promise<void> {
    busy = true; error = '';
    try {
      await fn();
      onchange();
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }

  const approve = () => act(async () => { await api.approveDraft(draft.id, payloadEdits()); reloadRows(); });
  const addCopy = () => act(async () => { await api.approveDraft(draft.id, { as_copy: true }); reloadRows(); });
  const skip = () => act(() => api.skipDraft(draft.id));
  const retry = (ai: boolean) => act(() => api.retryDraft(draft.id, ai));

  /** "הוספה ידנית": פותחת את טופס הספר החדש (הטיוטה נשארת עד שמדלגים עליה). */
  function manual(): void {
    app.screen = 'add';
  }
</script>

{#if showPage}<PageScan mode="draft" draftId={draft.id} onclose={(changed) => { showPage = false; edits = {}; if (changed) onchange(); }} />{/if}

<article class:ready={draft.status === 'ready'} class:exists={draft.status === 'exists'} class:bad={draft.status === 'not_found' || draft.status === 'error'}>
  <header>
    <span class="code ltr">{draft.code}</span>
    <span class="tag">{draft.kind === 'isbn' ? 'ISBN' : draft.kind === 'page' ? 'צילום עמוד' : 'ברקוד'}</span>
    {#if draft.status === 'queued'}<span class="muted">מחפש…</span>
    {:else if draft.status === 'ready'}<span class="conf {draft.confidence}">{CONF[draft.confidence ?? 'low']}</span>
    {:else if draft.status === 'not_found'}<span class="warn">לא נמצא{draft.ai_used ? ' (גם לא ב-AI)' : ''}</span>
    {:else if draft.status === 'exists'}<span class="warn">כבר בקטלוג</span>
    {:else if draft.status === 'error'}<span class="warn">אין חיבור – ינוסה שוב ({draft.attempts})</span>{/if}
    {#if draft.cost_usd > 0}<span class="muted small">AI: {draft.cost_usd.toFixed(3)}$</span>{/if}
    {#if draft.duplicate_of_draft}<span class="warn small">נסרק פעמיים – עותק נוסף?</span>{/if}
    <span class="spacer"></span>
    {#each Object.entries(draft.sources ?? {}) as [src, url] (src)}
      <a class="src" href={url} target="_blank" rel="noreferrer">{SOURCE[src] ?? src} ↗</a>
    {/each}
  </header>

  {#if draft.status === 'exists' && draft.existing}
    <p>
      <button class="link" onclick={() => openBook(draft.existing!.id)}>{draft.existing.title}</button>
      <span class="muted">{draft.existing.code} · {draft.existing.copies} עותקים</span>
    </p>
    <div class="actions">
      <button class="primary" disabled={busy} onclick={addCopy}>עותק נוסף</button>
      <button disabled={busy} onclick={skip}>דילוג</button>
      <button disabled={busy} onclick={() => (showPage = true)} title="פרטי ההדפסה של העותק החדש מעמוד הקרדיטים">צילום עמוד…</button>
    </div>
    {#if draft.fields.printing_number || draft.fields.print_year}
      <p class="muted small">העותק החדש: הדפסה {draft.fields.printing_number?.value ?? '?'}, {draft.fields.print_year?.value ?? '?'}</p>
    {/if}
  {:else if draft.status === 'ready'}
    <div class="body">
      {#if draft.covers.length}
        <div class="covers">
          {#each draft.covers.slice(0, 4) as c (c.url)}
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
            <img src={c.url} alt="עטיפה" title={SOURCE[c.source] ?? c.source} class:on={(cover ?? draft.covers[0].url) === c.url}
              onclick={() => (cover = c.url)} onerror={(e) => ((e.currentTarget as HTMLImageElement).style.display = 'none')} />
          {/each}
          <button class="mini" onclick={() => (cover = '')} title="בלי עטיפה">בלי</button>
        </div>
      {/if}
      <table>
        <tbody>
          {#each Object.keys(LABELS) as f (f)}
            {#if draft.fields[f] || f === 'title'}
              <tr>
                <th title={draft.page_evidence?.[f] ? `בעמוד: ${draft.page_evidence[f]}` : ''}>{LABELS[f]}</th>
                <td>
                  {#if f === 'language'}
                    <select value={current(f)} onchange={(e) => (edits[f] = (e.currentTarget as HTMLSelectElement).value)}>
                      <option value=""></option>
                      {#each app.languages as l (l.code)}<option value={l.code}>{l.name_he}</option>{/each}
                      {#if current(f) && !app.languages.some((l) => l.code === current(f))}<option value={current(f)}>{current(f)}</option>{/if}
                    </select>
                  {:else if f === 'summary'}
                    <textarea rows="2" value={current(f)} oninput={(e) => (edits[f] = (e.currentTarget as HTMLTextAreaElement).value)}></textarea>
                  {:else}
                    <input value={current(f)} oninput={(e) => (edits[f] = (e.currentTarget as HTMLInputElement).value)} />
                  {/if}
                  {#each draft.fields[f]?.alts ?? [] as a (text(a.value) + a.source)}
                    <button class="alt" onclick={() => (edits[f] = text(a.value))} title={`מ-${SOURCE[a.source] ?? a.source}`}>{text(a.value)}</button>
                  {/each}
                </td>
                <td class="src-cell">
                  {#if draft.fields[f]}
                    {#if draft.field_sources?.[f]}<a href={draft.field_sources[f]} target="_blank" rel="noreferrer">{SOURCE[draft.fields[f].source] ?? draft.fields[f].source} ↗</a>
                    {:else}<span class="muted">{SOURCE[draft.fields[f].source] ?? draft.fields[f].source}</span>{/if}
                  {/if}
                </td>
              </tr>
            {/if}
          {/each}
        </tbody>
      </table>
    </div>
    {#if draft.categories?.length}<p class="muted small">קטגוריות אצל הספקים: {draft.categories.join(' · ')}</p>{/if}
    <div class="actions">
      <button class="primary" disabled={busy || !current('title')} onclick={approve}>אישור והוספה</button>
      <button disabled={busy} onclick={skip}>דילוג</button>
      <button disabled={busy} onclick={() => retry(false)}>חיפוש חוזר</button>
      <button disabled={busy} onclick={() => (showPage = true)} title="מהדורה, הדפסה, שנה, מתרגם – מעמוד הקרדיטים, עם AI">צילום עמוד…</button>
    </div>
    {#if draft.page_notes}<p class="muted small">צילום העמוד: {draft.page_notes}</p>{/if}
  {:else if draft.status === 'not_found'}
    {#each draft.errors as e}<p class="muted small">• {e}</p>{/each}
    <div class="actions">
      <button disabled={busy} onclick={() => retry(true)} title="עולה כסף; נספר בתקרה החודשית">חיפוש עם AI</button>
      <button disabled={busy} onclick={() => (showPage = true)} title="קריאת הפרטים מעמוד הקרדיטים / השער, עם AI">צילום עמוד…</button>
      <button disabled={busy} onclick={manual}>הוספה ידנית</button>
      <button disabled={busy} onclick={skip}>דילוג</button>
    </div>
  {:else if draft.status === 'error'}
    {#each draft.errors as e}<p class="muted small">• {e}</p>{/each}
  {/if}
  {#if error}<p class="err">{error}</p>{/if}
</article>

<style>
  article { border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px; margin: 8px 0; background: var(--panel); }
  article.ready { border-inline-start: 4px solid var(--accent); }
  article.exists { border-inline-start: 4px solid #4a7bd0; }
  article.bad { border-inline-start: 4px solid #e0a100; }
  header { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .code { font-family: ui-monospace, Menlo, monospace; font-size: 13px; }
  .tag { font-size: 11px; background: var(--accent-weak); border-radius: 4px; padding: 0 6px; }
  .conf { font-size: 12px; border-radius: 10px; padding: 0 8px; }
  .conf.high { background: #dff3e4; color: #1b6b35; } .conf.medium { background: #fff1cc; color: #7a5a00; }
  .conf.low { background: #fde2e2; color: #8a1f1f; }
  .warn { color: #a66a00; } .small { font-size: 12px; } .spacer { flex: 1; }
  .src { font-size: 12px; }
  .body { display: flex; gap: 12px; margin-top: 6px; align-items: flex-start; }
  .covers { display: flex; flex-direction: column; gap: 4px; align-items: center; }
  .covers img { width: 70px; border: 2px solid transparent; border-radius: 3px; cursor: pointer; background: #fff; }
  .covers img.on { border-color: var(--accent); }
  table { flex: 1; border-collapse: collapse; }
  th { text-align: start; font-weight: 500; color: var(--muted); font-size: 13px; width: 80px; vertical-align: top; padding: 4px 4px 0 8px; }
  td { padding: 2px 0; }
  td input, td textarea { width: 100%; }
  .src-cell { width: 110px; font-size: 12px; padding-inline-start: 8px; vertical-align: top; }
  .alt { font-size: 12px; margin: 2px 4px 0 0; padding: 0 6px; border-style: dashed; }
  .actions { display: flex; gap: 6px; margin-top: 8px; }
  .link { border: none; background: none; padding: 0; color: var(--accent); font-weight: 600; cursor: pointer; }
  .mini { font-size: 11px; padding: 0 6px; }
  .err { color: var(--danger); }
</style>
