"use strict";
// Plain-language help for processing parameters.
//
// tipButton(key) renders a small "?" button. Clicking it opens a bubble that
// says what the parameter is, what happens when it is raised or lowered, and
// how to choose a starting value. lcmsGuide() renders the side panel that
// explains the whole LC-MS processing in steps. Nothing here changes a
// setting: the help is read-only, apart from the explicit reset button.
//
// The bubble is appended inside the open <dialog>, because a modal dialog sits
// in the browser's top layer and would cover anything placed in <body>.

// Icon for the "Reset to defaults" button.
Object.assign(sym, { undo: "M4 9h11a5 5 0 0 1 0 10H8 M8 5 4 9l4 4" });

// ----------------------------------------------------------------------
// Parameter explanations. Semantics follow metir/lcms.py, metir/mzmine/
// Engine.java and Detectors.java (the adapted mzmine 4.11.15 methods).
//   what   one or two sentences: what the parameter is
//   up     effect of a higher value       down  effect of a lower value
//   opts   for menus: [option, effect] pairs instead of up/down
//   start  how to choose a value
//   steps  numbers of the guide steps that use it (for highlighting)
// ----------------------------------------------------------------------
const paramHelp = {
  noise: {
    title: "MS¹ noise floor",
    what: "In every MS¹ spectrum, signals weaker than this intensity are discarded before anything else happens. It removes electronic and chemical background.",
    up: "Fewer weak ions, a cleaner table and faster processing. Real low-abundance metabolites can disappear.",
    down: "More low-intensity ions are kept, but also more noise features and longer runs.",
    start: "Open a blank: set it just above the usual background intensity. It cannot exceed the minimum apex height.",
    steps: [2],
  },
  height: {
    title: "Minimum apex height",
    what: "The smallest peak you want to keep. An ion trace only starts from a point at least this intense, and a peak must reach this height at its top.",
    up: "Only strong peaks survive: fewer features and fewer gaps, but low-abundance metabolites are lost.",
    down: "More small peaks are found, including noise and peaks that are missing in many injections.",
    start: "Must be at least the noise floor. The defaults use five times the noise floor.",
    steps: [3, 4],
  },
  scans: {
    title: "Consecutive scans",
    what: "A trace must contain at least this many MS¹ scans in a row with signal. A real chromatographic peak covers several scans, a spike only one or two.",
    up: "Removes spikes and very narrow signals. Too high, and real narrow peaks are rejected.",
    down: "Keeps narrower peaks, but also more noise spikes. The minimum allowed is 3.",
    start: "Count the MS¹ scans across a typical narrow peak in your data and use a value well below that.",
    steps: [3],
  },
  ppm: {
    title: "Mass tolerance (ppm)",
    what: "How close two m/z values must be to count as the same ion, both when following an ion from scan to scan and when matching peaks between injections. ppm scales with mass: 5 ppm is 0.0025 Da at m/z 500.",
    up: "Ions with close masses are merged into one trace or row, mixing their signals.",
    down: "One ion can split into several traces or rows because its measured mass jitters. This gives duplicates and extra missing values.",
    start: "Use the mass accuracy of your instrument, typically a few ppm on an Orbitrap.",
    steps: [3, 5],
  },
  absolute: {
    title: "Mass floor (Da)",
    what: "A minimum mass window in daltons. The larger of this window and the ppm window is used. It matters for small ions, where a ppm window becomes tiny (5 ppm at m/z 100 is only 0.0005 Da).",
    up: "Wider window for small ions: neighbouring low-mass ions merge more easily.",
    down: "Small ions rely on the ppm window alone and may split into several rows.",
    start: "Keep the default unless low-mass ions appear duplicated or merged.",
    steps: [3, 5],
  },
  rt: {
    title: "Alignment RT window (min)",
    what: "The largest retention time difference allowed when matching the same ion across injections.",
    up: "Tolerates more retention drift, but two compounds of the same mass that elute close together (isomers) can merge into one row.",
    down: "Stricter matching: if retention shifts, the same compound can end up in two rows, each with many missing values.",
    start: "Measure the RT shift of a known standard across the pooled QCs and use slightly more than that.",
    steps: [5],
  },
  width: {
    title: "Minimum search window (min)",
    what: "When a trace has several bumps, a dip splits it into two peaks only if it is the lowest point within plus or minus this time. It sets how eagerly overlapping peaks are separated.",
    up: "Fewer splits: shoulders and close isomers stay in one feature with a combined area.",
    down: "More splits: a noisy single peak can be cut into several features.",
    start: "Keep it clearly shorter than a typical peak. It cannot exceed the maximum peak duration.",
    steps: [4],
  },
  ratio: {
    title: "Apex / edge ratio",
    what: "The top of a peak must be at least this many times higher than its edges. It separates real peak shapes from flat humps and slopes.",
    up: "Only sharp, well-defined peaks are kept, and shallow dips no longer split peaks. Some broad or noisy real peaks are lost.",
    down: "Flat or rising baselines can be reported as peaks, and shallow dips split peaks more easily.",
    start: "The minimum is 1. Raise it if the table contains many flat, baseline-like features.",
    steps: [4],
  },
  duration: {
    title: "Maximum peak duration (min)",
    what: "Peaks longer than this are discarded. Very long signals are usually background or column bleed rather than compounds.",
    up: "Keeps broad and tailing peaks, but also more baseline humps.",
    down: "Removes broad background, but real wide peaks (late eluting or tailing) can disappear.",
    start: "A little longer than your widest real peak.",
    steps: [4],
  },
  quantile: {
    title: "Intensity quantile",
    what: "Before a trace is cut into peaks, its lowest intensities are set to zero. 0 keeps everything, 0.5 removes the lower half of the points of each trace.",
    up: "Cleaner baseline and fewer tiny peaks, but peak tails are trimmed, so areas shrink and weak peaks can break up.",
    down: "Less baseline removal. At 0 (off), areas include the full tails and any baseline under the peak.",
    start: "Leave at 0 unless traces sit on a high, noisy baseline. Allowed range: 0 to just below 1.",
    steps: [4],
  },
  ms2ppm: {
    title: "DDA match (ppm)",
    what: "To attach a fragmentation (MS²) spectrum to a feature, the precursor m/z must be within this tolerance and the scan must fall inside the peak. It only affects spectra, never areas.",
    up: "More features receive an MS² spectrum, but some may belong to a neighbouring ion.",
    down: "Fewer, safer spectrum assignments.",
    start: "Not used with MS¹ areas only. The spectra feed SIRIUS identification later.",
    steps: [7],
  },
  prevalence: {
    title: "Presence (%)",
    what: "After alignment, a row is kept only if a peak was found in at least this percentage of the injections. Areas of kept rows do not change.",
    up: "Fewer rows with fewer missing values, but ions present in only one group, such as a treatment-specific metabolite, can be removed.",
    down: "Keeps rare and group-specific ions, with more empty cells. 0 keeps every row.",
    start: "Think of your design: if one group is 25% of the injections, a threshold above 25% can remove ions unique to that group.",
    steps: [6],
  },
  scansMode: {
    title: "Scans",
    what: "Which scan types are read. Areas always come from MS¹ scans.",
    opts: [
      [
        "MS¹ + DDA MS²",
        "Areas plus one representative fragmentation spectrum per row, needed for identification in SIRIUS.",
      ],
      [
        "MS¹ areas only",
        "Faster and lighter, without spectra. Use it when you only need the area table or the data are not narrow-window DDA.",
      ],
    ],
    steps: [1, 7],
  },
  correction: {
    title: "RT alignment",
    what: "Whether retention times are corrected before injections are matched. Correction estimates one constant time shift per injection from at least eight unambiguous mass landmarks, and applies it only if every check passes.",
    opts: [
      [
        "Measured times",
        "Peaks are matched on the times as recorded. The safe default when the chromatography is stable.",
      ],
      [
        "Correct stable drift",
        "Each injection is shifted by its median offset when the whole run moved by a constant amount, so fewer compounds split into two rows. Nonlinear drift is not corrected.",
      ],
    ],
    start:
      "Check the applied shift, landmark count and fallback status in the Injection QC CSV. Original scan times and spectra are unchanged.",
    steps: [5],
  },
  workers: {
    title: "Processing",
    what: "How many injections are processed at the same time.",
    opts: [
      ["Two at a time", "Faster on computers with enough memory."],
      [
        "One at a time",
        "Roughly halves peak memory use. Use it for large files or if the app runs out of memory.",
      ],
    ],
    start:
      "Results are identical either way: alignment does not depend on which file finishes first.",
    steps: [1],
  },
  profile: {
    title: "Thermo peak picking",
    what: "How Thermo RAW spectra are converted. It has no effect on open formats such as mzML.",
    opts: [
      [
        "Vendor centroids",
        "Thermo's own algorithm turns each profile spectrum into a list of peaks. Fast and standard.",
      ],
      [
        "As recorded",
        "Keeps spectra as acquired. Profile spectra are then centroided by the embedded exact-mass detector.",
      ],
    ],
    start:
      "This choice changes areas, peak counts and row IDs. Keep it the same for analyses you want to compare.",
    steps: [1],
  },
};

