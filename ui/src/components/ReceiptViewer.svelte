<!--
  ReceiptViewer.svelte – חלון צפייה בקבלה בתוך האפליקציה.

  הקובץ נמשך עם אסימון הכניסה (fetchBlobUrl) ומוצג מתוך blob:
    תמונה → <img>;  PDF → <iframe>;  HTML → <iframe sandbox> בלי הרשאות
  (בלי סקריפטים וטפסים – קבלה מאתר היא תוכן לא מהימן; גם השרת שולח אותה
  עם CSP sandbox). כתובת ה-blob משתחררת כשהחלון נסגר.

  Props:
    receipt  הקבלה להצגה
    onclose  נקרא בסגירה (כפתור, Esc או לחיצה על הרקע)
-->
<script lang="ts">
  import { fetchBlobUrl, explain } from '../lib/api';
  import type { ReceiptRow } from '../lib/types';

  let { receipt, onclose }: { receipt: ReceiptRow; onclose: () => void } = $props();

  let url = $state('');
  let error = $state('');

  // טעינת הקובץ, ושחרור ה-blob ביציאה
  $effect(() => {
    let current = '';
    fetchBlobUrl(`/api/receipts/${receipt.id}/file`).then((u) => { current = u; url = u; }).catch((e) => (error = explain(e)));
    return () => { if (current) URL.revokeObjectURL(current); };
  });
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && onclose()} />

<!-- svelte-ignore a11y_click_events_have_key_events -->
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="backdrop" onclick={onclose}>
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="viewer" onclick={(e) => e.stopPropagation()}>
    <header>
      <b>{receipt.store ?? 'קבלה'}</b>
      <span class="muted">{receipt.original_name ?? ''}</span>
      <span class="spacer"></span>
      <button onclick={onclose}>סגירה</button>
    </header>
    {#if error}<p class="err">{error}</p>
    {:else if !url}<p class="muted">טוען…</p>
    {:else if receipt.kind === 'image'}<img src={url} alt="קבלה" />
    {:else if receipt.kind === 'html'}<iframe src={url} sandbox="" title="קבלה"></iframe>
    {:else}<iframe src={url} title="קבלה"></iframe>{/if}
  </div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.45); z-index: 60; display: flex; align-items: center; justify-content: center; }
  .viewer { background: var(--panel); border-radius: 10px; width: min(1000px, 92vw); height: 88vh; display: flex; flex-direction: column; overflow: hidden; }
  header { display: flex; gap: 10px; align-items: center; padding: 8px 12px; border-bottom: 1px solid var(--line); }
  .spacer { flex: 1; }
  iframe, img { flex: 1; width: 100%; border: none; background: #fff; min-height: 0; }
  img { object-fit: contain; }
  .err { color: var(--danger); padding: 12px; }
</style>
