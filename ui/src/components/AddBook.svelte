<!--
  AddBook.svelte – הוספת ספר ידנית (תוכנית האב, סעיפים 4.3–4.5).

  טופס עם השלמה אוטומטית לאנשים ולהוצאה ובוחר ז'אנרים. בשמירה השרת בודק
  כפילות (ברקוד / ISBN+מהדורה, ואם אין – שם + מחברים + הוצאה + שנה). אם
  הספר כבר קיים נפתח חלון עם הספר הקיים ושלוש אפשרויות:
    פתיחת הספר הקיים · הוספת עותק נוסף לספר הקיים · ביטול (חזרה לטופס).
  אחרי שמירה מוצגת הודעה עם קישור לספר החדש, והטופס מתנקה להוספת ספר
  נוסף (השפה, ההוצאה והז'אנרים נשמרים – נוח כשמקלידים ערימה מאותה הוצאה).
-->
<script lang="ts">
  import { api, ApiError, explain } from '../lib/api';
  import { app, openBook, reloadGenres, reloadRows } from '../lib/state.svelte';
  import type { PersonInput } from '../lib/types';
  import EntityPicker from './EntityPicker.svelte';
  import GenrePicker from './GenrePicker.svelte';

  const TEXT_FIELDS: [string, string, boolean?][] = [
    ['title', 'שם הספר *'], ['subtitle', 'כותר משנה'], ['original_title', 'שם מקורי'], ['year', 'שנה'],
    ['edition', 'מהדורה'], ['pages', 'עמודים'], ['series', 'סדרה'], ['series_number', "מס' בסדרה"],
    ['isbn', 'ISBN', true], ['barcode', 'ברקוד', true], ['danacode', 'דאנאקוד', true], ['format', 'פורמט'],
  ];

  /** טופס ריק; keep – שדות שנשמרים מהספר הקודם (שפה, הוצאה, ז'אנרים). */
  function empty(keep?: { language_code: string; publisher: PersonInput[]; genres: string[] }) {
    return {
      fields: Object.fromEntries(TEXT_FIELDS.map(([k]) => [k, ''])) as Record<string, string>,
      language_code: keep?.language_code ?? 'he',
      authors: [] as PersonInput[], translators: [] as PersonInput[], editors: [] as PersonInput[],
      publisher: keep?.publisher ?? ([] as PersonInput[]), genres: keep?.genres ?? ([] as string[]),
    };
  }

  let form = $state(empty());
  let error = $state('');
  let saving = $state(false);
  /** הספרים הקיימים כשהשרת מצא כפילות (פותח את חלון הכפילות). */
  let duplicates: number[] = $state([]);
  /** הספר האחרון שנשמר (להודעת ההצלחה). */
  let saved: { id: number; code: string; title: string; outcome: string } | null = $state(null);

  const titles = $derived(new Map(app.rows.map((r) => [r.id, r])));

  /** גוף הבקשה לשרת: שדות לא ריקים, מספרים כמספרים. */
  function payload(on_duplicate: string): Record<string, unknown> {
    const numeric = new Set(['year', 'pages']);
    const out: Record<string, unknown> = { on_duplicate };
    for (const [k, v] of Object.entries(form.fields)) if (v.trim()) out[k] = numeric.has(k) ? Number(v) : v.trim();
    if (form.language_code) out.language_code = form.language_code;
    out.authors = $state.snapshot(form.authors);
    out.translators = $state.snapshot(form.translators);
    out.editors = $state.snapshot(form.editors);
    out.publisher = form.publisher[0] ? $state.snapshot(form.publisher[0]) : null;
    out.genres = $state.snapshot(form.genres);
    return out;
  }

  /** שומרת. on_duplicate="error" בפעם הראשונה; כפילות → חלון בחירה. */
  async function save(on_duplicate = 'error'): Promise<void> {
    error = '';
    if (!form.fields.title.trim()) { error = 'חסר שם ספר'; return; }
    saving = true;
    try {
      const res = await api.createBook(payload(on_duplicate));
      duplicates = [];
      if (on_duplicate === 'open') { await reloadRows(); openBook(res.id); return; }
      saved = { ...res, title: form.fields.title };
      form = empty({ language_code: form.language_code, publisher: form.publisher, genres: form.genres });
      await reloadRows();
      reloadGenres();
    } catch (e) {
      const d = e instanceof ApiError ? (e.detail as { error?: string; existing?: number[] }) : null;
      if (d?.error === 'duplicate') duplicates = d.existing ?? [];
      else error = explain(e);
    } finally {
      saving = false;
    }
  }

  /** Ctrl+Enter שומר מכל שדה בטופס. */
  function onKey(e: KeyboardEvent): void {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); save(); }
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="page" onkeydown={onKey}>
  <h1>הוספת ספר</h1>
  {#if saved}
    <p class="ok">
      {saved.outcome === 'copy_added' ? 'נוסף עותק לספר' : saved.outcome === 'opened' ? 'נפתח' : 'נשמר'}: <b>{saved.title}</b> ({saved.code})
      <button onclick={() => openBook(saved!.id)}>פתיחה</button>
    </p>
  {/if}
  {#if error}<p class="err">{error}</p>{/if}

  <div class="form">
    {#each TEXT_FIELDS as [k, label, ltr] (k)}
      <label class:wide={k === 'title'}>{label}<input class:ltr bind:value={form.fields[k]} /></label>
    {/each}
    <label>שפה
      <select bind:value={form.language_code}>
        <option value=""></option>
        {#each app.languages as l (l.code)}<option value={l.code}>{l.name_he}</option>{/each}
      </select>
    </label>
    <label class="wide">מחבר<EntityPicker kind="author" bind:value={form.authors} placeholder="הקלידו שם…" /></label>
    <label class="wide">תרגום<EntityPicker kind="translator" bind:value={form.translators} /></label>
    <label class="wide">עריכה<EntityPicker kind="editor" withRole bind:value={form.editors} /></label>
    <label>הוצאה<EntityPicker kind="publisher" single bind:value={form.publisher} /></label>
    <label>ז'אנר<GenrePicker bind:value={form.genres} /></label>
    <div class="actions">
      <button class="primary" disabled={saving} onclick={() => save()}>שמירה <span class="muted-in">Ctrl+Enter</span></button>
      <button onclick={() => { form = empty(); saved = null; error = ''; }}>ניקוי</button>
    </div>
  </div>
  <p class="muted hint">שם שלא נבחר מההשלמה (רקע צהוב) יקושר לרשומה הקיימת אם יש בדיוק אחת כזו, ואחרת תיווצר רשומה חדשה.</p>
</div>

{#if duplicates.length}
  <div class="backdrop">
    <div class="dialog" role="dialog" aria-modal="true">
      <h2>הספר כבר קיים בקטלוג</h2>
      <ul>
        {#each duplicates as id (id)}
          {@const r = titles.get(id)}
          <li><b>{r?.title ?? id}</b> {#if r}<span class="muted">{r.code} · {r.authors.map((a) => a.name).join(', ')} · {r.publisher?.name ?? ''} {r.year ?? ''} · {r.copies} עותקים</span>{/if}</li>
        {/each}
      </ul>
      <div class="actions">
        <button class="primary" onclick={() => openBook(duplicates[0])}>פתיחת הספר הקיים</button>
        <button onclick={() => save('copy')}>הוספת עותק נוסף לספר הקיים</button>
        <button onclick={() => (duplicates = [])}>ביטול</button>
      </div>
    </div>
  </div>
{/if}

<style>
  .page { flex: 1; overflow: auto; padding: 16px 24px 40px; max-width: 980px; }
  h1 { font-size: 22px; margin: 0 0 12px; }
  .form { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px 14px; }
  .form label { display: flex; flex-direction: column; gap: 2px; font-size: 13px; color: var(--muted); }
  .form .wide { grid-column: 1 / -1; }
  .actions { grid-column: 1 / -1; display: flex; gap: 8px; margin-top: 6px; }
  .muted-in { opacity: .7; font-size: 11px; }
  .ok { background: var(--accent-weak); padding: 6px 10px; border-radius: 6px; display: flex; gap: 8px; align-items: center; }
  .err { color: var(--danger); }
  .hint { font-size: 12px; margin-top: 14px; }
  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.35); display: flex; align-items: center; justify-content: center; z-index: 50; }
  .dialog { background: var(--panel); border-radius: 10px; padding: 18px 22px; min-width: 460px; max-width: 640px; box-shadow: 0 10px 40px rgba(0,0,0,.3); }
  .dialog h2 { margin: 0 0 10px; font-size: 18px; }
  .dialog ul { padding-inline-start: 18px; }
</style>
