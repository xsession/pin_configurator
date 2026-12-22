// Light or dark, set before the first paint. A page around this one (the embeddyn Lab) says which: in the address
// (?theme=light) and, when it changes, as a message {type: 'embeddyn:theme', theme}. Its word goes over the saved choice.
(() => {
  const root = document.documentElement, KEY = 'zpincfg_theme', known = (theme) => theme === 'light' || theme === 'dark';
  const framed = window.parent !== window;
  const show = (theme) => {
    root.dataset.theme = theme;
    document.dispatchEvent(new CustomEvent('theme-change', { detail: theme }));
  };
  const given = new URLSearchParams(location.search).get('theme');
  let saved = null;
  try { saved = localStorage.getItem(KEY); } catch { /* no storage: dark */ }
  root.dataset.theme = known(given) ? given : known(saved) ? saved : 'dark';
  root.classList.toggle('framed', framed);
  window.addEventListener('message', (event) => {
    if (framed && event.source === window.parent && event.data?.type === 'embeddyn:theme' && known(event.data.theme)) show(event.data.theme);
  });
  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('btnTheme')?.addEventListener('click', () => {
      const next = root.dataset.theme === 'light' ? 'dark' : 'light';
      try { localStorage.setItem(KEY, next); } catch { /* only for this visit */ }
      show(next);
    });
  });
})();