// Sample metadata link dialog (sheet.js). Explanations only, no up/down.
Object.assign(paramHelp, {
  joinTab: {
    title: "Worksheet",
    what: "The sheet of the workbook that has one row per sample. Other sheets, such as counts, exclusions or a field guide, are not used.",
    start:
      "Pick the sheet whose first row holds column names such as Sample_ID, Group or Sex.",
  },
  joinKey: {
    title: "Sample ID or filename",
    what: "The column whose values name the injections of this study, as listed above. A value matches when it equals the injection name, its file name, or the file name without extension and polarity label (F01_RPPOS.mzML matches F01).",
    start:
      "Each option shows how many injections that column names. Choose the column with the most matches. Zero means none of its values appear in this study.",
  },
  joinOrder: {
    title: "Injection order",
    what: "Optional. A column with the position of each injection in the acquisition sequence (1, 2, 3…). Drift correction and order diagnostics need it.",
    start:
      "Leave it empty when the order is in a separate sequence file, and link that file later with Injection order on the Metadata page.",
  },
});

// The whole LC-MS processing in seven plain steps, with the settings each uses.
const lcmsSteps = [
  [
    "Read the injections",
    "Thermo RAW files are converted locally to mzML. Open formats (mzML, mzXML, mzData, NetCDF, MS¹ tables) are read directly, scan by scan.",
    ["profile", "scansMode", "workers"],
  ],
  [
    "Find the masses",
    "In every MS¹ spectrum, keep the m/z peaks above the noise floor.",
    ["noise"],
  ],
  [
    "Follow each ion in time",
    "Link the same m/z through consecutive scans into an ion trace (a chromatogram), starting from the strongest signals.",
    ["height", "scans", "ppm", "absolute"],
  ],
  [
    "Cut traces into peaks",
    "Split each trace at its valleys, check the peak shape and measure the area under each peak.",
    ["width", "ratio", "duration", "quantile"],
  ],
  [
    "Line up the injections",
    "Match peaks with the same m/z and retention time across files. Each match becomes one row with a new ID.",
    ["rt", "correction", "ppm", "absolute"],
  ],
  [
    "Keep consistent rows",
    "Drop rows found in too few injections.",
    ["prevalence"],
  ],
  [
    "Attach MS² spectra",
    "Give each row one representative fragmentation spectrum, used later for identification.",
    ["ms2ppm"],
  ],
];

