<!--
  ExportDialog.svelte – חלון ייצוא הטבלה (תוכנית האב, סעיף 6.2).

  ממולא מראש מהמצב הנוכחי של הטבלה: העמודות המוצגות, עד 3 מהסינונים
  שבכותרות העמודות, ו"רק הספרים שלי" אם התצוגה היא "הספרים שלי".
  אפשר לבחור:
    • פורמט – Excel (‎.xlsx) או CSV (תמיד UTF-8 עם BOM – נפתח נכון בעברית)
    • של מי – הפרופיל הפעיל; מנהל יכול לבחור פרופיל אחר או "טבלה אחודה"
      (עמודה אישית לכל פרופיל, למשל "דירוג – דנה")
    • עמודות – כמו בטבלה, או כל העמודות; ועמודות מזהה אופציונליות
    • עד 3 פרמטרים: לטקסט – ערך שמוכל; למספר/תאריך – טווח מ/עד
  "שמירה כייצוא קבוע" שומרת את כל ההגדרות (כולל הפורמט) בהעדפות הפרופיל,
  ואפשר להריץ אותן שוב בלחיצה.
  בחלון האפליקציה (pywebview) הקובץ נשמר ישר בתיקיית ההורדות; בדפדפן –
  הורדה רגילה.

  Props:
    onclose  נקרא בסגירה
-->
<script lang="ts">
  import { api, downloadExport, explain } from '../lib/api';
  import { app, can, persistPrefs, type ExportConfig } from '../lib/state.svelte';

  let { onclose }: { onclose: () => void } = $props();

  let available: { key: string; label: string; personal: boolean; kind: string }[] = $state([]);
  let error = $state('');
  let done = $state('');
  let busy = $state(false);
  let allColumns = $state(false);

  /** ההגדרות ההתחלתיות מתוך מצב הטבלה. */
  function initial(): ExportConfig {
    const params = Object.entries(app.filters).filter(([, v]) => v.trim()).slice(0, 3).map(([key, value]) => ({ key, value }));
    return {
      format: 'xlsx', mode: 'user', profile_id: app.user?.id ?? null, only_owned: app.view === 'mine',
      columns: app.columns.filter((c) => c.visible).map((c) => c.key), params, include_ids: false,
    };
  }

  let cfg: ExportConfig = $state(initial());
  while (cfg.params.length < 3) cfg.params.push({ key: '', value: '' });

  // העמודות שהשרת מתיר (מחירים רק למורשה)
  $effect(() => { api.exportColumns().then((cols) => (available = cols)).catch((e) => (error = explain(e))); });

  const kindOf = (key: string) => available.find((c) => c.key === key)?.kind ?? 'text';
  const isRange = (key: string) => ['int', 'float', 'date'].includes(kindOf(key));

  /** ההגדרות כפי שיישלחו לשרת (עמודות מותרות בלבד, פרמטרים מלאים בלבד). */
  function payload(): ExportConfig {
    const allowed = new Set(available.map((c) => c.key));
    return {
      ...$state.snapshot(cfg),
      columns: allColumns ? null : (cfg.columns ?? []).filter((k) => allowed.has(k)),
      params: cfg.params.filter((p) => p.key && (p.value?.trim() || p.low?.trim() || p.high?.trim())).map((p) => $state.snapshot(p)),
    };
  }

  /** מריצה ייצוא (בחלון האפליקציה – שמירה ל-Downloads; בדפדפן – הורדה). */
  async function run(config: ExportConfig = payload()): Promise<void> {
    error = ''; done = ''; busy = true;
    try {
      if ((window as unknown as { pywebview?: unknown }).pywebview) {
        const r = await api.exportToDownloads(config);
        done = `נשמר בתיקיית ההורדות: ${r.filename} (${r.rows} ספרים)`;
      } else {
        const r = await downloadExport(config);
        done = `הורד: ${r.filename} (${r.rows} ספרים)`;
      }
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }

  /** שומרת את ההגדרות כייצוא קבוע בשם. */
  function saveAs(): void {
    const name = prompt('שם לייצוא השמור:');
    if (!name?.trim()) return;
    app.savedExports = [...app.savedExports.filter((x) => x.name !== name.trim()), { name: name.trim(), config: payload() }];
    persistPrefs();
  }

  /** מוחקת ייצוא שמור. */
  function forget(name: string): void {
    app.savedExports = app.savedExports.filter((x) => x.name !== name);
    persistPrefs();
  }

  /** מסמנת / מבטלת עמודה. */
  function toggle(key: string, on: boolean): void {
    const cols = cfg.columns ?? [];
    cfg.columns = on ? [...cols, key] : cols.filter((k) => k !== key);
  }
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && onclose()} />

