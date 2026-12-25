"use strict";

// Look up a feature at render time. Persisted fits retain polarity-qualified
// keys so changing a pin never changes the data or requires refitting.
function featureAt(id) {
  const key = mode + "/" + id;
  return p.features[key] || { key, id };
}

// display() resolves a pin, an imported structure, or a visibly provisional
// lead in that order. Keep the original ID where there is no usable name.
function featureLabel(f, limit = 0) {
  if (!f) return "Unassigned";
  const name = display(f);
  const text = name && name !== "Unassigned" ? String(name) : "#" + f.id;
  if (!limit || text.length <= limit) return text;
  // An open stereochemistry or tautomer must stay visible in a short label.
  const open = text.match(/ \((?:isomer|tautomer) not resolved\)$/);
  return open
    ? crop(text.slice(0, open.index), Math.max(2, limit - 4)) + " (?)"
    : crop(text, limit);
}

// Preserve a visible identifier next to the hypothesis when space allows.
// In small labels truncate the molecule first, keeping the complete hover text.
function featureLegend(f, limit = 0) {
  if (!f) return "Unassigned";
  const text = featureLabel(f);
  const id = "#" + f.id;
  if (text === id) return limit ? crop(id, limit) : id;
  const suffix = " · " + id;
  if (limit && limit < suffix.length + 6) return featureLabel(f, limit);
  return (limit ? featureLabel(f, limit - suffix.length) : text) + suffix;
}

// Keep names, assignment provenance and raw IDs in distinct export columns.
function featureAssignment(f) {
  const name = featureLabel(f);
  return { feature_name: name, ...featureProvenance(f, name) };
}

// Some tables already carry a name or an imported annotation.
function featureProvenance(f, name = featureLabel(f)) {
  const pin = f?.reference;
  return {
    pin_method: pin ? pin.method || "manual" : "",
    pin_source: pin ? pin.source || "ChEBI" : "",
    pin_accession: pin?.id ?? "",
    pin_score: pin?.score ?? "",
    pin_score_type:
      pin?.score == null
        ? ""
        : pin.workflow === "odds"
          ? "confidence %"
          : "points / 100",
    preview_score:
      !pin && f?.matchPreview?.name && name === "? " + f.matchPreview.name
        ? (f.matchPreview.score ?? "")
        : "",
  };
}

// Chemical abbreviations can be much wider than a mixed-case name of the
// same length. Measure only the handful of labels actually drawn on a plot.
let featureMetrics;
function fitFeatureText(f, chars, size, available, withId = false) {
  featureMetrics ??= document.createElement("canvas").getContext("2d");
  if (featureMetrics)
    featureMetrics.font = `${size}px Inter, "Segoe UI", Arial, sans-serif`;
  const getText = withId ? featureLegend : featureLabel;
  let text, width;
  do {
    text = getText(f, chars--);
    width = Math.ceil(
      Math.max(
        text.length * size * 0.6,
        featureMetrics?.measureText(text).width || 0,
      ),
    );
  } while (width > available && chars > 0);
  return { text, width };
}

// Name up to five leading features without moving any data points.
// Try both sides of each anchor and skip labels that would clip or collide.
// Every point still carries the full name and ID in its tooltip and CSV.
function featureCallouts(points, left, top, right, bottom, reserved = []) {
  if (!points.length) return "";
  const leaders = points.sort((a, b) => b.priority - a.priority).slice(0, 20);
  const occupied = [
    ...reserved,
    ...leaders.map(({ x, y }) => [x - 6, y - 6, x + 6, y + 6]),
  ];
  const marks = [];
  for (const { f, x, y } of leaders) {
    const fit = fitFeatureText(f, 19, 11, Math.max(right - x, x - left) - 26);
    const text = fit.text,
      width = 14 + fit.width;
    for (const dy of [-20, 20, -44, 44]) {
      const axis = y + dy;
      if (axis < top + 11 || axis > bottom - 11) continue;
      const start = [x + 12, x - width - 12].find(
        (a) =>
          a >= left &&
          a + width <= right &&
          occupied.every(
            ([l, t, r, b]) =>
              a > r + 3 || a + width + 3 < l || axis + 13 < t || axis - 13 > b,
          ),
      );
      if (start == null) continue;
      occupied.push([start, axis - 10, start + width, axis + 10]);
      marks.push(
        `<g data-pin-label="${esc(f.key)}" pointer-events="none">` +
          line(x, y, start > x ? start : start + width, axis, muted) +
          `<rect x="${start}" y="${axis - 10}" width="${width}" height="20" rx="4" fill="#16293a" stroke="${grid}"/>` +
          label(start + width / 2, axis + 4, text, "middle", ink, 11) +
          "</g>",
      );
      break;
    }
    if (marks.length === 5) break;
  }
  return marks.join("");
}
