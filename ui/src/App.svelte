<!--
  App.svelte – שלד האפליקציה: מחליף בין המסכים לפי app.screen.
    login  – בחירת פרופיל (ProfilePicker)
    table  – הטבלה המלאה (TopBar + BookTable)
    book   – ספר בודד עם דפדוף (BookView)
    review – התור "לאישור" (ReviewQueue)
    add      – הוספת ספר (AddBook)
    entities – ניהול סופרים / מתרגמים / עורכים / הוצאות (Entities)
    genres   – ניהול עץ הז'אנרים (Genres)
    receipts – קבלות (Receipts)
    stats    – סטטיסטיקות קריאה (Stats)
    scan     – סריקה רציפה וטיוטות (Scan)
    import   – ייבוא קובץ ברקודים (BarcodeImport)
    lookup   – ספקים ו-AI: הגדרות ועלות (LookupSettings)
    keys     – מפתחות API: הזנה, בדיקה ומחיקה; נשמרים במנהל האישורים של Windows (ApiKeys; מנהל)

  מהדורת Windows: אין סנכרון עם Notion.
-->
<script lang="ts">
  import { app } from './lib/state.svelte';
  import ProfilePicker from './components/ProfilePicker.svelte';
  import TopBar from './components/TopBar.svelte';
  import BookTable from './components/BookTable.svelte';
  import BookView from './components/BookView.svelte';
  import ReviewQueue from './components/ReviewQueue.svelte';
  import AddBook from './components/AddBook.svelte';
  import Entities from './components/Entities.svelte';
  import Genres from './components/Genres.svelte';
  import Receipts from './components/Receipts.svelte';
  import Stats from './components/Stats.svelte';
  import ApiKeys from './components/ApiKeys.svelte';
  import Scan from './components/Scan.svelte';
  import BarcodeImport from './components/BarcodeImport.svelte';
  import LookupSettings from './components/LookupSettings.svelte';
</script>

{#if app.screen === 'login'}
  <ProfilePicker />
{:else}
  <div class="shell">
    <TopBar />
    <main>
      {#if app.screen === 'table'}
        <BookTable />
      {:else if app.screen === 'book' && app.bookId != null}
        <BookView />
      {:else if app.screen === 'review'}
        <ReviewQueue />
      {:else if app.screen === 'add'}
        <AddBook />
      {:else if app.screen === 'entities'}
        <Entities />
      {:else if app.screen === 'genres'}
        <Genres />
      {:else if app.screen === 'receipts'}
        <Receipts />
      {:else if app.screen === 'stats'}
        <Stats />
      {:else if app.screen === 'scan'}
        <Scan />
      {:else if app.screen === 'import'}
        <BarcodeImport />
      {:else if app.screen === 'lookup'}
        <LookupSettings />
      {:else if app.screen === 'keys'}
        <ApiKeys />
      {/if}
    </main>
  </div>
{/if}

<style>
  .shell { display: flex; flex-direction: column; height: 100%; }
  main { flex: 1; min-height: 0; display: flex; flex-direction: column; }
</style>
