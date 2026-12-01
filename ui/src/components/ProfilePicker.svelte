<!--
  ProfilePicker.svelte – מסך הפתיחה: בחירת פרופיל (סעיף 4.4).
  לחיצה על פרופיל בלי PIN נכנסת מיד; עם PIN – מופיע שדה לקוד.
-->
<script lang="ts">
  import { onMount } from 'svelte';
  import { api } from '../lib/api';
  import { enter } from '../lib/state.svelte';
  import type { Profile } from '../lib/types';

  let profiles: Profile[] = $state([]);
  let chosen: Profile | null = $state(null);
  let pin = $state('');
  let error = $state('');

  onMount(async () => {
    profiles = await api.profiles();
  });

  /** נכנסת לפרופיל שנבחר; אם יש לו PIN – רק אחרי שהוקלד. */
  async function choose(p: Profile): Promise<void> {
    error = '';
    if (p.has_pin && chosen?.id !== p.id) {
      chosen = p;
      pin = '';
      return;
    }
    try {
      await enter(p.id, p.has_pin ? pin : undefined);
    } catch {
      error = 'קוד שגוי';
    }
  }
</script>

<div class="wrap">
  <h1>ספריה ביתית</h1>
  <p class="muted">מי משתמש עכשיו?</p>
  <div class="grid">
    {#each profiles as p (p.id)}
      <button class="profile" style:--c={p.color ?? 'var(--accent)'} onclick={() => choose(p)}>
        <span class="avatar">{p.name.slice(0, 1)}</span>
        <span>{p.name}</span>
      </button>
    {/each}
  </div>
  {#if chosen}
    <!-- svelte-ignore a11y_autofocus -->
    <form onsubmit={(e) => { e.preventDefault(); choose(chosen!); }}>
      <input type="password" inputmode="numeric" placeholder="קוד PIN של {chosen.name}" bind:value={pin} autofocus />
      <button class="primary">כניסה</button>
    </form>
  {/if}
  {#if error}<p class="err">{error}</p>{/if}
</div>

<style>
  .wrap { height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; }
  h1 { margin: 0; font-weight: 600; }
  .grid { display: flex; gap: 16px; flex-wrap: wrap; justify-content: center; }
  .profile { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 16px 22px; min-width: 120px; }
  .avatar { width: 56px; height: 56px; border-radius: 50%; background: var(--c); color: #fff; font-size: 24px;
    display: flex; align-items: center; justify-content: center; }
  form { display: flex; gap: 8px; }
  .err { color: var(--danger); }
</style>
