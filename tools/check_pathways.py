"""Verify the comparison workflow and capture the field guide on synthetic data."""

import argparse
import csv
import io
from pathlib import Path

from check_figures import inspect_figure
from check_pipeline import studio


def check(page, shots=None):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(14500)
    page.set_viewport_size({"width": 1380, "height": 920})
    page.wait_for_selector("#pipeline-title")

    def capture(text):
        if not shots:
            return
        dest = shots / "pathways"
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / f"{len(list(dest.glob('*.png'))):02}.png"
        page.mouse.move(2, 2)
        page.wait_for_timeout(360)
        page.screenshot(path=path)
        path.with_suffix(".txt").write_text(text, encoding="utf-8")

    def download(q):
        with page.expect_download() as downloaded:
            page.locator(q).first.click()
        return downloaded.value.path().read_bytes()

    def table(q):
        return list(csv.DictReader(io.StringIO(download(q).decode())))

    def run(kind="panels", method="Welch"):
        page.select_option("#pw-kind", kind)
        page.select_option("#pw-method", method)
        page.click("#pw-run")
        page.wait_for_function(
            "([kind,method])=>!pendingJob && p.pathways?.POS?.kind===kind && p.pathways.POS.method===method",
            arg=[kind, method],
        )
        assert not page.inner_text("#pw-error")
        assert not errors, errors

    page.click('nav [data-act="go-pathways"]')
    capture(
        "Select Pathway panels, the Diet factor and a reference group. Choose Compare sets."
    )
    run()
    page.wait_for_selector("#pw-strip svg")
    assert page.evaluate("p.pathways.POS.eligible===5")
    assert page.evaluate("p.pathways.POS.members.length===11")
    assert "Omission range" in page.inner_text(".pw-reading")
    capture(
        "Compare effect sizes and confidence intervals. The right panel shows individual samples."
    )
    assert len(table("#pw-audit")) == 158
    assert len(table("#pw-results")) == 24
    assert len(table("#pw-scores")) == 160
    assert len(table("#pw-members")) == 3
    page.click("#pw-main .plot-tools button:last-child")
    (panel,) = inspect_figure(download("#fl-ZIP"))
    assert len(panel) == 12 and panel[0]["matched"] == "3"
    page.click("#fl-close")
    page.select_option("#pw-tab", "Group means")
    assert len(table('#pw-main button:text-is("CSV")')) == 24
    page.locator("#pw-main [data-pick='1']").first.click()
    assert "Dietary essential" in page.inner_text(".pw-name")
    capture(
        "Choose Group means. Select a row to compare each set with its measured coverage."
    )
    page.select_option("#pw-tab", "Enrichment")
    assert "overrepresentation" in page.inner_text("#pw-main")
    page.locator("#pw-main [data-pick='0']").click()
    page.eval_on_selector(".page", "e=>e.scrollTop=e.scrollHeight")
    capture(
        "Read the mapping and omission checks. Inspect member ions before proposing a mechanism."
    )
    page.click("#pw-block")
    assert page.input_value("#blk-name") == "Aromatic amino acids"
    page.fill("#blk-name", "Aromatic candidates")
    page.click("#blk-apply")
    assert page.evaluate(
        "p.features['POS/1042'].block.name==='Aromatic candidates' && p.pathways.POS.stale"
    )
    run("blocks")
    assert page.evaluate(
        "p.pathways.POS.results.some(t=>t.name==='Aromatic candidates' && t.size===3)"
    )
    page.select_option("#pw-kind", "ids")
    page.click("#pw-example")
    capture(
        "Paste tab-separated sets in Feature GMT, or load a GMT file with your own IDs."
    )
    run("ids")
    assert len(table("#pw-results")) == 2
    page.select_option("#pw-kind", "gmt")
    page.click("#pw-example")
    run("gmt")
    run("tree", "Kruskal–Wallis")
    assert "Kruskal" in page.inner_text("#pw-main")
    run("som")
    assert "independent data" in page.inner_text(".pw-reading")
    capture(
        "Use the neural map to learn similar profiles. Validate the groups in a separate study."
    )

    # Confirm a cancelled run cannot replace a completed result. Click as
    # soon as the modal mounts, before the first polling interval elapses.
    page.evaluate("""() => {
      document.querySelector('#pw-kind').value='panels';
      document.querySelector('#pw-run').click();
      if(!document.querySelector('#job-progress'))throw Error("Missing progress bar");
      document.querySelector('[data-act="cancel-job"]').click();
    }""")
    page.wait_for_function("() => !pendingJob")
    assert "Cancelled" in page.inner_text("#pw-error")
    assert page.evaluate("p.pathways.POS.kind==='som'")
    page.evaluate(
        """() => {Object.values(p.samples.POS).forEach((s,i)=>s.rat_id='ID'+i%16);return render()}"""
    )
    page.select_option("#pw-method", "Paired")
    page.select_option("#pw-pair", "rat_id")
    run("panels", "Paired")
    assert page.evaluate("p.pathways.POS.pairs.length===16")
    page.evaluate("resetStudy(JSON.parse(JSON.stringify(p)),null,'pathways')")
    assert "Lines connect pairs" in page.inner_text("#pw-output")
    page.set_viewport_size({"width": 980, "height": 670})
    assert page.eval_on_selector(".page", "e=>e.scrollWidth<=e.clientWidth+1")
    page.click('[data-act="mode-NEG"]')
    assert not page.locator("#pw-output").count()
    page.click('[data-act="mode-POS"]')
    assert len(table("#pw-audit")) == 158
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    with studio() as page:
        check(page, parser.parse_args().shots)
    print("Pathway checks passed.")
