"use strict";
// This panel lives outside the analysis area. Opening it must never call
// render(), commit a form, replace a grid, or add an entry to study history.
(() => {
  const panel = $("#context-help");
  const main = $("#main");
  const guide = $("#help-guide");
  const reading = $("#help-reading");
  const toggle = $("#help-toggle");
  const stepsButton = $("#help-steps");
  const termsButton = $("#help-terms");
  const dock = matchMedia("(min-width: 1240px)");
  const preference = "metir.pageHelp";
  const guides = { ...pageGuides, ...discoveryGuides };
  let previous, highlight, lastView;
  let termsOpen = false;
  let stepOffset = 0;
  let dockOpen = true;

  // A restricted browser may block storage. The in-memory choice still works.
  try {
    dockOpen = localStorage.getItem(preference) !== "hidden";
  } catch {}

  sym.book =
    "M12 6C9 4 5 4 2 5v14c3-1 7-1 10 1 3-2 7-2 10-1V5c-3-1-7-1-10 1v14";
  sym.locate =
    "M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5M9 12a3 3 0 1 1 6 0 3 3 0 1 1-6 0";
  sym.idea = "M9 17c0-3-4-4-4-8a7 7 0 0 1 14 0c0 4-4 5-4 8H9Zm1 4h4";

  // Only watch view containers whose children are replaced directly by a
  // tool. Avoid observing table cells, SVG points or each keystroke in a grid.
  const views = new MutationObserver(bindView);
  function bindView() {
    views.disconnect();
    if (guide.hidden) return;
    views.observe(main, { childList: true });
    for (const id of [
      "proc-panel",
      "pca-results",
      "ins-results",
      "du-out",
      "pathways",
      "ref-results",
      "audit-table",
    ]) {
      const host = document.getElementById(id);
      if (host) views.observe(host, { childList: true });
    }
    refresh();
  }
  main.addEventListener("change", (event) => {
    if (event.target.closest("#pw-form, #du-form")) refresh();
  });
  main.addEventListener("input", (event) => {
    if (event.target.closest("#du-form")) refresh();
  });

  // Match named tabs without copying their state into the study or reading
  // the contents of a user's table, notes or sample names.
  function currentTab() {
    const controls = {
      processing: ".proc-tabs .active",
      explore: ".inspect .tabs .active",
      results: ".evidence-tabs .active",
      fit: "[data-act^=stat-].soft",
      insights: "[data-ins-tab].active",
      dual: "#du-out:not([hidden]) [data-du-tab].soft",
      blocks: "[data-blktab].on",
    };
    if (page === "pathways") return $("#pw-tab")?.value;
    return controls[page] && main.querySelector(controls[page])?.textContent;
  }

  function lesson() {
    const { goal, steps, takeaway } = guides[page]();
    const items = steps
      .map(([name, text, selector]) => {
        const target = selector && main.querySelector(selector);
        // Avoid forcing an extra synchronous layout of a large feature table.
        const heading =
          target &&
          !target.closest("[hidden], details:not([open]) > :not(summary)")
            ? `<button data-locate="${esc(selector)}" title="Show on page" aria-label="Show on page, ${esc(name)}">
            ${esc(name)}${icon("locate", 15)}</button>`
            : `<strong>${esc(name)}</strong>`;
        return `<li>${heading}<p>${esc(text)}</p></li>`;
      })
      .join("");
    return `<p class="help-goal">${esc(goal)}</p>
      <ol>${items}</ol>
      <div class="help-interpret"><strong>${icon("idea", 16)} What to take away</strong>
        <p>${esc(takeaway)}</p></div>`;
  }

  // Selecting another point on the same plot preserves reading position.
  // Changing tools or result tabs takes the reader to the new instructions.
  function refresh() {
    if (guide.hidden || !main.firstElementChild) return;
    const title = $("nav button.active").textContent.trim();
    const tab = currentTab();
    const view = [page, tab, mode].join("/");
    if (lastView !== view) {
      lastView = view;
      termsOpen = false;
      stepOffset = 0;
    }
    const body = termsOpen
      ? "<dl>" +
        helpTerms(page)
          .map(([name, text]) => `<dt>${esc(name)}</dt><dd>${esc(text)}</dd>`)
          .join("") +
        "</dl>"
      : lesson();
    const html = `<div class="help-topic" aria-live="polite"><h2 id="help-title">${esc(title)}</h2>
      ${tab ? `<span>${esc(tab)}</span>` : ""}</div>${body}`;
    if (html === previous) return;
    previous = html;
    highlight?.cancel();
    stepsButton.setAttribute("aria-pressed", String(!termsOpen));
    termsButton.setAttribute("aria-pressed", String(termsOpen));
    reading.setAttribute(
      "aria-label",
      termsOpen ? "Key terms" : "Page instructions",
    );
    reading.innerHTML = html;
    reading.scrollTop = termsOpen ? 0 : stepOffset;
    if (!termsOpen) stepOffset = 0;
  }

  // On small displays a temporary drawer can be dismissed independently of
  // the desktop preference. The same accessible button handles both states.
  function show(open, remember = false) {
    if (remember && dock.matches) {
      dockOpen = open;
      try {
        localStorage.setItem(preference, open ? "shown" : "hidden");
      } catch {}
    }
    guide.hidden = !open;
    panel.classList.toggle("help-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute("aria-label", open ? "Hide help" : "Show help");
    toggle.title = open ? "Hide help (Esc)" : "Show help for this page";
    toggle.innerHTML = open
      ? "Hide" + icon("right", 15)
      : icon("book", 18) + "<span>Help</span>" + icon("left", 14);
    if (!open) highlight?.cancel();
    bindView();
  }

  // Locate the current element afresh, since clicking a row can replace it.
  // Highlight the container only. Never activate the control or edit the SVG.
  reading.addEventListener("click", (event) => {
    const button = event.target.closest("[data-locate]");
    if (!button) return;
    const target = main.querySelector(button.dataset.locate);
    if (!target) return;
    if (!dock.matches) {
      show(false);
      toggle.focus({ preventScroll: true });
    }
    target.scrollIntoView({ block: "nearest", inline: "nearest" });
    highlight?.cancel();
    highlight = target.animate(
      { outline: "2px solid #55e2c6", outlineOffset: "-2px" },
      { duration: 2300, easing: "steps(1, start)" },
    );
  });

  stepsButton.insertAdjacentHTML("afterbegin", icon("book", 18));
  stepsButton.addEventListener("click", () => {
    termsOpen = false;
    refresh();
  });
  termsButton.addEventListener("click", () => {
    if (termsOpen) return;
    stepOffset = reading.scrollTop;
    termsOpen = true;
    refresh();
  });
  toggle.addEventListener("click", () => show(guide.hidden, true));
  dock.addEventListener("change", () => show(dock.matches && dockOpen));
  // A user reading with the arrow keys should never change the selected ion.
  panel.addEventListener("keydown", (event) => {
    if (event.key.startsWith("Arrow")) event.stopPropagation();
  });
  document.addEventListener("keydown", (event) => {
    if (
      event.key !== "Escape" ||
      guide.hidden ||
      event.defaultPrevented ||
      $("dialog[open], .tour-layer") ||
      event.target.matches("input, textarea, select, [contenteditable]")
    )
      return;
    const inPanel = panel.contains(document.activeElement);
    show(false, true);
    if (inPanel) toggle.focus({ preventScroll: true });
  });
  function dismissDrawer(event) {
    if (!dock.matches && !guide.hidden && !panel.contains(event.target))
      show(false);
  }
  document.addEventListener("pointerdown", dismissDrawer);
  document.addEventListener("focusin", dismissDrawer);
  show(dock.matches && dockOpen);
})();
