// The same as embeddyn/mechatronics/gui/static/selects.js; this page switches it on itself.
// The list of every drop-down, drawn in the page. The browser's own list is a separate window: inside a
// framed or scaled page (the browser pane of an editor, a remote desktop) it can open somewhere else, cut off, and a
// click where it should be does nothing. This one opens under its field, can be searched when it is long, and the
// <select> itself stays: its value and its "change" event work as before.
let box = null, owner = null;
const LOOK = `
.select-list { position: fixed; z-index: 100000; display: flex; flex-direction: column; box-sizing: border-box; max-width: min(460px, calc(100vw - 8px)); margin: 0; outline: none; color: var(--sl-text); background: var(--sl-ground); border: 1px solid var(--sl-mark); border-radius: 5px; box-shadow: 0 8px 28px #0008; overflow: hidden; font: var(--sl-font); text-align: left; }
.select-list > input { flex: none; box-sizing: border-box; width: auto; margin: 5px; height: 26px; padding: 0 7px; color: inherit; background: transparent; border: 1px solid color-mix(in srgb, var(--sl-text) 30%, transparent); border-radius: 3px; font: inherit; outline: none; }
.select-list .rows { overflow: auto; padding: 3px; min-height: 0; }
.select-list .head { padding: 7px 8px 3px; color: var(--sl-mark); font-size: 11px; font-weight: 600; }
.select-list .row { padding: 5px 10px; border-radius: 2px; cursor: pointer; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.select-list .row.marked { background: color-mix(in srgb, var(--sl-mark) 24%, transparent); }
.select-list .row[aria-selected=true] { box-shadow: inset 2px 0 var(--sl-mark); }
.select-list .row[aria-disabled=true] { opacity: .45; cursor: default; }
.select-list small { opacity: .65; }
.select-list [hidden] { display: none; }
select[data-open] { outline: 1px solid var(--accent, #3b82f6); }
input[data-list] { background-image: linear-gradient(45deg, transparent 50%, #8b939e 50%), linear-gradient(-45deg, transparent 50%, #8b939e 50%); background-position: right 10px center, right 6px center; background-size: 4px 4px; background-repeat: no-repeat; padding-right: 18px; }`;
/** Takes the colours of the field, so that the list fits every page and theme. */
function dress(panel, field) {
  const own = getComputedStyle(field), solid = (color) => !/^(transparent|rgba\(.*, 0(\.\d+)?\))$/.test(color);
  let ground = own.backgroundColor;
  for (let node = field.parentElement; node && !solid(ground); node = node.parentElement) ground = getComputedStyle(node).backgroundColor;
  panel.style.setProperty('--sl-ground', solid(ground) ? ground : '#ffffff');
  panel.style.setProperty('--sl-text', own.color);
  panel.style.setProperty('--sl-font', `${own.fontWeight} ${Math.max(12, parseFloat(own.fontSize))}px ${own.fontFamily}`);
  panel.style.setProperty('--sl-mark', getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#3b82f6');
}
const FIND_FROM = 12;
const words = (text) => text.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f]/g, '');

export function closeList(focus = false) {
  const was = owner;
  box?.remove();
  box = owner = null;
  was?.removeAttribute('data-open');
  if (focus && was?.isConnected) was.focus({ preventScroll: true });
}

function pick(select, option) {
  const changed = select.options[select.selectedIndex] !== option;
  closeList(true);
  if (!changed || option.disabled) return;
  option.selected = true;
  select.dispatchEvent(new Event('input', { bubbles: true }));
  select.dispatchEvent(new Event('change', { bubbles: true }));
}

/** Puts a list under its field, or above it when there is no room below. */
function place(panel, over, most) {
  dress(panel, over);
  const field = over.getBoundingClientRect(), below = innerHeight - field.bottom - 8, above = field.top - 8, up = below < 220 && above > below;
  panel.style.minWidth = `${field.width}px`;
  panel.style.maxHeight = `${Math.max(120, Math.min(most, up ? above : below))}px`;
  const width = panel.getBoundingClientRect().width;
  panel.style.left = `${Math.max(4, Math.min(field.left, innerWidth - width - 4))}px`;
  if (up) panel.style.bottom = `${innerHeight - field.top + 2}px`; else panel.style.top = `${field.bottom + 2}px`;
}

