<!--
  LookupSettings.svelte – "ספקים ו-AI": אילו ספקי מידע פעילים, והגדרות ה-AI (מנהל).

  - ספקים חינמיים: Open Library (תמיד), Google Books (גם בלי מפתח, מכסה
    נמוכה), הספרייה הלאומית (רק עם מפתח). המפתחות עצמם – במסך "מפתחות API".
  - AI: פועל / כבוי, מודל (Haiku – הזול, Sonnet – ברירת המחדל, Opus – היקר),
    תקרת עלות חודשית בדולרים, מספר חיפושים ברשת לכל ספר, והאם להשתמש ב-AI
    אוטומטית בסריקה כשספר לא נמצא בחינם. מוצגת העלות שהצטברה החודש.
  - הקטלוג הישראלי (icl.org.il): אין לו API ציבורי – בדף ספר יש כפתור שפותח
    את האתר ומעתיק את ה-ISBN.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api, explain } from '../lib/api';
  import { app } from '../lib/state.svelte';
  import type { LookupSettings } from '../lib/types';

  let st: LookupSettings | null = $state(null);
  let error = $state('');
  let saved = $state('');

  const MODEL_LABEL: Record<string, string> = {
    'claude-haiku-5-5': 'Claude Haiku 5.5 – הזול ביותר',
    'claude-sonnet-5-5': 'Claude Sonnet 5.5 – מומלץ',
    'claude-opus-5-5': 'Claude Opus 5.5 – המדויק והיקר',
  };

  onMount(async () => { try { st = await api.lookupSettings(); } catch (e) { error = explain(e); } });

  /** שמירת שינוי אחד. */
  async function save(patch: Parameters<typeof api.putLookupSettings>[0]): Promise<void> {
    error = ''; saved = '';
    try { st = await api.putLookupSettings(patch); saved = 'נשמר'; } catch (e) { error = explain(e); }
  }
</script>

<div class="page">
  <h1>ספקים ו-AI</h1>
  {#if error}<p class="err">{error}</p>{/if}
  {#if saved}<p class="ok">{saved}</p>{/if}
  {#if st}
    <section>
      <h2>ספקי מידע חינמיים</h2>
      <ul>
        {#each st.providers as p (p.name)}<li>✓ {p.label}</li>{/each}
        {#if st.missing.includes('nli')}<li class="muted">✗ הספרייה הלאומית – צריך מפתח (מסך "מפתחות API")</li>{/if}
      </ul>
      <p class="muted small">לספר עם ISBN ישראלי (978-965) הספרייה הלאומית נשאלת ראשונה. כל תשובה נשמרת 30 יום כדי לא לשאול שוב.</p>
    </section>
    <section>
      <h2>בינה מלאכותית</h2>
      {#if !st.ai.has_key}<p class="warn">אין מפתח Claude – מזינים אותו במסך "מפתחות API".</p>{/if}
      <label class="row"><input type="checkbox" checked={st.ai.enabled} disabled={!st.ai.has_key || app.user?.role !== 'admin'}
        onchange={(e) => save({ ai_enabled: (e.currentTarget as HTMLInputElement).checked })} /> AI פעיל</label>
      <label class="row"><input type="checkbox" checked={st.scan_use_ai} disabled={app.user?.role !== 'admin'}
        onchange={(e) => save({ scan_use_ai: (e.currentTarget as HTMLInputElement).checked })} /> בסריקה: AI אוטומטי כשספר לא נמצא בחינם</label>
      <div class="grid">
        <label>מודל
          <select value={st.ai.model} disabled={app.user?.role !== 'admin'} onchange={(e) => save({ model: (e.currentTarget as HTMLSelectElement).value })}>
            {#each st.models as m (m)}<option value={m}>{MODEL_LABEL[m] ?? m}</option>{/each}
          </select>
        </label>
        <label>תקרה חודשית ($)
          <input type="number" min="0" step="0.5" value={st.ai.cap_usd} disabled={app.user?.role !== 'admin'}
            onchange={(e) => save({ cap_usd: Number((e.currentTarget as HTMLInputElement).value) })} />
        </label>
        <label>חיפושים ברשת לספר
          <input type="number" min="1" max="10" value={st.ai.max_searches} disabled={app.user?.role !== 'admin'}
            onchange={(e) => save({ max_searches: Number((e.currentTarget as HTMLInputElement).value) })} />
        </label>
      </div>
      <p>הוצאו החודש: <b>{st.ai.spent_usd.toFixed(2)}$</b> מתוך {st.ai.cap_usd.toFixed(2)}$ · הערכה לספר: עד {st.ai.estimate_usd.toFixed(2)}$</p>
      <p class="muted small">כל ערך שה-AI מציע מגיע עם קישור למקור, ונכנס לקטלוג רק אחרי אישור בטיוטה. ז'אנרים – רק מהעץ של הקטלוג.
        כשהתקרה מתמלאת, ה-AI מפסיק עד החודש הבא (או עד שמעלים את התקרה).</p>
    </section>
  {/if}
</div>

<style>
  .page { flex: 1; overflow: auto; padding: 14px 22px 40px; max-width: 800px; }
  h1 { font-size: 22px; margin: 0 0 10px; } h2 { font-size: 17px; margin: 0 0 8px; }
  section { border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; margin: 12px 0; background: var(--panel); }
  ul { margin: 0; padding-inline-start: 18px; }
  .row { display: flex; gap: 6px; align-items: center; margin: 4px 0; }
  .grid { display: flex; gap: 16px; margin: 10px 0; }
  .grid label { display: flex; flex-direction: column; gap: 2px; font-size: 13px; color: var(--muted); }
  .small { font-size: 12px; } .warn { color: #a66a00; } .err { color: var(--danger); } .ok { color: var(--accent); }
</style>
