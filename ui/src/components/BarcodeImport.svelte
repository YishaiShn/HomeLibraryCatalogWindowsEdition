<!--
  BarcodeImport.svelte – ייבוא קובץ ברקודים (תוכנית האב, 5.6).

  שלבים:
  1. בחירת קובץ TXT / CSV → תצוגה מקדימה (בלי לשנות דבר): כמה שורות, כמה
     ISBN / ברקודים, לא תקינים (עם השורות), כפולים בקובץ, וכבר בקטלוג.
  2. בחירות מראש: "שייך ל", מה לעשות עם כפולים בקובץ ועם ספרים שכבר בקטלוג
     (דילוג / עותק נוסף), ו"חינמי בלבד" או AI לקודים שלא נמצאו – עם הערכת
     העלות המקסימלית והתקרה החודשית.
  3. "התחלת ייבוא" – העבודה רצה ברקע וממשיכה גם אחרי סגירת האפליקציה.
  למטה: כל הייבואים עם פס התקדמות, השהיה / המשך, מעבר לטיוטות של הייבוא
  (אישור גורף לביטחון גבוה), וייצוא הברקודים שלא נמצאו.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api, explain, fetchBlobUrl, fileToBase64 } from '../lib/api';
  import { app } from '../lib/state.svelte';
  import type { ImportJobRow, ImportPreview } from '../lib/types';
  import Scan from './Scan.svelte';

  let file: File | null = $state(null);
  let data = '';
  let preview: ImportPreview | null = $state(null);
  let owner = $state('me');
  let duplicates = $state('skip');
  let existing = $state('skip');
  let mode = $state('ai');
  let jobs: ImportJobRow[] = $state([]);
  let openJob: number | null = $state(null);
  let error = $state('');
  let busy = $state(false);

  onMount(() => {
    loadJobs();
    const t = setInterval(() => { if (jobs.some((j) => j.status === 'running')) loadJobs(); }, 3000);
    return () => clearInterval(t);
  });

  /** טוענת את רשימת הייבואים. */
  async function loadJobs(): Promise<void> {
    try { jobs = await api.imports(); } catch (e) { error = explain(e); }
  }

  /** קובץ נבחר → תצוגה מקדימה. */
  async function pick(e: Event): Promise<void> {
    const f = (e.currentTarget as HTMLInputElement).files?.[0];
    if (!f) return;
    file = f; error = ''; preview = null;
    try {
      data = await fileToBase64(f);
      preview = await api.importPreview(f.name, data);
      if (!preview.ai.enabled) mode = 'free';
    } catch (err) {
      error = explain(err);
    }
  }

  /** התחלת הייבוא. */
  async function start(): Promise<void> {
    if (!file) return;
    busy = true; error = '';
    try {
      const job = await api.importStart({
        filename: file.name, data, owners: owner === 'me' ? null : owner === 'shared' ? [] : [Number(owner)],
        duplicates, existing, free_only: mode === 'free', use_ai: mode === 'ai',
      });
      file = null; preview = null; data = '';
      openJob = job.id;
      await loadJobs();
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }

  /** הורדת רשימת הברקודים שלא נמצאו (עם האסימון, ולכן דרך blob). */
  async function downloadNotFound(id: number): Promise<void> {
    try {
      const url = await fetchBlobUrl(`/api/imports/${id}/not-found.csv`);
      const a = document.createElement('a');
      a.href = url; a.download = `לא-נמצאו-${id}.csv`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) {
      error = explain(e);
    }
  }

  const STATUS: Record<string, string> = { ready: 'מוכנות לאישור', not_found: 'לא נמצאו', exists: 'כבר בקטלוג',
    queued: 'בחיפוש', error: 'שגיאה', approved: 'נוספו', skipped: 'דולגו' };
</script>

<div class="page">
  <h1>ייבוא קובץ ברקודים</h1>
  <section>
    <label class="pick">בחירת קובץ (TXT – ברקוד בכל שורה, או CSV)
      <input type="file" accept=".txt,.csv,text/plain,text/csv" onchange={pick} />
    </label>
    {#if file}<p><b>{file.name}</b></p>{/if}
    {#if preview}
      {@const c = preview.counts}
      <p>{c.lines} שורות · <b>{c.valid}</b> קודים תקינים ({c.isbn} ISBN, {c.barcode} ברקודים אחרים)
        {#if c.invalid} · <span class="warn">{c.invalid} לא תקינים</span>{/if}
        {#if c.dup_in_file} · {c.dup_in_file} כפולים בקובץ{/if}
        {#if c.existing} · {c.existing} כבר בקטלוג{/if}</p>
      {#if preview.invalid_rows.length}
        <details><summary class="muted">השורות הלא תקינות</summary>
          <p class="small ltr">{preview.invalid_rows.map((r) => `${r.line}: ${r.raw}`).join(' · ')}</p></details>
      {/if}
      <div class="grid">
        <label>שייך ל
          <select bind:value={owner}>
            <option value="me">{app.user?.name} (אני)</option>
            <option value="shared">משותף לכל הבית</option>
            {#each app.users.filter((u) => u.id !== app.user?.id) as u (u.id)}<option value={String(u.id)}>{u.name}</option>{/each}
          </select>
        </label>
        <label>כפולים בקובץ
          <select bind:value={duplicates}><option value="skip">דילוג</option><option value="copy">עותק נוסף</option></select>
        </label>
        <label>כבר בקטלוג
          <select bind:value={existing}><option value="skip">דילוג</option><option value="copy">עותק נוסף</option></select>
        </label>
      </div>
      <div class="modes">
        <label><input type="radio" bind:group={mode} value="free" /> חינמי בלבד (Open Library, Google Books, הספרייה הלאומית)</label>
        <label class:disabled={!preview.ai.enabled}><input type="radio" bind:group={mode} value="ai" disabled={!preview.ai.enabled} />
          חינמי, ואז AI למה שלא נמצא – עד {preview.estimate.ai_max_usd.toFixed(2)}$ אם אף ספר לא יימצא בחינם
          <span class="muted">(תקרה חודשית {preview.ai.cap_usd.toFixed(2)}$, הוצאו {preview.ai.spent_usd.toFixed(2)}$)</span></label>
        {#if !preview.ai.enabled}<p class="muted small">AI לא זמין – צריך מפתח Claude במסך "מפתחות API" ולהפעיל במסך "ספקים ו-AI".</p>{/if}
      </div>
      <button class="primary" disabled={busy || !preview.estimate.new && existing === 'skip'} onclick={start}>התחלת ייבוא</button>
    {/if}
    {#if error}<p class="err">{error}</p>{/if}
  </section>

  {#each jobs as j (j.id)}
    <section class="job">
      <header>
        <b>{j.filename}</b>
        <span class="muted">{new Date(j.created_at).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' })}</span>
        <span class="status {j.status}">{j.status === 'running' ? 'רץ' : j.status === 'paused' ? 'מושהה' : 'הסתיים'}</span>
        <span class="spacer"></span>
        {#if j.status === 'running'}<button onclick={() => api.importAction(j.id, 'pause').then(loadJobs)}>השהיה</button>{/if}
        {#if j.status === 'paused'}<button onclick={() => api.importAction(j.id, 'resume').then(loadJobs)}>המשך</button>{/if}
        {#if j.by_status.not_found || j.by_status.error}<button onclick={() => downloadNotFound(j.id)}>ייצוא שלא נמצאו</button>{/if}
        <button onclick={() => (openJob = openJob === j.id ? null : j.id)}>{openJob === j.id ? 'סגירה' : 'טיוטות'}</button>
      </header>
      <div class="progress"><span style:width={`${j.progress}%`}></span></div>
      <p class="small">{j.done} מתוך {j.drafts} טופלו ·
        {#each Object.entries(j.by_status) as [k, n] (k)}{STATUS[k] ?? k}: {n} · {/each}
        {#if j.cost_usd}AI: {j.cost_usd.toFixed(2)}${/if}</p>
      {#if openJob === j.id}<Scan jobId={j.id} />{/if}
    </section>
  {/each}
</div>

<style>
  .page { flex: 1; overflow: auto; padding: 14px 22px 40px; max-width: 1000px; }
  h1 { font-size: 22px; margin: 0 0 10px; }
  section { border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; margin: 12px 0; background: var(--panel); }
  .pick { display: inline-flex; gap: 8px; align-items: center; }
  .grid { display: flex; gap: 16px; margin: 10px 0; }
  .grid label { display: flex; flex-direction: column; gap: 2px; font-size: 13px; color: var(--muted); }
  .modes { display: flex; flex-direction: column; gap: 4px; margin: 8px 0 12px; }
  .disabled { opacity: .5; }
  .job header { display: flex; gap: 10px; align-items: center; }
  .status { font-size: 12px; border-radius: 8px; padding: 0 8px; background: var(--accent-weak); }
  .status.paused { background: #fff1cc; } .status.done { background: #dff3e4; }
  .progress { height: 8px; background: var(--line); border-radius: 4px; margin: 8px 0; overflow: hidden; }
  .progress span { display: block; height: 100%; background: var(--accent); }
  .spacer { flex: 1; } .small { font-size: 12px; } .warn { color: #a66a00; } .err { color: var(--danger); }
</style>
