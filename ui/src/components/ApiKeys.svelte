<!--
  ApiKeys.svelte – מסך "מפתחות API" (מנהל בלבד).

  לכל שירות (Claude, OpenAI, Gemini, Google Books, הספרייה הלאומית)
  כרטיס עם: למה המפתח משמש, איך משיגים אותו (קישור נפתח בדפדפן), מצב
  ("מוגדר ••••abcd · מנהל האישורים" / "לא מוגדר"), שדה הדבקה מוסתר (עם 👁 להצגה
  זמנית), ו"שמירה" / "בדיקה" / "מחיקה".

  אבטחה:
  - המפתח נשלח לשרת המקומי רק בשמירה או בבדיקה, ונשמר במנהל האישורים של Windows
    (Credential Manager; מוצפן לחשבון המשתמש).
    השרת לא מחזיר אותו אף פעם – רק ארבעה תווים אחרונים.
  - אחרי שמירה השדה מתרוקן, כך שהמפתח לא נשאר בזיכרון של הממשק.
  - "בדיקה" עם מפתח שהודבק בודקת אותו לפני השמירה; בלי – את המפתח השמור.

  הודעות מיוחדות:
  - אין מאגר סודות (סביבת פיתוח שאינה Windows) → המפתחות נשמרים בזיכרון בלבד עד הסגירה.
  - יש ערכים בקובץ secrets.env (טקסט גלוי; סביבת פיתוח בלבד) → כפתור שמעביר אותם
    למנהל האישורים ומרוקן אותם בקובץ.

  מהדורת Windows: אין מפתח Notion (אין סנכרון עם Notion).
  - מפתח שנקרא ממשתנה סביבה – גובר על מה שנשמר כאן (מוסבר בכרטיס).
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api, explain } from '../lib/api';
  import type { ApiKeyInfo, ApiKeysReply } from '../lib/types';

  const GROUPS: [string, string][] = [['ai', 'בינה מלאכותית'], ['books', 'ספקי מידע על ספרים']];
  const SOURCE_HE: Record<string, string> = {
    keychain: 'מנהל האישורים', memory: 'בזיכרון בלבד', file: 'קובץ secrets.env', env: 'משתנה סביבה',
  };

  let data: ApiKeysReply | null = $state(null);
  let error = $state('');
  /** מה שהוקלד בכל כרטיס (לפי שם המפתח). */
  let draft: Record<string, string> = $state({});
  /** האם להציג את מה שהוקלד (👁). */
  let reveal: Record<string, boolean> = $state({});
  /** הודעה לכל כרטיס: טקסט + הצלחה/כישלון. */
  let note: Record<string, { ok: boolean; text: string }> = $state({});
  let busy: string | null = $state(null);
  let fileNote = $state('');

  onMount(load);

  /** טוענת את רשימת המפתחות ומצבם. */
  async function load(): Promise<void> {
    try {
      data = await api.keys();
      error = '';
    } catch (e) {
      error = explain(e);
    }
  }

  /** מחליפה את התיאור של מפתח אחד ברשימה (אחרי שמירה / מחיקה). */
  function replace(info: ApiKeyInfo): void {
    if (!data) return;
    data.keys = data.keys.map((k) => (k.name === info.name ? { ...k, ...info } : k));
  }

  /** מריצה פעולה על כרטיס אחד, עם מצב "עסוק" והודעה בכרטיס. */
  async function act(name: string, fn: () => Promise<{ ok: boolean; text: string } | void>): Promise<void> {
    busy = name;
    delete note[name];
    try {
      const r = await fn();
      if (r) note[name] = r;
    } catch (e) {
      note[name] = { ok: false, text: explain(e) };
    } finally {
      busy = null;
    }
  }

  /** שמירה במנהל האישורים; השדה מתרוקן אחרי שמירה מוצלחת. */
  function save(k: ApiKeyInfo): Promise<void> {
    return act(k.name, async () => {
      const r = await api.keySet(k.name, draft[k.name] ?? '');
      draft[k.name] = '';
      reveal[k.name] = false;
      replace(r);
      return { ok: true, text: r.saved_in === 'memory' ? 'נשמר בזיכרון בלבד (אין מאגר סודות במחשב הזה)' : 'נשמר במנהל האישורים של Windows' };
    });
  }

  /** בדיקת חיבור: עם מה שהודבק (לפני שמירה), או עם המפתח השמור. */
  function test(k: ApiKeyInfo): Promise<void> {
    return act(k.name, async () => {
      const r = await api.keyTest(k.name, draft[k.name]?.trim() || undefined);
      return { ok: r.ok, text: r.message };
    });
  }

  /** מחיקה ממנהל האישורים, אחרי אישור. */
  function remove(k: ApiKeyInfo): Promise<void> {
    if (!confirm(`למחוק את מפתח ${k.label} ממנהל האישורים של Windows?`)) return Promise.resolve();
    return act(k.name, async () => {
      const r = await api.keyDelete(k.name);
      replace(r);
      return { ok: true, text: r.configured ? `נמחק ממנהל האישורים, אבל עדיין נקרא מ${SOURCE_HE[r.source ?? '']}` : 'נמחק' };
    });
  }

  /** העברת המפתחות מ-secrets.env למנהל האישורים וריקון הערכים בקובץ. */
  async function importFile(): Promise<void> {
    busy = '*';
    try {
      const r = await api.keysImportFile(true);
      const where = r.saved_in === 'keychain' ? 'מנהל האישורים' : 'זיכרון';
      fileNote = r.imported.length
        ? (r.imported.length === 1 ? `מפתח אחד הועבר ל-${where}` : `${r.imported.length} מפתחות הועברו ל-${where}`) +
          (r.cleared ? '; הערכים בקובץ רוקנו' : '')
        : 'לא נמצאו מפתחות בקובץ';
      await load();
    } catch (e) {
      fileNote = explain(e);
    } finally {
      busy = null;
    }
  }

  /** Enter בשדה = שמירה. */
  function onKey(e: KeyboardEvent, k: ApiKeyInfo): void {
    if (e.key === 'Enter' && draft[k.name]?.trim()) save(k);
  }
