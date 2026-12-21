"""Feature-wise partial F screening for a selected ASCA+ effect.

The multivariate test belongs to a whole profile. It must never be copied
to every member of that profile or interpreted as a feature discovery.
"""

import math

import numpy as np

from . import design, io, stats


def _feature_tests(y, model, section, requested, seed, available, progress):
    """Apply the same Freedman-Lane shuffle to all response columns per draw.

    Move rows of the small projection basis instead of materializing a
    permutations x samples x features tensor. Use relative tolerances for
    numerical ties in the cross-multiplied partial F statistics.
    """
    n, width = y.shape
    term = np.linalg.qr(model.inverse[section].T)[0]
    basis = np.column_stack((term, model.basis))
    d = term.shape[1]
    residual = y - model.basis @ (model.basis.T @ y)
    signal = term.T @ y
    reduced = residual + term @ signal
    error = np.einsum("ij,ij->j", residual, residual)
    partial = np.einsum("ij,ij->j", signal, signal)
    energy = np.einsum("ij,ij->j", reduced, reduced)
    valid = error > 1e-14 * np.einsum("ij,ij->j", y, y)
    fraction = np.divide(partial, partial + error, out=np.zeros(width), where=valid)
    tolerance = 64 * np.finfo(float).eps * n * energy
    count, exact = design.draw_count(available, requested)
    if count * n * width * basis.shape[1] > stats.MAX_PERMUTATION_WORK:
        raise ValueError(
            "This feature test is too large. Fit with fewer permutations or fewer features."
        )
    batch = max(1, min(64, 1_000_000 // (basis.shape[1] * max(n, width))))
    extreme = np.zeros(width, dtype=np.int64)
    completed = 0
    for indices in design.permutation_batches(
        n, model.groups, available, requested, np.random.default_rng(seed), batch
    ):
        if progress:
            progress(
                4 + 30 * completed / count,
                f"Feature tests · {completed + 1:,} of {count:,} permutations",
            )
        inverse = np.empty_like(indices)
        inverse[np.arange(len(indices))[:, None], indices] = np.arange(n)
        weights = basis[inverse].transpose(0, 2, 1).reshape(-1, n)
        coeff = (weights @ reduced).reshape(len(indices), -1, width)
        np.square(coeff, out=coeff)
        extra = coeff[:, :d].sum(axis=1)
        err = np.maximum(0, energy - coeff[:, d:].sum(axis=1))
        extreme += ((1 - fraction) * extra >= fraction * err - tolerance).sum(axis=0)
        completed += len(indices)
    ps = extreme / count if exact else (extreme + 1) / (count + 1)
    # Include constant or perfect fits as p=1 for multiplicity, never as hits.
    ps[~valid] = 1.0
    return ps, stats._bh(ps), valid, count, exact


def screen(project, mode, term, alpha, progress=None):
    """Recover a local fitted term, or explicit feature-level q values from import."""
    if not term or type(alpha) not in (int, float) or not 0 < alpha <= 1:
        raise ValueError("Choose an ASCA+ effect and a feature q threshold in (0, 1].")
    fitted = next(
        (m for m in project.get("models", {}).get(mode, []) if m["term"] == term), None
    )
    tests = {}
    if not fitted:
        for key, feature in project["features"].items():
            if feature["mode"] != mode:
                continue
            effect = feature.get("effects", {}).get(term, {})
            q = effect.get("q")
            if (
                effect.get("source") != "fit"
                and type(q) in (float, int)
                and 0 <= q <= 1
            ):
                tests[key] = dict(p=None, q=q)
        if not tests:
            raise ValueError(
                "No feature q values for this effect. Fit ASCA+ to the area matrix first."
            )
        info = dict(method="Imported feature q", permutations=0)
    else:
        if not fitted.get("testable", True) or fitted.get("q") is None:
            raise ValueError(
                "This effect is descriptive only under the fitted restrictions."
            )
        settings = fitted.get("design")
        if not settings:
            raise ValueError(
                "Refit ASCA+ to save the model design before testing individual features."
            )
        features, samples = io.analysis_inputs(project, mode)
        if (
            list(samples) != fitted["ids"]
            or not features
            or any(f.get("areas", {}).keys() != samples.keys() for f in features)
        ):
            raise ValueError("The study has changed. Refit ASCA+ before matching.")
        # Rebuild the exact response of the fit, including its missing area
        # policy. Legacy fits stored no policy and contained no missing areas.
        policy = fitted.get("missing")
        try:
            y, kept, filled = stats.response(features, list(samples), policy)
        except ValueError as exc:
            raise ValueError(f"{exc} Refit ASCA+ before matching.") from None
        chosen = set(kept.tolist())
        if (filled or {}).get("kept", len(kept)) != len(kept) or any(
            (f.get("effects", {}).get(term, {}).get("source") == "fit")
            != (i in chosen)
            for i, f in enumerate(features)
        ):
            raise ValueError("The study has changed. Refit ASCA+ before matching.")
        features = [features[i] for i in kept]
        report, model = design._prepare(
            samples,
            settings["factors"],
            depth=settings["depth"],
            covariates=settings["covariates"],
            blocks=settings["blocks"],
        )
        # A local fit may have been renamed to avoid an imported label collision.
        original = fitted.get("designTerm", term)
        if not report["ok"] or not any(
            t["term"] == original and t["testable"] for t in report["terms"]
        ):
            raise ValueError(
                "This design no longer supports the selected test. Refit ASCA+."
            )
        requested = int(fitted.get("requestedPermutations", fitted["permutations"]))
        if (
            not 19 <= requested <= 4999
            or len(features) * len(samples) > stats.MAX_RESPONSE_CELLS
        ):
            raise ValueError("Unsupported ASCA+ fit size. Refit this design.")
        y = y - y.mean(axis=0)
        y[:, y.std(axis=0, ddof=1) <= 1e-12] = 0
        # F ratios are invariant to the optional feature-wise unit scaling.
        ps, qs, valid, count, exact = _feature_tests(
            y,
            model,
            model.slices[original],
            requested,
            fitted["seed"],
            report["permutationsAvailable"],
            progress,
        )
        tests = {
            f["key"]: dict(
                p=float(ps[i]) if valid[i] else None, q=qs[i] if valid[i] else None
            )
            for i, f in enumerate(features)
        }
        info = dict(
            method="Partial F · Freedman-Lane · BH within effect",
            permutations=count,
            exact=exact,
            seed=fitted["seed"],
            blocks=report["blocks"],
            profileQ=fitted["q"],
            missing=filled,
        )
    keys = [
        k
        for k, t in tests.items()
        if t["q"] is not None and math.isfinite(t["q"]) and t["q"] <= alpha
    ]
    return dict(term=term, alpha=alpha, tests=tests, keys=keys, **info)
