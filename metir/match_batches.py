"""Bound working memory and saved review size without screening out competitors."""

# Model inputs have their own per-process limits. Release each model batch
# after ranking it and keep a small, auditable set of alternatives per feature.
MODEL_PAIRS = 50_000
REVIEW_TARGET = 24_000
MAX_REVIEW_PER_ION = 2_000


def _batches(features, records, models):
    """Keep ion families together so competitors enter one fingerprint comparison."""
    from . import mist_tool

    limit = min(MODEL_PAIRS, mist_tool.MAX_CANDIDATES)
    prepared = {}
    start = count = peaks = 0
    for i, feature in enumerate(features):
        key = feature["key"]
        if key not in models.scans:
            continue
        candidates = list(records(feature))
        size = len(models.scans[key]["peaks"])
        if prepared and (
            count + len(candidates) > limit
            or peaks + size > mist_tool.MAX_PEAKS
            or len(prepared) >= mist_tool.MAX_SCANS
        ):
            yield start, i, prepared
            start, count, peaks, prepared = i, 0, 0, {}
        prepared[key] = candidates
        count += len(candidates)
        peaks += size
    yield start, len(features), prepared


def candidates(features, records, models, progress):
    """Stream all features in study order with monotone, cancellable progress."""
    if not features:
        return
    batches = (
        _batches(features, records, models)
        if models.prepare_mist
        else [(0, len(features), {})]
    )
    done = 0
    for start, stop, prepared in batches:
        # Reserve the first part of each interval for local model inference.
        end = start + (stop - start) * 0.72 if prepared else start

        def model_progress(percent, message):
            progress((100 * start + percent * (end - start)) / len(features), message)

        if prepared:
            models.fingerprints(prepared, model_progress)
        for i in range(start, stop):
            feature = features[i]
            if i % max(1, len(features) // 200) == 0:
                position = end + (stop - end) * (i - start) / (stop - start)
                progress(
                    100 * position / len(features),
                    f"Matching {i + 1:,} of {len(features):,} ions · {done:,} candidates",
                )
            family = prepared.pop(feature["key"], None)
            if family is None:
                family = list(records(feature))
            done += len(family)
            yield feature, family
        # The retained rows have independent copies of their evidence.
        models.mist_checks.clear()


def review_depth(count):
    """Preserve at least the two strongest candidates for every matched ion."""
    return max(2, min(MAX_REVIEW_PER_ION, REVIEW_TARGET // max(1, count)))


def shortlist(ranked, depth, feature):
    """Trim only after grading every candidate, keeping real ranks and pin history.

    Keep the leading ranks plus the best witness for each review filter, any
    unresolved stereochemistry of the leader, and a previously pinned row.
    """
    if len(ranked) <= depth:
        return ranked
    pin = feature.get("reference") or {}
    lead = ranked[0]["ref"]
    saved, seen = [], set()
    for row in ranked:
        ev = row["evidence"]
        flags = {name for name in ("ms2", "ms2query", "mist") if ev[name]["points"] > 0}
        flags.update({"HMDB", "METLIN", "LIPID MAPS"}.intersection(row["sources"]))
        if row["ref"] != lead and row["ref"][:14] == lead[:14]:
            flags.add("stereo")
        if row["ref"] == pin.get("inchikey") and row["adduct"] == pin.get("adduct"):
            flags.add("pin")
        if row["rank"] <= depth or flags - seen or row.get("spectralRivalOfLeader"):
            saved.append(row)
        seen.update(flags)
    return saved