<div class="backdrop">
  <div class="dialog" role="dialog" aria-modal="true">
    <h2>ייצוא הטבלה</h2>

    {#if app.savedExports.length}
      <div class="saved">ייצוא שמור:
        {#each app.savedExports as s (s.name)}
          <span class="chip"><button class="link" onclick={() => run(s.config)}>{s.name} ({s.config.format === 'csv' ? 'CSV' : 'Excel'})</button><button class="mini" onclick={() => forget(s.name)}>✕</button></span>
        {/each}
      </div>
    {/if}

    <div class="grid">
      <span class="lbl">פורמט</span>
      <span>
        <label><input type="radio" bind:group={cfg.format} value="xlsx" /> Excel (‎.xlsx)</label>
        <label><input type="radio" bind:group={cfg.format} value="csv" /> CSV (UTF-8)</label>
      </span>

      <span class="lbl">של מי</span>
      <span>
        {#if can('export.all')}
          <select value={cfg.mode === 'unified' ? 'unified' : String(cfg.profile_id)}
            onchange={(e) => { const v = (e.currentTarget as HTMLSelectElement).value; if (v === 'unified') cfg.mode = 'unified'; else { cfg.mode = 'user'; cfg.profile_id = Number(v); } }}>
            {#each app.users.filter((u) => u.is_active !== false) as u (u.id)}<option value={String(u.id)}>{u.name}</option>{/each}
            <option value="unified">טבלה אחודה (כל הפרופילים)</option>
          </select>
        {:else}
          {app.user?.name}
        {/if}
        {#if cfg.mode === 'user'}<label><input type="checkbox" bind:checked={cfg.only_owned} /> רק הספרים שלו (לפי "שייך ל")</label>{/if}
      </span>

      <span class="lbl">פרמטרים</span>
      <span class="params">
        {#each cfg.params as p, i (i)}
          <span class="param">
            <select bind:value={p.key}>
              <option value="">—</option>
              {#each available as c (c.key)}<option value={c.key}>{c.label}</option>{/each}
            </select>
            {#if p.key && isRange(p.key)}
              <input placeholder={kindOf(p.key) === 'date' ? 'מ- dd/mm/yyyy' : 'מ-'} bind:value={p.low} />
              <input placeholder={kindOf(p.key) === 'date' ? 'עד dd/mm/yyyy' : 'עד'} bind:value={p.high} />
            {:else if p.key}
              <input placeholder="מכיל…" bind:value={p.value} />
            {/if}
          </span>
        {/each}
        <span class="muted small">"וגם" בין הפרמטרים; בלי פרמטרים – כל הספרים.</span>
      </span>

      <span class="lbl">עמודות</span>
      <span>
        <label><input type="checkbox" bind:checked={allColumns} /> כל העמודות</label>
        <label><input type="checkbox" bind:checked={cfg.include_ids} /> עם עמודות מזהה</label>
        {#if !allColumns}
          <div class="cols">
            {#each available as c (c.key)}
              <label><input type="checkbox" checked={cfg.columns?.includes(c.key)} onchange={(e) => toggle(c.key, (e.currentTarget as HTMLInputElement).checked)} /> {c.label}{#if c.personal && cfg.mode === 'unified'}<span class="muted"> (לכל פרופיל)</span>{/if}</label>
            {/each}
          </div>
        {/if}
      </span>
    </div>

    {#if error}<p class="err">{error}</p>{/if}
    {#if done}<p class="ok">{done}</p>{/if}
    <div class="actions">
      <button class="primary" disabled={busy} onclick={() => run()}>ייצוא</button>
      <button onclick={saveAs}>שמירה כייצוא קבוע</button>
      <span class="spacer"></span>
      <button onclick={onclose}>סגירה</button>
    </div>
  </div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.35); display: flex; align-items: center; justify-content: center; z-index: 50; }
  .dialog { background: var(--panel); border-radius: 10px; padding: 16px 22px; width: min(760px, 94vw); max-height: 90vh; overflow: auto; box-shadow: 0 10px 40px rgba(0,0,0,.3); }
  h2 { margin: 0 0 12px; font-size: 18px; }
  .grid { display: grid; grid-template-columns: 90px 1fr; gap: 12px 14px; align-items: start; }
  .lbl { color: var(--muted); padding-top: 3px; }
  .grid label { margin-inline-end: 14px; white-space: nowrap; display: inline-flex; gap: 4px; align-items: center; unicode-bidi: isolate; }
  .params { display: flex; flex-direction: column; gap: 6px; }
  .param { display: flex; gap: 6px; } .param input { width: 140px; }
  .cols { display: grid; grid-template-columns: repeat(4, 1fr); gap: 2px 8px; margin-top: 6px; font-size: 13px; }
  .cols label { margin: 0; }
  .saved { margin-bottom: 10px; display: flex; gap: 6px; flex-wrap: wrap; align-items: center; font-size: 13px; }
  .chip { display: inline-flex; align-items: center; background: var(--accent-weak); border-radius: 12px; padding: 0 4px 0 8px; }
  .link { border: none; background: none; color: var(--accent); padding: 0; text-decoration: underline; }
  .mini { border: none; background: none; color: var(--muted); padding: 0 4px; font-size: 11px; }
  .small { font-size: 12px; }
  .actions { display: flex; gap: 8px; margin-top: 14px; } .spacer { flex: 1; }
  .err { color: var(--danger); } .ok { color: var(--accent); }
</style>