// "?" button placed next to a parameter label.
const tipButton = (key) =>
  `<button type="button" class="tip" data-tip="${key}" aria-expanded="false" aria-label="Explain ${esc(paramHelp[key].title)}" title="What is this?">?</button>`;

// Right-hand panel: the steps, the output and practical tuning advice.
function lcmsGuide() {
  const steps = lcmsSteps
    .map(
      ([name, text, keys], i) =>
        `<li data-step="${i + 1}"><b>${i + 1}</b><div><strong>${esc(name)}</strong><p>${esc(text)}</p><span class="guide-params">${keys
          .map(
            (k) =>
              `<button type="button" data-tip="${k}" title="Explain this setting">${esc(rawFields.find((f) => f[0] === k)?.[1] || paramHelp[k].title)}</button>`,
          )
          .join("")}</span></div></li>`,
    )
    .join("");
  // A div, not <aside>: the app styles every <aside> as the explorer panel.
  return `<div class="raw-guide" role="complementary" aria-label="How LC-MS processing works">
    <h3>How LC-MS processing works</h3>
    <p class="small">METIR turns each injection into a list of peaks, then lines the injections up into one table. Select a setting to see what it changes.</p>
    <ol class="guide-steps">${steps}</ol>
    <div class="guide-out"><strong>Result</strong><p>One row per ion with its m/z, retention time and one peak area per injection, plus MS² spectra when available. Next step: Metadata.</p></div>
    <div class="guide-tune"><strong>Tuning in practice</strong><p>First process two or three files: a blank, a pooled QC and a sample. Check that a known standard gives exactly one row with a sensible area and few peaks appear in the blank. Then run the full series with the same settings.</p></div>
  </div>`;
}

