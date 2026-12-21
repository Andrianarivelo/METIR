"use strict";
// The help reader never re-renders a tool, runs a model or writes to a study.
// Modal dialogs use their own reader inside the browser's active top layer.
(() => {
  const panel = $("#context-help");
  const main = $("#main");
  const guide = $("#help-guide");
  const toggle = $("#help-toggle");
  const dock = matchMedia("(min-width: 1240px)");
  const preference = "metir.pageHelp";
  const guides = { ...pageGuides, ...discoveryGuides, search: matchGuide };
  let dockOpen = true;
  try {
    dockOpen = localStorage.getItem(preference) !== "hidden";
  } catch {}

  sym.book =
    "M12 6C9 4 5 4 2 5v14c3-1 7-1 10 1 3-2 7-2 10-1V5c-3-1-7-1-10 1v14";
  sym.locate =
    "M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5M9 12a3 3 0 1 1 6 0 3 3 0 1 1-6 0";
  sym.idea = "M9 17c0-3-4-4-4-8a7 7 0 0 1 14 0c0 4-4 5-4 8H9Zm1 4h4";

  // Prefer a visible summary over a control inside a collapsed form. Never
  // open a disclosure in the user's work or measure a full table to locate it.
  function targetFor(root, selector) {
    const target = selector && root.querySelector(selector);
    if (!target || target.closest("[hidden], [inert]")) return null;
    const closed = target.closest("details:not([open])");
    return closed && closed !== target
      ? closed.querySelector("summary")
      : target;
  }

  function lesson(root, { goal, steps, takeaway }) {
    const items = steps
      .map(([name, text, selector, detail]) => {
        const heading = targetFor(root, selector)
          ? `<button type="button" data-locate="${esc(selector)}" title="Show on page" aria-label="Show on page, ${esc(name)}">
            ${esc(name)}${icon("locate", 15)}</button>`
          : `<strong>${esc(name)}</strong>`;
        const more = detail
          ? `<details class="help-more"><summary>More detail</summary><p>${esc(detail)}</p></details>`
          : "";
        return `<li>${heading}<p>${esc(text)}</p>${more}</li>`;
      })
      .join("");
    return `<p class="help-goal">${esc(goal)}</p>
      <ol>${items}</ol>
      <div class="help-interpret"><strong>${icon("idea", 16)} What to take away</strong>
        <p>${esc(takeaway)}</p></div>`;
  }

  // Store reading state separately from analysis state. Changes within a view
  // keep expanded explanations and the reader's place, including after Terms.
  function reader(root, container, titleID, dismiss) {
    const pane = container.querySelector(".help-reading");
    const [stepsButton, termsButton] = container.querySelectorAll(
      ".help-heading button",
    );
    stepsButton.insertAdjacentHTML("afterbegin", icon("book", 18));
    let current, previous, highlight, activeSetting;
    let terms = false;
    let offsets = [0, 0];
    const expanded = new Set();

    function draw(view = current) {
      if (!view) return;
      const changed = current?.key !== view.key;
      if (changed) {
        terms = false;
        offsets = [0, 0];
        expanded.clear();
        if (!activeSetting?.isConnected) activeSetting = null;
      } else {
        const wasTerms = termsButton.getAttribute("aria-pressed") === "true";
        offsets[Number(wasTerms)] = pane.scrollTop;
        if (!wasTerms) {
          expanded.clear();
          for (const el of pane.querySelectorAll(".help-more[open]"))
            expanded.add(el.parentElement.firstElementChild.textContent.trim());
        }
      }
      current = view;
      const { title, tab, data } = view;
      const body = terms
        ? "<dl>" +
          helpTerms(data.terms || page)
            .map(([name, text]) => `<dt>${esc(name)}</dt><dd>${esc(text)}</dd>`)
            .join("") +
          "</dl>"
        : lesson(root, data);
      const html = `<div class="help-topic" aria-live="polite"><h2 id="${titleID}">${esc(title)}</h2>
        ${tab ? `<span>${esc(tab)}</span>` : ""}</div><div class="help-field" role="status" hidden></div>${body}`;
      if (html === previous && !changed) {
        if (activeSetting && !activeSetting.isConnected) field(null);
        return;
      }
      previous = html;
      highlight?.cancel();
      stepsButton.setAttribute("aria-pressed", String(!terms));
      termsButton.setAttribute("aria-pressed", String(terms));
      pane.setAttribute(
        "aria-label",
        terms ? "Key terms" : "Step-by-step instructions",
      );
      pane.innerHTML = html;
      for (const el of pane.querySelectorAll(".help-more"))
        el.open = expanded.has(
          el.parentElement.firstElementChild.textContent.trim(),
        );
      field(activeSetting, false);
      pane.scrollTop = offsets[Number(terms)];
    }

    // Updating the short field explanation leaves the lesson and its links
    // intact while someone moves a slider, types a value or chooses an option.
    function field(target, reveal = true) {
      if (target && !root.contains(target)) target = null;
      activeSetting = target;
      if (!current || terms || container.hidden) return;
      const slot = pane.querySelector(".help-field");
      const tip = target && settingHelp(target);
      slot.hidden = !tip;
      pane.querySelector(".help-active")?.classList.remove("help-active");
      if (!tip) {
        // For controls already explained by a numbered step, point directly
        // to that step instead of repeating the same text in a callout.
        if (!target?.matches("input,select,textarea,summary")) return;
        const link = [...pane.querySelectorAll("[data-locate]")].find(
          (button) => target.closest(button.dataset.locate),
        );
        if (!link) return;
        const item = link.parentElement;
        item.classList.add("help-active");
        if (reveal) {
          const itemTop =
            item.getBoundingClientRect().top - pane.getBoundingClientRect().top;
          if (itemTop < 0 || itemTop + item.offsetHeight > pane.clientHeight)
            pane.scrollTop += itemTop - 14;
        }
        return;
      }
      const html = `<strong>${esc(tip[0])}</strong><p>${esc(tip[1])}</p>`;
      if (slot.innerHTML !== html) slot.innerHTML = html;
      if (reveal) pane.scrollTop = 0;
    }

    function choose(showTerms) {
      if (terms === showTerms) return;
      terms = showTerms;
      draw();
    }
    stepsButton.onclick = () => choose(false);
    termsButton.onclick = () => choose(true);
    pane.onclick = (event) => {
      const button = event.target.closest("[data-locate]");
      const target = button && targetFor(root, button.dataset.locate);
      if (!target) return;
      if (!dock.matches) dismiss();
      target.scrollIntoView({ block: "nearest", inline: "nearest" });
      highlight?.cancel();
      highlight = target.animate(
        { outline: "2px solid #55e2c6", outlineOffset: "-2px" },
        { duration: 2300, easing: "steps(1, start)" },
      );
    };
    container.onkeydown = (event) => {
      if (event.key.startsWith("Arrow")) event.stopPropagation();
    };
    return {
      draw,
      field,
      restoreField: () => field(activeSetting),
      hide: () => highlight?.cancel(),
      explain(target) {
        choose(false);
        field(target);
        pane.focus({ preventScroll: true });
      },
    };
  }

  const pageReader = reader(main, guide, "help-title", () => {
    show(false);
    toggle.focus({ preventScroll: true });
  });

  // Observe only the hosts that a tool replaces. Ignore individual grid cells,
  // SVG points, continuous progress percentages and chart repaints.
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
      "am-detail",
      "audit-table",
    ]) {
      const host = document.getElementById(id);
      if (host) views.observe(host, { childList: true });
    }
    refresh();
  }
  main.addEventListener("change", (event) => {
    if (event.target.closest("#pw-form, #du-form, #proc-form, #pca-form"))
      refresh();
  });
  main.addEventListener("input", (event) => {
    if (event.target.closest("#du-form")) refresh();
  });

  // Match named tabs without copying their state into the study.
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
    if (page === "search") return $("#am-list") ? "Review" : "Auto-match";
    return controls[page] && main.querySelector(controls[page])?.textContent;
  }

  function refresh() {
    if (guide.hidden || !main.firstElementChild) return;
    const title = $("nav button.active").textContent.trim();
    const tab = currentTab();
    let data = guides[page]();
    if (page === "asca" && $(".am-asca")) data = explainScreen(data);
    pageReader.draw({ key: [page, tab, mode].join("/"), title, tab, data });
  }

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
    if (!open) pageReader.hide();
    bindView();
  }

  // A field explanation is available on focus and explicit evidence requests.
  // Never scroll a draft field or capture keystrokes intended for a spreadsheet.
  main.addEventListener("focusin", (event) => {
    if (!event.target.closest(".sheet-scroll")) pageReader.field(event.target);
  });
  main.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-explain]");
    if (!trigger) return;
    if (guide.hidden) show(true);
    pageReader.explain(trigger);
  });
  toggle.addEventListener("click", () => {
    show(guide.hidden, true);
    if (!guide.hidden) pageReader.restoreField();
  });
  dock.addEventListener("change", () => show(dock.matches && dockOpen));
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
    if (
      !dock.matches &&
      !guide.hidden &&
      !panel.contains(event.target) &&
      !event.target.closest("[data-explain]")
    )
      show(false);
  }
  document.addEventListener("pointerdown", dismissDrawer);
  document.addEventListener("focusin", dismissDrawer);
  show(dock.matches && dockOpen);

  // A native dialog makes the page behind it inert. Attach a second reader
  // inside it so links, keyboard controls and scrolling remain usable.
  function watchDialog(root) {
    let box, toggleButton, content, formReader, open, first;
    const observe = new MutationObserver(sync);
    const watch = () =>
      observe.observe(root, {
        childList: true,
        attributes: true,
        attributeFilter: ["open"],
      });
    function currentGuide() {
      const job = root.querySelector(":scope > .job");
      if (job) return jobGuide(job);
      return matchingDialog(root) || importGuide(root) || analysisGuide(root);
    }
    function update(data = currentGuide()) {
      if (!data) return;
      const title =
        data.title ||
        (root.id === "figure-editor"
          ? root.querySelector("#fl-columns")
            ? "Figure board"
            : "Chart style"
          : root.querySelector(":scope > .row h2")?.textContent) ||
        "Step help";
      formReader.draw({
        key: [title, root.querySelector("#kind")?.value].join("/"),
        title,
        data,
      });
    }
    function display(value, data) {
      open = value;
      content.hidden = !open;
      box.classList.toggle("help-open", open);
      toggleButton.setAttribute("aria-expanded", String(open));
      toggleButton.setAttribute(
        "aria-label",
        open ? "Hide step help" : "Show step help",
      );
      toggleButton.innerHTML = open
        ? "Hide" + icon("right", 15)
        : icon("book", 18) + "<span>Help</span>" + icon("left", 14);
      if (open) update(data);
      else formReader.hide();
    }
    function sync() {
      observe.disconnect();
      watch();
      if (!root.open) {
        box?.remove();
        first = box = content = formReader = toggleButton = null;
        return;
      }
      if (first !== root.firstElementChild || !box?.isConnected) {
        first = root.firstElementChild;
        const data = currentGuide();
        if (!data) {
          box = content = formReader = toggleButton = null;
          return;
        }
        const id = root.id + "-help";
        box = document.createElement("div");
        box.className = "dialog-help";
        box.innerHTML = `<button type="button" class="dialog-toggle" aria-controls="${id}"></button>
          <div class="dialog-guide" id="${id}" role="complementary" aria-labelledby="${id}-title">
            <div class="help-heading">
              <button type="button" aria-controls="${id}-reading">Step help</button>
              <button type="button" aria-controls="${id}-reading">Key terms</button>
            </div>
            <div class="help-reading" id="${id}-reading" tabindex="0" role="region"></div>
          </div>`;
        toggleButton = box.firstElementChild;
        content = box.lastElementChild;
        // Mount outside forms so help never submits an edit.
        observe.disconnect();
        root.append(box);
        watch();
        formReader = reader(root, content, id + "-title", () => {
          display(false);
          toggleButton.focus({ preventScroll: true });
        });
        toggleButton.onclick = () => {
          display(!open);
          if (open) formReader.restoreField();
        };
        display(dock.matches && dockOpen, data);
      } else if (open) update();
      for (const id of [
        "design-preview",
        "match-count",
        "err",
        "sp-b",
        "sample-note",
        "am-gnps-source",
        "am-hmdb-source",
      ]) {
        const node = root.querySelector("#" + id);
        if (node) observe.observe(node, { childList: true });
      }
    }
    root.addEventListener("change", (event) => {
      if (open && formReader && !box.contains(event.target)) update();
    });
    root.addEventListener("focusin", (event) => {
      if (formReader && !box.contains(event.target))
        formReader.field(event.target);
    });
    root.addEventListener("input", (event) => {
      if (open && formReader && event.target.closest("#am-config"))
        formReader.field(event.target);
    });
    root.addEventListener("click", (event) => {
      if (!open || !formReader || event.composedPath().includes(box)) return;
      if (!dock.matches) display(false);
      else if (event.target.closest("[data-preset], #am-defaults")) update();
    });
    root.addEventListener("cancel", (event) => {
      if (!open || !formReader || dock.matches) return;
      event.preventDefault();
      display(false);
      toggleButton.focus({ preventScroll: true });
    });
    dock.addEventListener("change", () => {
      if (root.open && formReader) display(dock.matches && dockOpen);
    });
    watch();
  }
  watchDialog($("#modal"));
  watchDialog($("#figure-editor"));
})();
