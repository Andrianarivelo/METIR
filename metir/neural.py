"""Small reproducible NumPy networks for exploratory metabolomics.

The encoder answers which samples have similar profiles. It never uses group
labels. The separate group classifier never sees held-out areas during fitting.
No weights, identifiers or measurements leave the running application.
"""

import numpy as np
from scipy.special import expit
from scipy.stats import rankdata

SEED = 173
PERMUTATIONS = 39


def _fit(weights, gradients, steps):
    """Adam updates with a fixed budget. These defaults are not tuned on test folds."""
    m = [np.zeros_like(w) for w in weights]
    v = [np.zeros_like(w) for w in weights]
    for epoch in range(1, steps + 1):
        for j, g in enumerate(gradients(*weights)):
            m[j] = 0.9 * m[j] + 0.1 * g
            v[j] = 0.999 * v[j] + 0.001 * g * g
            weights[j] -= (
                0.016
                * (m[j] / (1 - 0.9**epoch))
                / (np.sqrt(v[j] / (1 - 0.999**epoch)) + 1e-8)
            )


def encode(y, keys):
    """Fit a denoising tanh bottleneck, reconstruct clean standardized log areas."""
    rng = np.random.default_rng(SEED)
    n = len(y)
    cols = np.argsort(-y.std(axis=0), kind="stable")[:128]
    x = y[:, cols]
    x = (x - x.mean(axis=0)) / x.std(axis=0)
    width = x.shape[1]
    weights = [
        rng.normal(size=(width, 2)) / np.sqrt(width),
        np.zeros(2),
        rng.normal(size=(2, width)) * 0.1,
        np.zeros(width),
    ]

    def gradient(w, b, d, c):
        noisy = x + rng.normal(0, 0.12, x.shape)
        hidden = np.tanh(noisy @ w + b)
        diff = (hidden @ d + c - x) / n
        back = (diff @ d.T) * (1 - hidden**2)
        return (
            noisy.T @ back + 0.002 * w,
            back.sum(axis=0),
            hidden.T @ diff + 0.002 * d,
            diff.sum(axis=0),
        )

    _fit(weights, gradient, 180)
    w, b, d, c = weights
    latent = np.tanh(x @ w + b)
    square = (latent @ d + c - x) ** 2
    return dict(
        width=width,
        xy=latent.tolist(),
        errors=square.mean(axis=1).tolist(),
        drivers=[[str(keys[cols[j]]) for j in np.argsort(-row)[:3]] for row in square],
    )


def _predict(train, target, test, seed):
    """Select up to 24 features inside this fold, then fit a six-unit MLP."""
    sd = train.std(axis=0)
    safe = np.where(sd > 1e-10, sd, 1)
    a, b = train[target == 0], train[target == 1]
    score = np.abs(b.mean(axis=0) - a.mean(axis=0)) / safe
    score[sd <= 1e-10] = -1
    cols = np.argsort(-score, kind="stable")[:24]
    mean = train.mean(axis=0)[cols]
    x = (train[:, cols] - mean) / safe[cols]
    z = (test[:, cols] - mean) / safe[cols]
    z[:, sd[cols] <= 1e-10] = 0
    rng = np.random.default_rng(seed)
    weights = [
        rng.normal(size=(len(cols), 6)) / np.sqrt(len(cols)),
        np.zeros(6),
        rng.normal(size=6) * 0.2,
        np.zeros(1),
    ]
    # Equal weight for each group, even in an unbalanced study.
    weight = 0.5 / np.bincount(target)[target]

    def gradient(w, b, d, c):
        h = np.tanh(x @ w + b)
        diff = (expit(h @ d + c) - target) * weight
        back = diff[:, None] * d * (1 - h**2)
        return (
            x.T @ back + 0.025 * w,
            back.sum(axis=0),
            h.T @ diff + 0.025 * d,
            diff.sum(keepdims=True),
        )

    _fit(weights, gradient, 55)
    w, b, d, c = weights
    return expit(np.tanh(z @ w + b) @ d + c)


def cross_validate(y, target):
    """One reproducible set of four stratified folds per labeling."""
    rng = np.random.default_rng(SEED)
    folds = np.zeros(len(y), dtype=int)
    for k in (0, 1):
        subset = np.flatnonzero(target == k)
        folds[rng.permutation(subset)] = np.arange(len(subset)) % 4
    prob = np.empty(len(y))
    for k in range(4):
        test = folds == k
        prob[test] = _predict(y[~test], target[~test], y[test], SEED + k)
    predicted = (prob >= 0.5).astype(int)
    matrix = np.bincount(target * 2 + predicted, minlength=4).reshape(2, 2)
    acc = (matrix.diagonal() / matrix.sum(axis=1)).mean()
    pos = int(target.sum())
    auc = (rankdata(prob)[target == 1].sum() - pos * (pos + 1) / 2) / (
        pos * (len(y) - pos)
    )
    return dict(
        balanced=float(acc),
        auc=float(auc),
        matrix=matrix.tolist(),
        scores=prob.tolist(),
        folds=(folds + 1).tolist(),
    )


def analyze(y, keys, target, progress):
    """Conservative size gates for demonstration. No inference on individual animals."""
    result = dict(seed=SEED)
    if len(y) > 500 or y.size > 1_000_000:
        return dict(
            reason="For neural views, use at most 500 samples and one million complete cells."
        )
    if len(y) < 12 or y.shape[1] < 4:
        return dict(
            reason="Neural views need 12 samples and 4 varying, complete features."
        )
    progress(47, "Training the two-coordinate denoising encoder")
    result["encoder"] = encode(y, keys)
    if min(np.bincount(target)) < 8:
        result["reason"] = (
            "The classifier needs at least 8 independent samples per group."
        )
        return result
    cv = cross_validate(y, target)
    rng = np.random.default_rng(SEED)
    null = []
    for i in range(PERMUTATIONS):
        progress(
            50 + 48 * i / PERMUTATIONS,
            f"Repeating four-fold training · shuffle {i + 1}/{PERMUTATIONS}",
        )
        null.append(cross_validate(y, rng.permutation(target))["balanced"])
    cv.update(
        null=null, p=(1 + sum(v >= cv["balanced"] for v in null)) / (1 + len(null))
    )
    result["classifier"] = cv
    return result
