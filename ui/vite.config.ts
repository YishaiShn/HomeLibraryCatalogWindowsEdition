// הגדרות הבנייה של הממשק.
// npm run build → הקבצים נכתבים ל-src/homelib/ui_dist, ומשם השרת מגיש אותם.
// npm run dev → שרת פיתוח שמעביר את /api לשרת המקומי ב-127.0.0.1:8765 (homelib serve).
import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

export default defineConfig({
  plugins: [svelte()],
  base: './',
  build: { outDir: '../src/homelib/ui_dist', emptyOutDir: true },
  server: { proxy: { '/api': 'http://127.0.0.1:8765' } },
});
