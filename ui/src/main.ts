/**
 * main.ts – נקודת הכניסה של הממשק: טוענת את העיצוב ומרכיבה את App לתוך #app.
 *
 * מהדורת Windows: חלון האפליקציה הוא Microsoft Edge WebView2, ובו כמה קיצורים
 * של דפדפן שלא מתאימים לאפליקציה:
 *   - Alt+← / Alt+→ ולחצני "אחורה/קדימה" בעכבר – ניווט בהיסטוריה, שהיה מחזיר
 *     את החלון למסך "טוען…" שלפני הממשק. Alt+חצים משמשים אצלנו לדפדוף בציר
 *     "אותו סופר" (BookView), ולכן חוסמים רק את הניווט ולא את המקש עצמו.
 *   - F5 / Ctrl+R – רענון מנתק את הפרופיל באמצע עבודה; מרעננים את הנתונים בלבד.
 *   - Ctrl+גלגלת / Ctrl+= / Ctrl+- (זום) נשארים – הם שימושיים.
 */
import { mount } from 'svelte';
import './app.css';
import App from './App.svelte';
import { app as state, reloadRows } from './lib/state.svelte';

window.addEventListener('keydown', (e) => {
  if (e.altKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) e.preventDefault();
  if (e.key === 'BrowserBack' || e.key === 'BrowserForward') e.preventDefault();
  if (e.key === 'F5' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'r')) {
    e.preventDefault();
    if (state.user) reloadRows();
  }
}, { capture: false });

for (const type of ['mousedown', 'mouseup', 'auxclick'] as const) {
  window.addEventListener(type, (e) => { if (e.button === 3 || e.button === 4) e.preventDefault(); });
}

const app = mount(App, { target: document.getElementById('app')! });

export default app;