</script>

<div class="page">
  <h1>מפתחות API</h1>
  <p class="muted intro">המפתחות נשמרים במנהל האישורים של Windows, מוצפנים לחשבון המשתמש שלך –
    לא במסד הנתונים, לא בגיבויים ולא בייצוא.
    אחרי השמירה אי אפשר לראות אותם שוב כאן, רק את ארבעת התווים האחרונים.</p>
  {#if error}<p class="err">{error}</p>{/if}

  {#if data}
    {#if data.storage === 'memory'}
      <p class="warn">אין מאגר סודות במחשב הזה, ולכן מפתחות שיישמרו כאן יישארו בזיכרון רק עד שהאפליקציה תיסגר.</p>
    {/if}
    {#if data.file && data.file.with_values > 0}
      <div class="warn filebox">
        <div>בקובץ <span class="ltr">{data.file.path}</span> {data.file.with_values === 1 ? 'יש מפתח אחד' : `יש ${data.file.with_values} מפתחות`} כטקסט גלוי.
          אפשר להעביר אותם למנהל האישורים ולרוקן אותם בקובץ (ההערות והשורות נשארות).</div>
        <button class="primary" disabled={busy !== null} onclick={importFile}>העברה למנהל האישורים</button>
      </div>
    {/if}
    {#if fileNote}<p class="ok">{fileNote}</p>{/if}

    {#each GROUPS as [group, title] (group)}
      {@const keys = data.keys.filter((k) => k.group === group)}
      {#if keys.length}
        <h2>{title}</h2>
        {#each keys as k (k.name)}
          <section class:set={k.configured}>
            <div class="head">
              <h3>{k.label}</h3>
              {#if k.configured}
                <span class="chip on">מוגדר <span class="ltr">{k.hint}</span> · {SOURCE_HE[k.source ?? ''] ?? ''}</span>
              {:else}
                <span class="chip">לא מוגדר{k.optional ? ' (רשות)' : ''}</span>
              {/if}
              <span class="name ltr muted">{k.name}</span>
            </div>
            <p class="purpose">{k.purpose}</p>
            <details>
              <summary>איך משיגים מפתח</summary>
              <p>{k.how} <a href={k.url} target="_blank" rel="noopener noreferrer">פתיחת הדף ↗</a></p>
            </details>
            {#if k.source === 'env'}
              <p class="muted small">המפתח נקרא כרגע ממשתנה סביבה, שגובר על מה שנשמר כאן.</p>
            {:else if k.source === 'file'}
              <p class="muted small">המפתח נקרא מקובץ secrets.env. מפתח שיישמר כאן יגבר עליו.</p>
            {/if}
            <div class="row">
              <input class="ltr key" type={reveal[k.name] ? 'text' : 'password'} autocomplete="off" spellcheck="false"
                placeholder={k.configured ? 'להחלפה – מדביקים מפתח חדש' : k.placeholder || 'מדביקים כאן את המפתח'}
                bind:value={draft[k.name]} onkeydown={(e) => onKey(e, k)} disabled={busy !== null} />
              <button class="eye" title={reveal[k.name] ? 'הסתרה' : 'הצגה'} onclick={() => (reveal[k.name] = !reveal[k.name])}
                disabled={!draft[k.name]}>{reveal[k.name] ? '🙈' : '👁'}</button>
              <button class="primary" disabled={busy !== null || !draft[k.name]?.trim()} onclick={() => save(k)}>שמירה</button>
              <button disabled={busy !== null || (!k.configured && !draft[k.name]?.trim())} onclick={() => test(k)}
                title="בודק שהשירות מקבל את המפתח (המודבק, או השמור)">בדיקה</button>
              {#if k.stored}
                <button class="danger" disabled={busy !== null} onclick={() => remove(k)}>מחיקה</button>
              {/if}
            </div>
            {#if busy === k.name}<p class="muted small">רגע…</p>{/if}
            {#if note[k.name]}<p class={note[k.name].ok ? 'ok' : 'err'}>{note[k.name].text}</p>{/if}
          </section>
        {/each}
      {/if}
    {/each}
  {/if}
</div>

<style>
  .page { flex: 1; overflow: auto; padding: 14px 22px 40px; max-width: 900px; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  h2 { font-size: 16px; margin: 18px 0 6px; color: var(--muted); font-weight: 600; }
  h3 { font-size: 16px; margin: 0; }
  .intro { margin: 0 0 10px; font-size: 13px; line-height: 1.6; }
  section { border: 1px solid var(--line); border-radius: 10px; padding: 10px 16px 12px; margin: 8px 0; background: var(--panel); }
  section.set { border-inline-start: 4px solid var(--accent); }
  .head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .name { font-size: 12px; margin-inline-start: auto; }
  .chip { font-size: 12px; border: 1px solid var(--line); border-radius: 10px; padding: 1px 8px; color: var(--muted); }
  .chip.on { background: var(--accent-weak); border-color: var(--accent); color: inherit; }
  .purpose { margin: 6px 0 4px; font-size: 14px; }
  details { font-size: 13px; margin-bottom: 6px; }
  details p { margin: 4px 0; line-height: 1.6; }
  summary { cursor: pointer; color: var(--accent); }
  a { color: var(--accent); }
  .row { display: flex; gap: 6px; align-items: center; }
  .key { flex: 1; font-family: ui-monospace, Menlo, monospace; font-size: 13px; }
  .eye { padding-inline: 8px; }
  .danger { color: var(--danger); }
  .warn { background: #fff4e0; border: 1px solid #e8c98a; color: #6b4b10; border-radius: 8px; padding: 8px 12px; }
  @media (prefers-color-scheme: dark) { .warn { background: #3a3020; border-color: #6b5520; color: #f0d9a8; } }
  .filebox { display: flex; gap: 12px; align-items: center; justify-content: space-between; }
  .filebox button { white-space: nowrap; }
  .small { font-size: 12px; margin: 4px 0; }
  .err { color: var(--danger); margin: 6px 0 0; } .ok { color: var(--accent); margin: 6px 0 0; }
</style>
