"use strict";

// Spectral tools share the same study, scan selection and Auto-match policy.
// Selecting an acquisition never starts a download or a vendor service.
const spectralStudio = (() => {
  const num = (n) => Number(n || 0).toLocaleString("en-US");
  const methods = {
    formula: "Formulas only",
    structure: "CSI:FingerID · structures",
    class: "CANOPUS · classes",
    full: "Structures + classes",
  };
  const modelNames = { ms2query: "MS2Query", mist: "MIST" };
  const enabled = () => localLibrary && !hosted;
  const control = (id, text, cls = "", disabled = false) =>
    `<button type="button" class="${cls}" id="sp-${id}" ${disabled ? "disabled" : ""}>${text}</button>`;
  const field = (id, title, value, min, max, step = "any") =>
    `<label>${title}<input type="number" step="${step}" required id="sp-${id}" min="${min}" max="${max}" value="${esc(value)}"></label>`;
  const read = (id) => {
    const el = $("#sp-" + id);
    if (!el.checkValidity()) {
      el.reportValidity();
      throw Error("Check " + el.parentElement.textContent.trim() + ".");
    }
    return el.valueAsNumber;
  };
  const last = () => p.siriusRuns?.[mode];
  const screen = () => p.matching?.[mode]?.screen;
  const mgf = () => p.matchFiles?.[mode]?.mgf;
  const on = (id, fn) => {
    const el = $("#sp-" + id);
    if (el) el.onclick = () => Promise.resolve().then(fn).catch(fail);
  };
  // Only measured rows in the selected polarity may enter an external engine.
  function selection(scope = $("#sp-scope").value) {
    const current = screen();
    const effect = scope === "ASCA+ significant" ? current?.term : "";
    const project = matching.payload(effect, scope);
    if (effect) project.targets = [...current.keys];
    const keys = project.targets;
    if (!keys.length)
      throw Error(
        "No measured features in this scope. Change the scope or select features in Explore.",
      );
    const features = {};
    for (const f of Object.values(project.features)) {
      if (!(f.mz > 0)) continue;
      const { id, key, mode, mz, rt, fragment } = f;
      features[key] = { id, key, mode, mz, rt, fragment };
    }
    const before = p,
      pol = mode;
    const valid = () =>
      p === before &&
      pol === mode &&
      keys.every(
        (k) =>
          p.features[k]?.mz === features[k]?.mz &&
          p.features[k]?.rt === features[k]?.rt,
      );
    return {
      project: { features, targets: keys },
      keys,
      effect,
      scope,
      valid,
      alpha: current?.alpha,
    };
  }

  function layout() {
    const items = all().filter((f) => f.mz > 0),
      selected = all().filter((f) => f.target),
      n = items.length;
    const scans = new Set(mgf()?.keys || []);
    const linked = items.filter(
      (f) => f.fragment?.peaks?.length || scans.has(f.key),
    ).length;
    const raw = p.ms2Link?.[mode]?.stats,
      previous = last(),
      o = previous?.options || {};
    const scopes = [
      "All measured ions",
      ...(activeData() ? ["Retained"] : []),
      "Selected for MS²",
      "Current ion",
      ...(screen()?.keys?.length ? ["ASCA+ significant"] : []),
    ];
    const summary = `<div class="metrics large sp-stats">${metric("Measured ions", num(n))}${metric("Linked MS²", num(linked))}${metric("SIRIUS formulas", num(items.filter((f) => f.siriusFormula).length))}${metric("Structure lists", num(items.filter((f) => f.candidates?.length).length))}</div>`;
    const input = card(
      "1 · Measured spectra",
      `<div class="pad">
      <div class="sp-meter"><i style="width:${n ? (100 * linked) / n : 0}%"></i></div>
      <p class="small" id="sp-coverage">${n ? `${num(linked)} of ${num(n)} ions have attached fragments.` : "Import an aligned feature table or process injections first."} ${mgf() ? esc(mgf().name) + " · Check coverage to validate the MGF." : "An area CSV alone has no fragment intensities."}</p>
      <div class="row wrap">${control("raw", "Link RAW or mzML", "soft", !enabled() || !aligned().length)}${control("mgf", "Attach MGF", "", !enabled() || !n)}${control("check", "Check coverage", "ghost", !enabled() || !n)}</div>
      <input hidden type="file" id="sp-file" accept=".mgf">
      ${raw ? `<p class="small">Last batch · ${num(raw.files)} ${raw.files === 1 ? "run" : "runs"}, ${num(raw.scans)} ${raw.scans === 1 ? "scan" : "scans"}, ${num(raw.ambiguous)} ambiguous scans excluded.</p>` : ""}
      <p class="small">${enabled() ? "Local only · Linking preserves the alignment, intensities and original feature IDs." : "Open the desktop app on this computer to link acquisitions and use local tools."}</p></div>`,
    );
    const local = card(
      "2 · Local matching",
      `<div class="pad">
      <div class="row wrap"><label class="space">Analysis scope${sel("sp-scope", scopes, screen()?.keys?.length ? "ASCA+ significant" : scopes[0])}</label>${btn("match-settings", "settings", "Settings")}</div>
      <p class="small">Compare measured fragments with GNPS and attached references. Include installed models in the same ranking.</p>
      ${control("match", "Match MS² locally", "accent", !n || !enabled())}
      ${Object.entries(modelNames)
        .map(([id, name]) => {
          const s = p.matching?.[mode]?.models?.[id]?.stats;
          const label =
            id === "mist"
              ? `<strong>MIST · ${mode === "POS" ? "Automatic" : "Positive ions only"}</strong>`
              : `<label class="sp-check"><input id="sp-use-${id}" type="checkbox" disabled>${name}</label>`;
          return `<div class="sp-model" id="sp-box-${id}"><div class="row wrap">${label}<b class="space"></b><span id="sp-install-${id}"></span></div>
        <div class="small">${id === "mist" ? "Checks fingerprint similarity and separation from isomers" : "Library neighbors · Analogs are shown separately"}${s ? " · Last search " + num(s.matched) + " / " + num(s.requested) : ""}</div><div class="small" id="sp-state-${id}">${enabled() ? "Checking installation…" : "Desktop only"}</div></div>`;
        })
        .join("")}
      </div>`,
    );
    const sirius = card(
      "3 · SIRIUS analysis",
      `<div class="pad">
      <div class="row wrap"><strong id="sp-state-sirius" class="mint">${enabled() ? "Checking SIRIUS…" : "Desktop only"}</strong><b class="space"></b><span id="sp-install-sirius"></span>
      ${control("account", "SIRIUS account", "", true)}${control("login", "Check login", "ghost", true)}</div>
      <p class="small" id="sp-account-state">Use the official SIRIUS window to sign in and review your subscription. METIR never asks for a password.</p>
      <div class="sp-fields"><label>Analysis<select id="sp-method">${Object.entries(
        methods,
      )
        .map(([k, v]) => `<option value="${k}">${v}</option>`)
        .join("")}</select></label>
      <label>Instrument${sel("sp-profile", ["orbitrap", "qtof", "fticr", "default"], o.profile || "orbitrap")}</label>
      <label id="sp-db-field" hidden>Structure database${sel("sp-db", ["BIO", "HMDB", "KEGG", "PUBCHEM"], o.database || "BIO")}</label></div>
      <details class="sp-details"><summary>Instrument tolerances and output</summary><div class="sp-fields">
      ${field("ppm", "Precursor ± ppm", o.ppm ?? 5, 0.1, 100)}${field("ms2ppm", "Fragment ± ppm", o.ms2ppm ?? 15, 0.1, 100)}
      ${field("top", "Top results", o.top ?? 5, 1, 50, 1)}${field("cores", "CPU workers", o.cores ?? Math.min(8, navigator.hardwareConcurrency || 4), 1, 64, 1)}</div></details>
      <div id="sp-web" hidden><label class="sp-check"><input id="sp-spectral" type="checkbox">Include SIRIUS spectral library search</label>
      <label class="sp-check"><input type="checkbox" id="sp-consent">I authorize SIRIUS web services to process the selected spectra for this run.</label></div>
      <p class="small" id="sp-privacy">The formula workflow requires a SIRIUS account. It uses no CSI:FingerID or CANOPUS steps. For an offline analysis choose local matching.</p>
      ${control("run", "Run SIRIUS + match", "accent", true)}</div>`,
    );
    const results = card(
      "Review & export",
      `<div class="pad"><p>${esc(siriusCoverage())}</p>
      ${previous ? `<p class="small">Last SIRIUS run · ${esc(previous.version)} · ${num(previous.stats.matched)} with results from ${num(previous.stats.requested)} submitted. ${num(previous.stats.missingMS2)} without compatible MS². ${esc(previous.warnings.join(" "))}</p>` : ""}
      <p class="small">Select features in Explore to export just those IDs or spectra. You can also import existing SIRIUS summary tables.</p>
      <pre id="sp-ids">${esc(selected.map((f) => f.id).join(", ") || "No IDs selected")}</pre>
      <div class="row wrap">${btn("idcsv", "download", "ID list")}${rawInfo() || selected.some((f) => f.fragment) ? btn("raw-subset", "download", "Selected MS²") : btn("subset", "files", "Subset MGF")}${btn("go-search", "right", "Review matches")}</div>
      <p class="small" id="mgfresult"></p></div>`,
    );
    return (
      pageTop("SIRIUS & MS²", btn("import", "plus", "Import results")) +
      wrap(
        `<div class="sp-studio">${summary}<div class="sp-grid"><div>${input}${local}</div><div>${sirius}${results}</div></div></div>`,
      )
    );
  }

  // Download only explicit, pinned tool releases. No project accompanies setup.
  async function setup(id, info) {
    const name = modelNames[id] || "SIRIUS";
    const source =
      id === "sirius"
        ? "GitHub"
        : id === "mist"
          ? "GitHub, PyTorch, PyPI and Zenodo"
          : "PyPI and Zenodo";
    if (
      !window.confirm(
        `Install ${name} ${info.version} from ${source} in your local METIR tools folder? About ${num(info.downloadMB)} MB plus any required dependencies. No study data is sent.`,
      )
    )
      return;
    await background(
      id + "-install",
      {
        mode,
        project: {},
        settings: { version: info.version, confirm: info.version },
      },
      "Installing " + name,
    );
    await render(true);
    notify(name + " installed.");
  }
  async function toolsStatus() {
    if (!enabled()) return;
    const root = $(".sp-studio");
    const install = (id, info) => {
      if (!info.downloadMB) return;
      $("#sp-install-" + id).innerHTML = control(
        "get-" + id,
        "Install · " + num(info.downloadMB) + " MB",
      );
      on("get-" + id, () => setup(id, info));
    };
    api("sirius-status")
      .then((info) => {
        if (!root.isConnected) return;
        $("#sp-state-sirius").textContent =
          "SIRIUS " +
          info.version +
          (info.available ? " · ready" : " · not installed");
        $("#sp-run").disabled = !info.available || !all().some((f) => f.mz > 0);
        $("#sp-login").disabled = !info.available;
        $("#sp-account").disabled = !info.gui;
        if (!info.available) install("sirius", info);
      })
      .catch((e) => {
        if (root.isConnected) $("#sp-state-sirius").textContent = e.message;
      });
    try {
      const data = await api("spectrum-models", { mode });
      if (!root.isConnected) return;
      for (const id of Object.keys(modelNames)) {
        const info = data[id],
          check = $("#sp-use-" + id);
        const ready = info.installed && info.available;
        $("#sp-state-" + id).textContent = !ready
          ? info.reason ||
            (id === "mist" && matching.options().autoDownload && !p.demo
              ? "First compatible search installs the model locally · about 480 MB."
              : "Install to use in this polarity.")
          : "Installed · " + info.version;
        if (
          !info.installed &&
          (id === "mist" ? info.available : info.supported)
        )
          install(id, info);
        if (id === "mist") continue;
        check.disabled = !ready;
        check.checked = ready && matching.options()[id];
        check.onchange = () => {
          (p.matchSettings ??= {})[mode] = {
            ...matching.options(),
            [id]: check.checked,
          };
          journal(
            (check.checked ? "Enabled " : "Disabled ") +
              modelNames[id] +
              " · " +
              mode,
          );
        };
      }
    } catch (e) {
      if (root.isConnected)
        for (const id of Object.keys(modelNames))
          $("#sp-state-" + id).textContent = e.message;
    }
  }

  // Read a desktop File directly into the local parser in bounded parallelism.
  // Never publish partial data or attach scans to a study edited mid-run.
  function rawDialog() {
    if (!enabled()) throw Error("Link injections in the local desktop app.");
    overlay(
      "Link MS² to existing rows",
      `<p>Choose the original injections for this alignment. METIR checks precursor, retention time and polarity and rejects ambiguous assignments.</p>
      <label>Thermo RAW or mzML<input type="file" id="sp-injections" multiple accept=".raw,.mzml,.mzml.gz,.gz"></label>
      <div id="raw-parser" class="small"></div>
      <div class="sp-fields">${field("link-ppm", "Precursor ± ppm", 10, 0.1, 50)}${field("window", "RT ± minutes", 0.1, 0.001, 2)}</div>
      <label class="sp-check"><input id="sp-area" type="checkbox" checked>Require positive area in the matching injection when area columns exist</label>
      <progress id="raw-progress" hidden max="100"></progress><p id="raw-status" role="status"></p>
      ${control("link", "Link scans locally", "accent")}${control("stop", "Cancel", "ghost", true)}`,
    );
    const chooser = $("#sp-injections");
    chooser.onchange = () => showRawParser(chooser).catch(fail);
    on("link", () => link(Array.from(chooser.files)));
  }

  async function link(files) {
    if (rawBusy || !enabled() || !files.length)
      throw Error("Select the original local injections first.");
    const ppm = read("link-ppm"),
      rtWindow = read("window"),
      requireArea = $("#sp-area").checked;
    const before = p,
      pol = mode,
      features = aligned().map(({ key, mz, rt, areas }) => ({
        key,
        mz,
        rt,
        areas: requireArea ? areas : undefined,
      }));
    const cancel = new AbortController(),
      dialog = $("#modal"),
      bar = $("#raw-progress"),
      status = $("#raw-status");
    const controls = $$("#modal button:enabled,#modal input:enabled");
    controls.forEach((el) => (el.disabled = true));
    let token,
      index = 0,
      done = 0,
      accepted = 0;
    rawBusy = true;
    bar.hidden = false;
    bar.value = 0;
    $("#err").textContent = "";
    status.textContent = "Validating aligned rows…";
    dialog.oncancel = (e) => e.preventDefault();
    $("#sp-stop").disabled = false;
    $("#sp-stop").onclick = () => {
      cancel.abort();
      status.textContent = "Cancelling…";
    };
    async function worker() {
      while (index < files.length && !cancel.signal.aborted) {
        const i = index++;
        const response = await fetch("/api/fragment-file", {
          method: "POST",
          headers: {
            "X-Metir": "studio",
            "X-Job": token,
            "X-Injection": String(i),
            "Content-Type": "application/octet-stream",
          },
          body: files[i],
          signal: cancel.signal,
        });
        const r = await response.json();
        if (!response.ok) throw Error(r.error);
        accepted += r.linked;
        bar.value = (100 * ++done) / files.length;
        status.textContent = `${done} / ${files.length} files · ${num(accepted)} scans linked · ${r.name}`;
      }
    }
    try {
      ({ token } = await api("fragment-start", {
        names: files.map((f) => f.name),
        mode,
        features,
        ppm,
        rtWindow,
      }));
      status.textContent = `Reading ${files.length} local injections…`;
      await Promise.all(
        Array.from({ length: Math.min(4, files.length) }, worker),
      );
      cancel.signal.throwIfAborted();
      const { fragments, runs, stats } = await api("fragment-finish", {
        token,
      });
      token = null;
      cancel.signal.throwIfAborted();
      if (
        before !== p ||
        mode !== pol ||
        features.some(
          (f) =>
            p.features[f.key]?.mz !== f.mz || p.features[f.key]?.rt !== f.rt,
        )
      )
        throw Error("The alignment changed. Please link again.");
      if (!stats.matched)
        throw Error(
          "No unambiguous MS² spectra linked. Check filenames, polarity, RT and area columns.",
        );
      for (const [key, scan] of Object.entries(fragments)) {
        const f = p.features[key];
        if (
          !f.fragment ||
          (f.fragment.linkPpm != null && scan.tic > f.fragment.tic)
        )
          f.fragment = scan;
      }
      (p.ms2Link ??= {})[mode] = {
        stats,
        runs,
        ppm,
        rtWindow,
        requireArea,
        at: new Date().toISOString(),
      };
      matching.invalidate(p, mode);
      delete p.insights?.[mode];
      journal(
        `Linked MS² · ${mode} · ${stats.matched} features from ${stats.files} runs`,
      );
      close();
      await render(true);
      notify(
        `${num(stats.matched)} features matched. Run local matching to review evidence.`,
      );
    } catch (error) {
      const stopped = cancel.signal.aborted;
      cancel.abort();
      if (token) await api("fragment-stop", { token }).catch(() => {});
      throw stopped ? Error("Cancelled. No scans were changed.") : error;
    } finally {
      rawBusy = false;
      dialog.oncancel = null;
      controls.forEach((el) => (el.disabled = false));
      if ($("#sp-stop")) $("#sp-stop").disabled = true;
      bar.hidden = true;
      status.textContent = "";
    }
  }

  async function check(file) {
    if (!enabled()) throw Error("Open a local study to attach spectra.");
    const s = selection("All measured ions");
    if (file && (!file.size || file.size > 16 * 1024 ** 2))
      throw Error("Choose a nonempty MGF up to 16 MiB.");
    const text = file ? await file.text() : mgf()?.text;
    if (!s.valid()) return;
    if (file)
      for (const f of Object.values(s.project.features)) delete f.fragment;
    const o = matching.options();
    const r = await background(
      "spectra-check",
      {
        mode,
        project: s.project,
        settings: { mgf: text, ppm: o.ppm, adducts: o.adducts },
      },
      "Validating measured MS²",
    );
    if (!s.valid()) return;
    if (file) {
      if (!r.keys.length)
        throw Error(
          "No compatible FEATURE_ID and PEPMASS pairs. Check the original alignment and polarity.",
        );
      (p.matchFiles ??= {})[mode] = {
        ...p.matchFiles?.[mode],
        mgf: { name: file.name, text, keys: r.keys },
      };
      matching.invalidate(p, mode);
      delete p.insights?.[mode];
      journal(
        `Attached ${file.name} · ${mode} · ${r.keys.length} compatible spectra`,
      );
      await render(true);
    }
    $("#sp-coverage").textContent =
      `${num(r.keys.length)} of ${num(r.total)} ions have compatible measured ${file ? "MGF " : ""}spectra at ${o.ppm} ppm.`;
  }

  // Keep imported evidence and manual selections when refreshing generated rows.
  function merge(r) {
    for (const [key, patch] of Object.entries(r.features)) {
      const f = p.features[key];
      if (patch.candidates) {
        const choice = f.choice != null ? f.candidates[f.choice] : null;
        const fresh = patch.candidates.map((c) => ({
          ...c,
          generatedBy: "SIRIUS",
        }));
        const retained = (f.candidates || []).filter(
          (c) => c === choice || c.generatedBy !== "SIRIUS",
        );
        f.candidates = [...fresh, ...retained];
        if (choice) f.choice = f.candidates.indexOf(choice);
        f.ranking = patch.ranking;
      }
      if (patch.spectra)
        f.spectra = [
          ...(f.spectra || []).filter((s) => s.generatedBy !== "SIRIUS"),
          ...patch.spectra.map((s) => ({ ...s, generatedBy: "SIRIUS" })),
        ];
      for (const k of ["siriusFormula", "canopus"])
        if (patch[k]) f[k] = patch[k];
    }
    const { options, stats, warnings, version, sha256, submitted } = r;
    (p.siriusRuns ??= {})[mode] = {
      options,
      stats,
      warnings,
      version,
      sha256,
      submitted,
      at: new Date().toISOString(),
    };
    delete p.insights?.[mode];
  }

  async function run(vendor) {
    if (!enabled()) throw Error("Open the desktop app for measured spectra.");
    const s = selection();
    const options = {
      ms2: true,
      gnps: true,
      ms2query: $("#sp-use-ms2query").checked,
      alpha: s.alpha ?? matching.options().alpha,
    };
    if (vendor) {
      const method = $("#sp-method").value;
      const consent = $("#sp-consent").checked;
      if (method !== "formula" && !consent)
        throw Error(
          "This run requires explicit authorization for SIRIUS web services.",
        );
      $("#sp-consent").checked = false;
      const settings = {
        method,
        webConsent: consent,
        profile: $("#sp-profile").value,
        database: $("#sp-db").value,
        spectral: $("#sp-spectral").checked,
        ppm: read("ppm"),
        ms2ppm: read("ms2ppm"),
        top: read("top"),
        cores: read("cores"),
        mgf: mgf()?.text,
        adducts: matching.options().adducts,
      };
      const r = await background(
        "sirius-run",
        { project: s.project, mode, settings },
        "Running SIRIUS · " + methods[method],
      );
      if (!s.valid()) return;
      merge(r);
      options.sirius = true;
      journal(
        `SIRIUS ${r.version} · ${method} · ${r.stats.matched} of ${r.stats.requested} spectra returned evidence`,
      );
      if (!r.stats.matched) {
        await render(true);
        notify(r.warnings.join(" "));
        return;
      }
    }
    await matching.run(s.effect, false, {
      keys: s.keys,
      scope: s.scope,
      options,
    });
  }

  function bind() {
    toolsStatus().catch(fail);
    on("raw", rawDialog);
    on("mgf", () => $("#sp-file").click());
    $("#sp-file").onchange = (e) => {
      const f = e.target.files[0];
      e.target.value = "";
      if (f) check(f).catch(fail);
    };
    on("check", () => check());
    on("match", () => run(false));
    on("run", () => run(true));
    $("#sp-scope").onchange = () => {
      $("#sp-consent").checked = false;
    };
    on("account", async () => {
      await api("sirius-account", { open: true });
      notify("Sign in through the SIRIUS window, then check login here.");
    });
    on("login", async () => {
      const el = $("#sp-account-state");
      el.textContent = "Checking the SIRIUS account…";
      try {
        const { signedIn } = await api("sirius-account");
        el.textContent =
          signedIn === true
            ? "Signed in. Check license and quota in SIRIUS."
            : signedIn === false
              ? "Signed out. Open SIRIUS account and sign in, then check again."
              : "Status unavailable. Check your account in SIRIUS.";
      } catch (e) {
        el.textContent = e.message;
      }
    });
    $("#sp-method").onchange = (e) => {
      const method = e.target.value,
        web = method !== "formula";
      $("#sp-web").hidden = !web;
      $("#sp-consent").checked = false;
      $("#sp-db-field").hidden = !["structure", "full"].includes(method);
      $("#sp-privacy").textContent = web
        ? "Licensed web analysis · Selected spectra may leave this computer. Sample names, areas and study IDs are omitted."
        : "Requires a SIRIUS account. No CSI:FingerID or CANOPUS steps. For offline analysis use local matching.";
    };
  }
  return { layout, bind };
})();
