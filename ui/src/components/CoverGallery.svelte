<!--
  CoverGallery.svelte – בחירת עטיפה לספר (תוכנית האב, 5.1).

  מציג את העטיפות שכבר שמורות לספר (הראשית מסומנת) ואת המועמדים מהספקים
  (לפי ISBN), כל אחת עם המקור והגודל. לחיצה קובעת אותה כעטיפה הראשית –
  מועמד מספק מורד, מומר ל-JPEG ונשמר. "העלאת תמונה" – קובץ מהמחשב (למשל
  צילום של הספר).

  Props:
    bookId, onclose(changed) – changed=true כשהעטיפה הוחלפה.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api, explain, fileToBase64 } from '../lib/api';
  import type { CoverCandidate } from '../lib/types';

  let { bookId, onclose }: { bookId: number; onclose: (changed: boolean) => void } = $props();

  let items: CoverCandidate[] = $state([]);
  let loading = $state(true);
  let busy = $state(false);
  let error = $state('');
  let changed = false;

  const SOURCE: Record<string, string> = { nli: 'ספרייה לאומית', googlebooks: 'Google', openlibrary: 'Open Library',
    notion: 'Notion', upload: 'הועלתה', draft: 'מהסריקה' };

  onMount(async () => {
    try { items = await api.coverCandidates(bookId); } catch (e) { error = explain(e); } finally { loading = false; }
  });

  /** קביעת עטיפה (שמורה או מועמד). */
  async function choose(c: CoverCandidate): Promise<void> {
    busy = true; error = '';
    try {
      await api.setCover(bookId, c.saved ? { cover_id: c.cover_id } : { url: c.url, source: c.source });
      changed = true;
      items = await api.coverCandidates(bookId);
    } catch (e) {
      error = explain(e);
    } finally {
      busy = false;
    }
  }

  /** העלאת תמונה מהמחשב. */
  async function upload(e: Event): Promise<void> {
    const f = (e.currentTarget as HTMLInputElement).files?.[0];
    if (!f) return;
    busy = true; error = '';
    try {
      await api.setCover(bookId, { data: await fileToBase64(f) });
      changed = true;
      items = await api.coverCandidates(bookId);
    } catch (err) {
      error = explain(err);
    } finally {
      busy = false;
    }
  }
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && onclose(changed)} />

<div class="backdrop">
  <div class="dialog" role="dialog" aria-modal="true">
    <header><h2>עטיפה</h2><span class="spacer"></span>
      <label class="up">העלאת תמונה<input type="file" accept="image/*" onchange={upload} /></label>
      <button onclick={() => onclose(changed)}>סגירה</button></header>
    {#if loading}<p class="muted">מחפש עטיפות…</p>{/if}
    {#if error}<p class="err">{error}</p>{/if}
    <div class="grid">
      {#each items as c (c.url)}
        <button class="cand" class:main={c.main} disabled={busy} onclick={() => choose(c)} title={c.main ? 'העטיפה הנוכחית' : 'לבחירה'}>
          <img src={c.url} alt="" onerror={(e) => ((e.currentTarget as HTMLElement).closest('button')!.style.display = 'none')} />
          <span class="small">{SOURCE[c.source] ?? c.source}{c.width ? ` · ${c.width}×${c.height}` : ''}{c.main ? ' · ראשית' : ''}</span>
        </button>
      {/each}
    </div>
    {#if !loading && !items.length}<p class="muted">לא נמצאו עטיפות. אפשר להעלות תמונה.</p>{/if}
  </div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.35); display: flex; align-items: center; justify-content: center; z-index: 50; }
  .dialog { background: var(--panel); border-radius: 10px; padding: 14px 18px; width: min(900px, 94vw); max-height: 88vh; overflow: auto; }
  header { display: flex; gap: 8px; align-items: center; } h2 { margin: 0; font-size: 18px; } .spacer { flex: 1; }
  .up { cursor: pointer; color: var(--accent); text-decoration: underline; } .up input { display: none; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: 12px; margin-top: 12px; }
  .cand { display: flex; flex-direction: column; gap: 4px; align-items: center; padding: 6px; border: 2px solid var(--line); background: var(--panel); }
  .cand.main { border-color: var(--accent); }
  .cand img { width: 120px; height: 180px; object-fit: contain; background: #fff; }
  .small { font-size: 11px; color: var(--muted); } .err { color: var(--danger); }
</style>