export function openList(select) {
  closeList();
  owner = select;
  select.setAttribute('data-open', '');
  box = document.createElement('div');
  box.className = 'select-list';
  const list = document.createElement('div'), rows = [];
  list.className = 'rows';
  list.setAttribute('role', 'listbox');
  const add = (option) => {
    if (option.hidden) return;
    const row = document.createElement('div');
    row.className = 'row';
    row.setAttribute('role', 'option');
    row.setAttribute('aria-selected', String(option.selected));
    row.setAttribute('aria-disabled', String(option.disabled));
    row.textContent = option.label || option.text || '\u00a0';
    if (option.title) row.title = option.title;
    row.addEventListener('mousemove', () => mark(row));
    row.addEventListener('click', () => { if (!option.disabled) pick(select, option); });
    rows.push({ row, option, text: words(`${option.text} ${option.parentElement.label || ''}`) });
    list.append(row);
  };
  for (const child of select.children) {
    if (child.tagName !== 'OPTGROUP') { add(child); continue; }
    if (!child.children.length) continue;
    const head = document.createElement('div');
    head.className = 'head';
    head.textContent = child.label;
    list.append(head);
    for (const option of child.children) add(option);
  }
  let marked = null;
  const shown = () => rows.filter((r) => !r.row.hidden && !r.option.disabled);
  const mark = (row, scroll = false) => { marked?.classList.remove('marked'); marked = row; row?.classList.add('marked'); if (scroll) row?.scrollIntoView({ block: 'nearest' }); };
  let find = null;
  if (rows.length >= FIND_FROM) {
    find = document.createElement('input');
    find.type = 'search';
    find.placeholder = 'Search…';
    find.setAttribute('aria-label', 'Search the list');
    find.addEventListener('input', (e) => {
      e.stopPropagation();
      const wanted = words(find.value).split(/\s+/).filter(Boolean);
      for (const r of rows) r.row.hidden = (wanted.length && r.option.value === '') || !wanted.every((w) => r.text.includes(w));
      for (const head of list.querySelectorAll('.head')) { let next = head.nextElementSibling, any = false; while (next && !next.classList.contains('head')) { any ||= !next.hidden; next = next.nextElementSibling; } head.hidden = !any; }
      mark(shown()[0]?.row || null, true);
    });
    find.addEventListener('change', (e) => e.stopPropagation());
    box.append(find);
  }
  box.append(list);
  let typed = '', last = 0;
  box.addEventListener('keydown', (e) => {
    e.stopPropagation();
    const all = shown(), at = all.findIndex((r) => r.row === marked);
    const go = { ArrowDown: at + 1, ArrowUp: at - 1, PageDown: at + 10, PageUp: at - 10, ...(find ? {} : { Home: 0, End: all.length - 1 }) }[e.key];
    if (go !== undefined) { e.preventDefault(); mark(all[Math.max(0, Math.min(all.length - 1, go))]?.row || null, true); }
    else if (e.key === 'Enter' || (e.key === ' ' && !find)) { e.preventDefault(); if (all[at]) pick(select, all[at].option); }
    else if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); closeList(true); }
    else if (!find && e.key.length === 1) {                              // a short list: go to what begins with the letters
      typed = Date.now() - last > 800 ? e.key : typed + e.key;
      last = Date.now();
      const hit = all.find((r) => r.text.startsWith(words(typed)));
      if (hit) mark(hit.row, true);
    }
  });
  (select.closest('dialog') || document.body).append(box);             // a modal dialog covers everything outside it
  place(box, select, 460);
  box.tabIndex = -1;
  (find || box).focus({ preventScroll: true });
  mark(rows.find((r) => r.option.selected && !r.option.disabled)?.row || shown()[0]?.row || null, true);
}

