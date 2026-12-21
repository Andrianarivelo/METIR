"""Exercise local linking, the SIRIUS consent boundary and optional model runs.

Launch from the repo with python tools/check_sirius.py. --models requires
both local installations. No external analysis or installation is invoked.
"""

import argparse
from pathlib import Path
from unittest.mock import patch

from check_pipeline import studio
from metir import io, sirius_tool, sirius

MGF = """BEGIN IONS
FEATURE_ID=74
PEPMASS=195.087652
ION=[M+H]+
CHARGE=1+
58.028741 20
69.044725 30
112.050539 50
138.066189 100
END IONS
"""


def check(page, models=False, shots=None):
    """Use a throwaway library. Request only loopback URLs from the page."""
    errors, requests = [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("request", lambda req: requests.append(req.url))
    page.wait_for_selector("#pipeline-title")
    study = io.project("Synthetic spectral analysis")
    study["matchSettings"] = {
        "POS": dict(autoDownload=False, ms2query=models, mist=models, autoPin=False)
    }
    io.feature(study, "POS", "74").update(mz=195.087652, rt=2.15, aligned=True)
    io.feature(study, "POS", "20").update(
        mz=237.172,
        rt=78.12 / 60,
        aligned=True,
        target=True,
        areas={"synthetic-1.raw": 42},
    )
    page.evaluate("project => resetStudy(project,null,'transfer')", study)
    page.wait_for_function(
        "() => !$('#sp-state-ms2query').textContent.includes('Checking')"
    )
    assert "MS2Query" in page.inner_text("#help-reading")
    assert not page.locator("#sp-consent").is_visible()
    if models:
        assert page.locator("#sp-use-mist").count() == 0
        assert "Automatic" in page.inner_text("#sp-box-mist")
        assert page.is_checked("#sp-use-ms2query")
    page.click("#sp-raw")
    page.set_input_files(
        "#sp-injections",
        Path(__file__).resolve().parents[1] / "metir/static/synthetic-1.mzML",
    )
    page.click("#sp-link")
    page.wait_for_function("() => !rawBusy && !!p.features['POS/20'].fragment")
    assert page.evaluate("p.features['POS/20'].areas['synthetic-1.raw']===42")
    with page.expect_download() as downloaded:
        page.locator('[data-act="raw-subset"]').first.click()
    assert "FEATURE_ID=20" in downloaded.value.path().read_text()
    page.set_input_files(
        "#sp-file",
        dict(name="measured.mgf", mimeType="text/plain", buffer=MGF.encode()),
    )
    page.wait_for_function("() => !pendingJob && p.matchFiles?.POS.mgf.keys.length===1")
    page.click("#sp-check")
    page.wait_for_function(
        "() => !pendingJob && $('#sp-coverage').textContent.includes('2 of 2')"
    )
    page.select_option("#sp-method", "full")
    assert not page.is_checked("#sp-consent")
    page.click("#sp-run")
    page.wait_for_function("() => $('.toast').textContent.includes('authorization')")
    page.check("#sp-consent")
    page.select_option("#sp-method", "formula")
    assert not page.is_checked("#sp-consent")
    for width in (1140, 1580):
        page.set_viewport_size(dict(width=width, height=1000))
        assert page.evaluate(
            "$('.sp-studio').scrollWidth <= $('.sp-studio').clientWidth+1"
        )
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=shots / f"spectra-{width}.png")
    page.click("#sp-run")
    page.wait_for_function(
        "() => !pendingJob && page==='search' && p.matching?.POS", timeout=180000
    )
    assert page.evaluate("p.features['POS/74'].siriusFormula.formula==='C8H10N4O2'")
    assert page.evaluate("p.siriusRuns.POS.stats.matched===1")
    assert not page.evaluate("p.features['POS/74'].reference")
    if models:
        assert page.evaluate("p.matching.POS.models.mist.stats.matched>0")
        assert page.evaluate("p.matching.POS.models.ms2query.stats.matched>0")
        assert page.evaluate("p.matching.POS.rows.some(r=>r.evidence?.mist?.points>0)")
        assert page.locator(".am-neighbors").count()
        page.click(".am-neighbors summary")
        if shots:
            page.screenshot(path=shots / "model-neighbors.png")
    page.evaluate("finishWrites()")
    assert not page.evaluate("activeBook.error")
    assert not errors, errors
    assert all(
        url.startswith(("http://127.0.0.1:", "blob:", "data:")) for url in requests
    )
    print(
        "Local mzML and MGF linking, selected export, SIRIUS controls, formula reimport, matching and autosave passed. Local models:",
        models,
    )


def synthetic_summary(args, folder, count, progress):
    """Intercept the CLI in this browser regression so tests never call a vendor."""
    assert "fingerprints" not in args and count == 2
    assert "synthetic-1" not in (folder / "spectra.mgf").read_text()
    (folder / "summaries").mkdir()
    (folder / "summaries/formula_identifications.tsv").write_text(
        "formulaRank\tmolecularFormula\tadduct\tmappingFeatureId\n1\tC8H10N4O2\t[M+H]+\t1\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", action="store_true")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with (
        patch.object(sirius_tool, "executable", return_value=Path("test-sirius")),
        patch.object(sirius, "_execute", synthetic_summary),
        studio() as browser,
    ):
        check(browser, args.models, args.shots)
