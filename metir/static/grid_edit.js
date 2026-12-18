"use strict";
// A selection lives only in the current sorted, filtered view. Translate to
// immutable acquisition keys at commit time, never to array positions on disk.
const gridEdit = (() => {
  const suggested = {
    sample_type: ["Sample", "Plasma", "QC", "Blank", "Exclude"],
    sex: ["Female", "Male", "F", "M"],
    group: ["Control", "Treatment", "Vehicle"],
    diet: ["Control", "Enriched", "Standard", "High fat"],
    treatment: ["Control", "Vehicle", "Treated"],
    phase: ["Baseline", "Exposure", "Withdrawal", "Recovery"],
    batch: ["A", "B", "C"],
    dilution: ["pur", "1/3", "1/6"],
    dilution_factor: ["1", "0.3333333333333333", "0.16666666666666666"],
    replicate: ["1", "2", "3"],
  };
  const presets = {
    "Plasma study": [
      "rat_id",
      "sex",
      "group",
      "phase",
      "score_test",
      "score_rechute",
    ],
    "Diet comparison": ["rat_id", "sex", "diet", "batch"],
    "Treatment series": ["rat_id", "treatment", "phase", "batch"],
  };
  let origin, end;
  const blocked = ["sample_group", "sample_id", "injection_order"];
  const values = (field) =>
    [
      ...new Set([
        ...sampleRows()
          .map((r) => r[field])
          .filter(Boolean),
        ...(Object.hasOwn(suggested, field.toLowerCase())
          ? suggested[field.toLowerCase()]
          : []),
      ]),
    ].slice(0, 100);
  function reset() {
    origin = end = null;
    const container = $("#grid-options");
    if (!container) return;
    container.innerHTML = sheetData()
      .columns.map((field, i) =>
        blocked.includes(field)
          ? ""
          : `<datalist id="grid-values-${i}">${values(field)
              .map((v) => `<option value="${esc(v)}"></option>`)
              .join("")}</datalist>`,
      )
      .join("");
    $("#sheet-hint").textContent =
      "Shift + click a range · Ctrl+C / V · Ctrl+D fills down";
  }
  function attrs(field, i) {
    return field === "sample_group"
      ? "readonly"
      : blocked.includes(field)
        ? ""
        : `list="grid-values-${i}"`;
  }
  function bounds() {
    if (!origin) return null;
    return [
      Math.min(origin[0], end[0]),
      Math.min(origin[1], end[1]),
      Math.max(origin[0], end[0]),
      Math.max(origin[1], end[1]),
    ];
  }
  function select(r, c, extend = false) {
    if (!gridInput(r, c)) return;
    if (!extend || !origin) origin = [r, c];
    end = [r, c];
    const [top, left, bottom, right] = bounds();
    for (const input of $$(".range-cell")) input.classList.remove("range-cell");
    if (top !== bottom || left !== right) {
      for (const input of $$(".sheet-scroll input")) {
        const { r, c } = input.dataset;
        if (+r >= top && +r <= bottom && +c >= left && +c <= right)
          input.classList.add("range-cell");
      }
      $("#sheet-hint").textContent =
        `${bottom - top + 1} rows × ${right - left + 1} columns · Ctrl+C to copy · Ctrl+D to fill`;
    } else
      $("#sheet-hint").textContent =
        sheetState.visible[r] + " · " + sheetData().columns[c];
    // Offer short, explicit pick lists even when a native datalist filters
    // out other choices because the current value is already filled in.
    const field = sheetData().columns[left];
    if (left === right && !blocked.includes(field)) {
      const choices = values(field);
      if (!choices.length) return;
      $("#sheet-hint").innerHTML =
        `<span>${esc(field)} · ${bottom - top + 1} row${bottom === top ? "" : "s"}</span><select id="grid-pick" aria-label="Apply a value to the selected rows"><option value="">Choose value…</option>${options(choices)}</select>`;
      $("#grid-pick").onchange = (e) => {
        if (!e.target.value) return;
        const edits = sheetState.visible
          .slice(top, bottom + 1)
          .map((key) => [key, field, e.target.value]);
        commit(edits, "Applied " + field);
      };
    }
  }
  function commit(edits, action) {
    const changed = edits.filter(
      ([key, field, value]) => p.samples[mode][key][field] !== value,
    );
    if (!changed.length) return notify("These cells already match.");
    rememberSheet();
    for (const [key, field, value] of changed)
      p.samples[mode][key][field] = value;
    afterEdit(action + " · " + changed.length + " cells");
    notify(
      changed.length + " cells updated. Undo restores the previous values.",
    );
  }
  function duplicate(right = false) {
    if (!origin)
      return notify("Select a cell or Shift + click to select a range first.");
    const [a, b, z, w] = bounds(),
      edits = [];
    const fields = sheetData().columns;
    const start = right ? (b === w ? b : b + 1) : a === z ? a : a + 1;
    const source = start - 1;
    if (source < 0)
      return notify("Select a range or choose a cell with a previous value.");
    for (let i = right ? a : start; i <= z; i++)
      for (let j = right ? start : b; j <= w; j++) {
        const src = fields[right ? source : j],
          key = sheetState.visible[right ? i : source];
        if (blocked.includes(fields[j]) || blocked.includes(src))
          return notify(
            "IDs, order and calculated groups cannot be duplicated.",
          );
        edits.push([
          sheetState.visible[i],
          fields[j],
          p.samples[mode][key][src],
        ]);
      }
    commit(edits, right ? "Filled right" : "Filled down");
  }
  function bind(scroll) {
    scroll.onmousedown = (e) => {
      const cell = e.target.closest("input[data-r]");
      if (!cell) return;
      const r = +cell.dataset.r,
        c = +cell.dataset.c;
      if (e.shiftKey && origin) {
        e.preventDefault();
        select(r, c, true);
      } else select(r, c);
    };
    scroll.oncopy = (e) => {
      if (!origin) return;
      const [a, b, z, w] = bounds();
      if (
        a === z &&
        b === w &&
        e.target.selectionStart !== e.target.selectionEnd
      )
        return;
      const data = [];
      for (let i = a; i <= z; i++) {
        const row = [];
        for (let j = b; j <= w; j++) {
          const value = gridInput(i, j).value;
          // Neutralize spreadsheet formulas even when copying imported labels.
          row.push(
            /^\s*[=+@-]/.test(value) && !Number.isFinite(Number(value))
              ? "'" + value
              : value,
          );
        }
        data.push(row.join("\t"));
      }
      e.clipboardData.setData("text/plain", data.join("\n"));
      e.preventDefault();
      notify("Copied " + data.length + " rows.");
    };
  }
  function key(e) {
    if ((e.ctrlKey || e.metaKey) && ["d", "r"].includes(e.key.toLowerCase())) {
      e.preventDefault();
      e.target.blur();
      duplicate(e.key.toLowerCase() === "r");
      return true;
    }
    if (origin && e.shiftKey && e.key.startsWith("Arrow")) {
      e.preventDefault();
      const dy = +(e.key === "ArrowDown") - +(e.key === "ArrowUp");
      const dx = +(e.key === "ArrowRight") - +(e.key === "ArrowLeft");
      select(end[0] + dy, end[1] + dx, true);
      gridInput(...end).scrollIntoView({ block: "nearest", inline: "nearest" });
      return true;
    }
    return false;
  }
  function singlePaste(e, text) {
    if (!origin || /[\t\n]/.test(text)) return false;
    const [a, b, z, w] = bounds();
    if (a === z && b === w) return false;
    e.preventDefault();
    const edits = [];
    for (let i = a; i <= z; i++)
      for (let j = b; j <= w; j++) {
        const field = sheetData().columns[j];
        if (blocked.includes(field)) {
          notify("Choose editable metadata fields only.");
          return true;
        }
        edits.push([sheetState.visible[i], field, text.trim()]);
      }
    commit(edits, "Pasted a value across a range");
    return true;
  }
  function template() {
    overlay(
      "Choose metadata columns",
      `<p>Add common fields, then pick values from the cell menus or type your own. No animal assignments are inferred.</p>
    <div class="row wrap">${Object.keys(presets)
      .map((n) => `<button data-preset="${n}">${n}</button>`)
      .join("")}</div>
    <div id="grid-template" class="field-checks"></div><button class="accent" id="grid-add">Add checked fields</button>`,
    );
    const used = sheetData().columns.map((s) => s.toLowerCase());
    const show = (name) => {
      for (const button of $$("[data-preset]"))
        button.classList.toggle("soft", button.dataset.preset === name);
      $("#grid-template").innerHTML = presets[name]
        .map(
          (k) =>
            `<label><input type="checkbox" value="${k}" ${used.includes(k) ? "disabled" : "checked"}>${k}${used.includes(k) ? " · exists" : ""}</label>`,
        )
        .join("");
    };
    show(Object.keys(presets)[0]);
    for (const b of $$("[data-preset]"))
      b.onclick = () => show(b.dataset.preset);
    $("#grid-add").onclick = () => {
      const keys = $$("#grid-template input:checked").map((i) => i.value);
      if (!keys.length) return fail(Error("Select a new field first."));
      rememberSheet();
      sheetData().columns.splice(3, 0, ...keys);
      for (const row of sampleRows()) for (const k of keys) row[k] = "";
      close();
      afterEdit("Added " + keys.join(", "));
      $(".sheet-scroll").scrollLeft = 0;
    };
  }
  function pattern() {
    const fields = sheetData().columns.filter((f) => !blocked.includes(f));
    const visible = sheetState.visible.slice();
    if (!visible.length) return notify("Clear the filter to see samples.");
    overlay(
      "Fill a repeating pattern",
      `<p>Fills the current ${visible.length} visible rows in their displayed order. Check the preview against your experimental design.</p>
      <label>Field${sel("series-field", fields, sheetState.cell?.[1] || sheetData().factors[0])}</label>
      <label>Values in order, separated by commas<input id="series-values"></label>
      <label>Rows per value<input id="series-length" type="number" value="1" min="1"></label>
      <label class="inline"><input type="checkbox" checked id="series-blanks">Only fill empty cells</label>
      <div id="series-preview" class="scroll compact"></div><button class="accent" id="series-apply">Apply pattern</button>`,
    );
    let edits;
    function preview() {
      const field = $("#series-field").value,
        seq = $("#series-values")
          .value.split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        n = +$("#series-length").value;
      edits =
        seq.length && Number.isSafeInteger(n) && n > 0
          ? visible
              .map((key, i) => [
                key,
                field,
                seq[Math.floor(i / n) % seq.length],
              ])
              .filter(
                ([k]) =>
                  !$("#series-blanks").checked || !p.samples[mode][k][field],
              )
          : [];
      $("#series-preview").innerHTML = rtable(
        ["Sample", "Existing", "New"],
        edits
          .map(([k, f, v]) =>
            rrow([
              esc(p.samples[mode][k].sample_id),
              esc(p.samples[mode][k][f]),
              esc(v),
            ]),
          )
          .join(""),
      );
      $("#series-apply").textContent = "Apply to " + edits.length + " rows";
      $("#series-apply").disabled = !edits.length;
    }
    $("#series-field").onchange = () => {
      $("#series-values").value = values($("#series-field").value)
        .slice(0, 2)
        .join(", ");
      preview();
    };
    $("#series-field").onchange();
    for (const el of $$("#modal input")) el.oninput = preview;
    $("#series-apply").onclick = () => {
      close();
      commit(edits, "Applied a repeating pattern");
    };
  }
  function pasteTable() {
    overlay(
      "Paste metadata by ID",
      `<p>Paste a table including headers from Excel or a CSV. Include an ID or filename column. The next step previews matches even if rows are out of order.</p>
      <label>Table<textarea id="grid-text" rows="8" placeholder="sample_id,sex,group&#10;S01,Female,Control"></textarea></label>
      <button id="grid-join" class="accent">Preview matches</button>`,
    );
    $("#grid-join").onclick = () =>
      importMetadata(
        new File([$("#grid-text").value], "Pasted table.tsv"),
        "samples",
      ).catch(fail);
    $("#grid-text").focus();
  }
  return {
    attrs,
    reset,
    select,
    duplicate,
    key,
    bind,
    singlePaste,
    template,
    pattern,
    pasteTable,
    values,
  };
})();
