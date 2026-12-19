"""Reproducible benchmarks for the embedded LC-MS workflow. Supply optional QC files."""

import argparse
import hashlib
import io
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

from metir.lcms import Parameters, align, assemble, engine, process
from metir.results import ion_links


def measure(label, function, repeats):
    times = []
    for _ in range(repeats + 1):  # warm the JVM and file cache first
        start = perf_counter()
        output = function()
        times.append(perf_counter() - start)
    payload = json.dumps(
        output, sort_keys=True, allow_nan=False, default=lambda x: x.tolist()
    ).encode()
    print(
        label,
        round(median(times[1:]), 4),
        hashlib.sha256(payload).hexdigest()[:16],
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*")
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    q = Parameters()
    Engine = engine()
    rng = np.random.default_rng(42)
    if args.files:
        sources = [(p.name, p.read_bytes()) for p in args.files]

        def batch():
            runs = [process(io.BytesIO(data), name, "POS", q) for name, data in sources]
            for r in runs:
                r["summary"].pop("seconds")
            p = assemble(runs, "POS", q)
            return p["features"], p["ions"]

        measure("QC mzML to study", batch, args.repeats)
    masses = np.linspace(80, 950, 1800)
    centers = rng.uniform(0, 400, len(masses))
    scans = [
        (
            i * 0.01,
            masses + rng.normal(0, 0.0001, len(masses)),
            rng.uniform(1000, 3500, len(masses))
            + 50000 * np.exp(-0.5 * ((i - centers) / 8) ** 2),
        )
        for i in range(400)
    ]

    def detect():
        core = Engine(
            q.noise,
            q.absolute,
            q.ppm,
            q.height,
            q.scans,
            q.width,
            q.ratio,
            q.quantile,
            q.duration,
        )
        for t, x, y in scans:
            core.addScan(t, x, y, False)
        return [np.asarray(row) for row in core.finish()]

    measure("ADAP 720k points", detect, args.repeats)
    runs = [
        {
            "summary": {"name": str(i)},
            "peaks": [
                {"mz": float(m), "rt": float(t)}
                for m, t in zip(
                    np.arange(3000) * 0.1 + 100 + rng.normal(0, 0.0003, 3000),
                    np.arange(3000) * 0.01 + rng.normal(0, 0.02, 3000),
                )
            ],
        }
        for i in range(40)
    ]
    measure("Join 120k peaks", lambda: align(runs, q), args.repeats)
    features = {
        str(i): {
            "id": str(i),
            "mode": "POS",
            "mz": 100 + i // 2 * 2 + i % 2 * 1.003354835,
            "rt": i // 2 * 0.02,
            "areas": dict(enumerate(rng.random(120).tolist())),
        }
        for i in range(4000)
    }

    def links():
        p = {"features": features}
        ion_links(p, "POS")
        return p["ions"]

    measure("Ion links 4k x 120", links, args.repeats)


if __name__ == "__main__":
    main()
