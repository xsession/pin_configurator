(() => {
  "use strict";
  // The menu of the right mouse button (and of the menu key), the same in all of embeddyn's tools.
  /** A command, a heading (a string) or a line (null). */
  // Built from the same source as the menus of embeddyn's other tools (openocd/gui/src/utils/contextMenu.ts).
  let box;
  function closeMenu() { box?.remove(); box = undefined; }
  function openMenu(event, items) {
    event.preventDefault();
    event.stopPropagation?.();
    closeMenu();
    const back = document.activeElement;
    const menu = box = document.createElement('div');
    menu.className = 'context-menu';
    menu.setAttribute('role', 'menu');
    menu.tabIndex = -1;
    for (const item of items) {
      if (item === null) {
        if (menu.lastElementChild && menu.lastElementChild.tagName !== 'HR')
          menu.append(document.createElement('hr'));
        continue;
      }
      if (typeof item === 'string') {
        const head = document.createElement('div');
        head.className = 'head';
        head.textContent = item;
        menu.append(head);
        continue;
      }
      const button = document.createElement('button');
      button.type = 'button';
      button.setAttribute('role', 'menuitem');
      const label = document.createElement('span');
      label.textContent = item.label;
      button.append(label);
      button.disabled = Boolean(item.off);
      if (item.title)
        button.title = item.title;
      if (item.danger)
        button.classList.add('danger');
      if (item.keys) {
        const keys = document.createElement('kbd');
        keys.textContent = item.keys;
        button.append(keys);
      }
      button.addEventListener('click', () => { closeMenu(); back?.focus?.({ preventScroll: true }); void item.run(); });
      menu.append(button);
    }
    document.body.append(menu);
    // the menu key has no pointer: open at the element it was pressed on
    const at = !event.clientX && !event.clientY && event.currentTarget instanceof Element ? event.currentTarget.getBoundingClientRect() : undefined;
    const x = at ? at.left + 12 : event.clientX, y = at ? Math.min(at.bottom, innerHeight - 40) : event.clientY;
    const { width, height } = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(4, Math.min(x, innerWidth - width - 4))}px`;
    menu.style.top = `${Math.max(4, Math.min(y, innerHeight - height - 4))}px`;
    menu.addEventListener('contextmenu', e => e.preventDefault());
    menu.addEventListener('keydown', e => {
      const all = [...menu.querySelectorAll('button:not(:disabled)')], now = all.indexOf(document.activeElement);
      const go = { ArrowDown: now + 1, ArrowUp: now < 0 ? all.length - 1 : now - 1, Home: 0, End: all.length - 1 }[e.key];
      if (go !== undefined) {
        e.preventDefault();
        all[(go + all.length) % all.length]?.focus();
      }
      else if (e.key === 'Escape' || e.key === 'Tab') {
        e.preventDefault();
        closeMenu();
        back?.focus?.({ preventScroll: true });
      }
      e.stopPropagation();
    });
    menu.focus({ preventScroll: true });
  }
  const outside = (e) => { if (box && !box.contains(e.target))
    closeMenu(); };
  if (typeof window !== 'undefined') {
    window.addEventListener('pointerdown', outside, true);
    window.addEventListener('wheel', outside, { capture: true, passive: true });
    window.addEventListener('blur', closeMenu);
  }
  /** Copies text, also inside a frame of the Lab, where the browser may refuse the clipboard interface. */
  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    }
    catch { /* the older way below */ }
    const area = document.createElement('textarea');
    area.value = text;
    area.style.cssText = 'position:fixed;opacity:0';
    document.body.append(area);
    area.select();
    document.execCommand('copy');
    area.remove();
  }
  const copyItem = (label, text) => ({ label, off: !text, run: () => copyText(text) });
  window.contextMenu = { open: openMenu, close: closeMenu, copy: copyText, copyItem };
})();
