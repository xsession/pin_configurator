// A yes-or-no question drawn in the page. The browser's own confirm() is switched off in the browser pane of an editor and
// in VS Code's web views: it answers "Cancel" without showing anything, and the step after it never happens.
window.askSure = function askSure(message, yes = 'Yes', careful = false) {
  const [question, ...more] = message.split('\n').filter((line) => line.trim());
  return new Promise((resolve) => {
    const before = document.activeElement;
    const dark = getComputedStyle(document.body), box = document.createElement('dialog');
    box.setAttribute('role', 'alertdialog'); box.setAttribute('aria-label', question);
    box.style.cssText = `position:fixed;inset:0;margin:auto;height:fit-content;width:min(480px,92vw);box-sizing:border-box;padding:16px;border:1px solid #8886;border-radius:4px;color:${dark.color};background:${/^(transparent|rgba\(.*, 0\))$/.test(dark.backgroundColor) ? 'Canvas' : dark.backgroundColor};font:${dark.font};box-shadow:0 12px 40px #0009`;
    const line = (text, style) => { const p = document.createElement('p'); p.textContent = text; p.style.cssText = `margin:0 0 10px;overflow-wrap:anywhere;${style}`; box.append(p); };
    line(question, 'font-weight:600'); more.forEach((text) => line(text, 'font-size:.92em;opacity:.85'));
    const row = document.createElement('div'); row.style.cssText = 'display:flex;justify-content:flex-end;gap:8px;margin-top:14px'; box.append(row);
    const button = (text, answer, main) => {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = text;
      b.style.cssText = `padding:6px 14px;border-radius:4px;border:1px solid #8888;cursor:pointer;font:inherit;${main ? 'background:var(--primary,#2563eb);color:var(--on-primary,#fff)' : 'background:transparent;color:inherit'}`;
      b.onclick = () => done(answer); row.append(b); return b;
    };
    const done = (answer) => { if (!box.isConnected) return; box.close(); box.remove(); before?.focus?.(); resolve(answer); };
    const no = button('Cancel', false, false), go = button(yes, true, true);
    box.addEventListener('cancel', (event) => { event.preventDefault(); done(false); });
    box.addEventListener('keydown', (event) => event.stopPropagation());        // none of the page's shortcuts while it asks
    document.body.append(box); box.showModal(); (careful ? no : go).focus();
  });
};