// ----------------------------------------------------------------------
// Bubble behaviour.
// ----------------------------------------------------------------------
const paramTip = (() => {
  let owner = null; // the "?" or chip button whose bubble is open

  function close() {
    document.querySelector(".tip-pop")?.remove();
    owner?.setAttribute("aria-expanded", "false");
    owner = null;
    highlight(null);
  }

  // Light up the guide steps that use this parameter.
  function highlight(key) {
    const steps = key ? paramHelp[key]?.steps || [] : [];
    for (const li of document.querySelectorAll(".guide-steps li"))
      li.classList.toggle("on", steps.includes(+li.dataset.step));
    // Bring the first lit step into view inside the guide, without scrolling
    // the dialog itself (that would detach the open bubble from its button).
    const lit = document.querySelector(".guide-steps li.on");
    const guide = lit?.closest(".raw-guide");
    if (guide && !guide.contains(owner)) {
      const top = lit.offsetTop,
        bottom = top + lit.offsetHeight;
      if (top < guide.scrollTop || bottom > guide.scrollTop + guide.clientHeight)
        guide.scrollTop = Math.max(0, top - 48);
    }
  }

  function open(button) {
    const key = button.dataset.tip,
      h = paramHelp[key];
    if (!h) return;
    close();
    owner = button;
    button.setAttribute("aria-expanded", "true");
    const effects = h.opts
      ? h.opts
          .map(([o, t]) => `<div><b>${esc(o)}</b><span>${esc(t)}</span></div>`)
          .join("")
      : h.up
        ? `<div><b class="up">↑ Higher</b><span>${esc(h.up)}</span></div><div><b class="down">↓ Lower</b><span>${esc(h.down)}</span></div>`
        : "";
    const pop = document.createElement("div");
    pop.className = "tip-pop";
    pop.setAttribute("role", "note");
    pop.innerHTML = `<div class="row"><strong>${esc(h.title)}</strong><b class="space"></b><button type="button" class="ghost tip-close" aria-label="Close">${icon("close", 14)}</button></div>
      <p>${esc(h.what)}</p>${effects ? `<div class="tip-effects">${effects}</div>` : ""}${h.start ? `<p class="tip-start">${esc(h.start)}</p>` : ""}`;
    (button.closest("dialog") || document.body).append(pop);
    place(pop, button);
    highlight(key);
  }

  // Below the button if it fits, otherwise above; always inside the window.
  function place(pop, button) {
    const r = button.getBoundingClientRect(),
      m = 10;
    const w = pop.offsetWidth,
      h = pop.offsetHeight;
    const left = Math.min(Math.max(m, r.left - 14), innerWidth - w - m);
    const below = r.bottom + 8;
    const top =
      below + h <= innerHeight - m ? below : Math.max(m, r.top - 8 - h);
    pop.style.left = left + "px";
    pop.style.top = top + "px";
  }

  document.addEventListener("click", (e) => {
    const button = e.target.closest("[data-tip]");
    if (button) {
      e.preventDefault();
      return owner === button ? close() : open(button);
    }
    if (e.target.closest(".tip-close") || !e.target.closest(".tip-pop"))
      close();
  });
  // Esc closes the bubble first, leaving the dialog open.
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.key === "Escape" && owner) {
        e.preventDefault();
        e.stopPropagation();
        const back = owner;
        close();
        back.focus();
      }
    },
    true,
  );
  // A scrolled dialog or resized window would detach the bubble from its button.
  addEventListener("resize", close);
  document.addEventListener(
    "scroll",
    (e) => {
      if (!owner || e.target.closest?.(".tip-pop")) return;
      // Scrolling the guide only moves the bubble's button if it sits there.
      const guide = e.target.closest?.(".raw-guide");
      if (guide && !guide.contains(owner)) return;
      close();
    },
    true,
  );
  // Focusing a field lights up the guide steps that use it.
  document.addEventListener("focusin", (e) => {
    const key = e.target.closest?.("[data-param]")?.dataset.param;
    if (key && !owner) highlight(key);
  });

  return { close };
})();