const plain = (target) => { const select = target instanceof Element ? target.closest('select') : null; return select && !select.multiple && select.size <= 1 && !select.disabled ? select : null; };
// -- fields with suggestions (<input list>) ---------------------------------------------------------------------------
const LIMIT = 200;
function closeHints() { hints?.box.remove(); hints = null; }
let hints = null;
/** Shows the suggestions of a field; the field keeps the keyboard. `all`: also those that do not fit what is typed. */
function showHints(input, all) {
  closeHints();
  const source = document.getElementById(input.dataset.list), wanted = all ? [] : words(input.value).split(/\s+/).filter(Boolean);
  const found = [...(source?.options || [])].filter((o) => { const text = words(`${o.value} ${o.label || o.text}`); return wanted.every((w) => text.includes(w)); }).slice(0, LIMIT);
  if (!found.length || (found.length === 1 && found[0].value === input.value)) return;
  const panel = document.createElement('div'), list = document.createElement('div');
  panel.className = 'select-list';
  list.className = 'rows';
  list.setAttribute('role', 'listbox');
  const rows = found.map((option) => {
    const row = document.createElement('div'), more = option.label && option.label !== option.value ? option.label : '';
    row.className = 'row';
    row.setAttribute('role', 'option');
    row.setAttribute('aria-selected', String(option.value === input.value));
    row.textContent = option.value;
    if (more) { const small = document.createElement('small'); small.textContent = `  ${more}`; row.append(small); }
    row.addEventListener('mousedown', (e) => { e.preventDefault(); take(input, option.value); });
    list.append(row);
    return row;
  });
  panel.append(list);
  hints = { box: panel, input, rows, values: found.map((o) => o.value), at: -1 };
  (input.closest('dialog') || document.body).append(panel);
  place(panel, input, 320);
}
function take(input, value) {
  closeHints();
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);      // past a framework's own setter, so that it sees the change
  input.dispatchEvent(new Event('input', { bubbles: true }));
  closeHints();                                                          // the event above showed them again
  input.dispatchEvent(new Event('change', { bubbles: true }));
}
const hinted = (target) => {
  if (!(target instanceof HTMLInputElement) || target.disabled || target.readOnly) return null;
  if (target.hasAttribute('list')) { target.dataset.list = target.getAttribute('list'); target.removeAttribute('list'); }      // the browser's own list stays away
  return target.dataset.list ? target : null;
};

export function installSelects() {
  const sheet = new CSSStyleSheet();                                     // a constructed sheet: allowed under a strict style policy too
  sheet.replaceSync(LOOK);
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  window.addEventListener('focusin', (e) => { hinted(e.target); if (hints && hints.input !== e.target) closeHints(); }, true);
  window.addEventListener('focusout', (e) => { if (hints?.input === e.target) closeHints(); }, true);
  window.addEventListener('mousedown', (e) => { const input = e.button === 0 && hinted(e.target); if (input && hints?.input === input) closeHints(); else if (input) showHints(input, true); }, true);
  window.addEventListener('input', (e) => { const input = hinted(e.target); if (input && document.activeElement === input) showHints(input, false); }, true);
  window.addEventListener('keydown', (e) => {
    const input = hinted(e.target);
    if (!input) return;
    if (!hints) { if (e.key === 'ArrowDown') { e.preventDefault(); showHints(input, true); } return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      hints.rows[hints.at]?.classList.remove('marked');
      hints.at = Math.max(0, Math.min(hints.rows.length - 1, hints.at + (e.key === 'ArrowDown' ? 1 : -1)));
      hints.rows[hints.at].classList.add('marked');
      hints.rows[hints.at].scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'Enter' && hints.at >= 0) { e.preventDefault(); e.stopPropagation(); take(input, hints.values[hints.at]); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeHints(); }
    else if (e.key === 'Enter' || e.key === 'Tab') closeHints();
  }, true);
  window.addEventListener('mousedown', (e) => {
    if (box?.contains(e.target) || hints?.box.contains(e.target)) return;
    const select = plain(e.target), again = select && select === owner;
    if (box) closeList();
    if (!select || e.button !== 0) return;
    e.preventDefault();
    if (!again) openList(select);
  }, true);
  window.addEventListener('keydown', (e) => {
    const select = !box && !e.ctrlKey && !e.metaKey && plain(e.target);  // Ctrl+Enter belongs to the page
    if (!select || !([' ', 'Enter', 'F4'].includes(e.key) || (e.altKey && ['ArrowDown', 'ArrowUp'].includes(e.key)))) return;
    e.preventDefault();
    e.stopPropagation();
    openList(select);
  }, true);
  window.addEventListener('resize', () => { closeList(); closeHints(); });
  window.addEventListener('blur', () => closeList());
  window.addEventListener('wheel', (e) => { if (box && !box.contains(e.target)) closeList(); if (hints && !hints.box.contains(e.target)) closeHints(); }, { capture: true, passive: true });
}

installSelects();
