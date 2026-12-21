/*
 * In-page drop-down lists for every <select>.
 *
 * The desktop shell (Qt WebEngine on Windows with fractional display scaling)
 * draws the native <select> popup in a separate window sized in device pixels
 * while its content is laid out in CSS pixels. The list then sits in the
 * corner of a large white rectangle. Drawing the list inside the page avoids
 * the native popup entirely and keeps the night palette.
 *
 * The <select> element stays the single source of truth: picking an entry
 * sets select.value and dispatches the same "input" and "change" events a
 * native pick would, so every existing handler keeps working. Lists with
 * `multiple` or `size > 1` are already drawn in the page and are left alone.
 */
(() => {
  "use strict";

  let menu = null; // the open list element, or null
  let owner = null; // the <select> the open list belongs to
  let active = -1; // index of the highlighted entry inside `items`
  let items = []; // [{el, option}] for every selectable entry

  /** True for single-choice drop-downs that would open a native popup. */
  function handled(select) {
    return (
      select instanceof HTMLSelectElement &&
      !select.multiple &&
      !(select.size > 1) &&
      !select.disabled &&
      !select.hasAttribute("data-native")
    );
  }

  /** Remove the open list and return focus to its <select>. */
  function close(refocus = true) {
    if (!menu) return;
    const select = owner;
    try {
      menu.hidePopover?.();
    } catch {
      /* already hidden */
    }
    menu.remove();
    menu = owner = null;
    items = [];
    active = -1;
    window.removeEventListener("resize", onViewport, true);
    document.removeEventListener("scroll", onScroll, true);
    if (refocus && select?.isConnected) select.focus({ preventScroll: true });
  }

  /**
   * Close when the select itself moves: the document or one of its scrolling
   * ancestors scrolled. Other panels (for example the help column following
   * the focused control) may scroll without affecting the open list.
   */
  function onScroll(event) {
    if (!menu || !owner) return;
    const target = event.target;
    if (target === document || target === document.documentElement || target.contains?.(owner)) close(false);
  }

  function onViewport() {
    close(false);
  }

  /** Highlight entry `index` and keep it visible. */
  function highlight(index) {
    if (!items.length) return;
    index = Math.max(0, Math.min(items.length - 1, index));
    items[active]?.el.classList.remove("active");
    active = index;
    items[active].el.classList.add("active");
    items[active].el.scrollIntoView({ block: "nearest" });
  }

  /** Apply the chosen option exactly as a native pick would. */
  function choose(option) {
    const select = owner;
    close();
    if (!select || !option || option.disabled) return;
    if (select.value !== option.value || select.selectedIndex !== option.index) {
      select.selectedIndex = option.index;
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  /** Build one list entry for an <option>. */
  function entry(option) {
    const el = document.createElement("div");
    el.className = "picker-item";
    el.setAttribute("role", "option");
    el.textContent = option.label || option.text;
    if (option.title) el.title = option.title;
    if (option.disabled) el.classList.add("disabled");
    if (option.selected) el.classList.add("selected");
    el.setAttribute("aria-selected", String(option.selected));
    return el;
  }

  /** Place the list under (or above) the select, inside the viewport. */
  function place(select) {
    const box = select.getBoundingClientRect();
    const gap = 3;
    const margin = 8;
    menu.style.minWidth = `${Math.round(box.width)}px`;
    menu.style.maxWidth = `${Math.max(box.width, Math.min(520, innerWidth - 2 * margin))}px`;
    const below = innerHeight - box.bottom - gap - margin;
    const above = box.top - gap - margin;
    const natural = menu.scrollHeight;
    const down = natural <= below || below >= above;
    const room = Math.max(80, down ? below : above);
    menu.style.maxHeight = `${Math.min(room, 360)}px`;
    const height = Math.min(natural, room, 360);
    const width = menu.offsetWidth;
    const left = Math.max(margin, Math.min(box.left, innerWidth - width - margin));
    menu.style.left = `${Math.round(left)}px`;
    menu.style.top = `${Math.round(down ? box.bottom + gap : box.top - gap - height)}px`;
  }

  /** Open the in-page list for `select`. */
  function open(select) {
    close(false);
    owner = select;
    menu = document.createElement("div");
    menu.className = "picker-menu";
    menu.setAttribute("role", "listbox");
    menu.tabIndex = -1;
    // Popovers live in the top layer, so the list also shows above modal dialogs.
    const popover = typeof menu.showPopover === "function";
    if (popover) menu.setAttribute("popover", "manual");

    const add = (option, parent) => {
      const el = entry(option);
      if (!option.disabled) {
        const index = items.length;
        items.push({ el, option });
        el.addEventListener("pointermove", () => {
          if (index !== active) highlight(index);
        });
      }
      el.addEventListener("pointerup", (event) => {
        event.preventDefault();
        if (!option.disabled) choose(option);
      });
      parent.appendChild(el);
    };
    for (const child of select.children) {
      if (child instanceof HTMLOptGroupElement) {
        const head = document.createElement("div");
        head.className = "picker-group";
        head.textContent = child.label;
        menu.appendChild(head);
        for (const option of child.children) {
          if (option instanceof HTMLOptionElement && !option.hidden) add(option, menu);
        }
      } else if (child instanceof HTMLOptionElement && !child.hidden) {
        add(child, menu);
      }
    }
    // Keep pointer presses inside the list from blurring or re-opening anything.
    menu.addEventListener("pointerdown", (event) => event.preventDefault());
    menu.addEventListener("mousedown", (event) => event.preventDefault());

    // A modal dialog makes the rest of the page inert, so a list for a select
    // inside a dialog must be its descendant to receive clicks.
    const host = select.closest("dialog[open]") || document.body;
    host.appendChild(menu);
    if (popover) menu.showPopover();
    place(select);
    const current = items.findIndex((item) => item.option.selected);
    highlight(current < 0 ? 0 : current);
    window.addEventListener("resize", onViewport, true);
    document.addEventListener("scroll", onScroll, true);
  }

  // Mouse: open on press, exactly like the native control. preventDefault on
  // pointerdown alone does not stop Chromium's popup, so mousedown is used.
  document.addEventListener(
    "mousedown",
    (event) => {
      if (menu && !menu.contains(event.target)) {
        const wasOwner = event.target === owner;
        close(false);
        if (wasOwner) {
          event.preventDefault();
          return;
        }
      }
      const select = event.target;
      if (event.button !== 0 || !handled(select)) return;
      event.preventDefault();
      select.focus({ preventScroll: true });
      open(select);
    },
    true,
  );

  // Keyboard: the keys that open the native popup open the in-page list
  // instead; arrows, Enter, Escape, Home/End and typing work inside it.
  let typed = "";
  let typedAt = 0;
  document.addEventListener(
    "keydown",
    (event) => {
      if (menu) {
        const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 8, PageUp: -8 }[event.key];
        if (step) highlight(active + step);
        else if (event.key === "Home") highlight(0);
        else if (event.key === "End") highlight(items.length - 1);
        else if (event.key === "Enter" || event.key === " ") choose(items[active]?.option);
        else if (event.key === "Escape") close();
        else if (event.key === "Tab") {
          close(false);
          return;
        } else if (event.key.length === 1) {
          // Type-ahead: jump to the first entry starting with the typed text.
          const now = Date.now();
          typed = now - typedAt > 700 ? event.key : typed + event.key;
          typedAt = now;
          const text = typed.toLowerCase();
          const hit = items.findIndex((item) => item.el.textContent.toLowerCase().startsWith(text));
          if (hit >= 0) highlight(hit);
        } else return;
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      const select = event.target;
      if (!handled(select)) return;
      const opens =
        event.key === " " ||
        event.key === "F4" ||
        (event.altKey && (event.key === "ArrowDown" || event.key === "ArrowUp"));
      if (!opens) return;
      event.preventDefault();
      event.stopPropagation();
      open(select);
    },
    true,
  );

  // A select that is removed or re-rendered while its list is open closes it.
  document.addEventListener("focusout", (event) => {
    if (menu && event.target === owner && !menu.contains(event.relatedTarget)) {
      setTimeout(() => {
        if (menu && document.activeElement !== owner) close(false);
      }, 0);
    }
  });

  window.metirPicker = { close, isOpen: () => !!menu };
})();
