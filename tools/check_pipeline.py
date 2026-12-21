"""Exercise full imports and autosave on a local study, never the default database.

Run with METIR_REFERENCE_STUDY set to the folder containing the two workbooks
and the 01 CSV. Use --output only for a private directory outside source control.
"""

import argparse
import csv
import json
import os
import shutil
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from metir.server import serve


@contextmanager
def studio():
    """Launch a real loopback server and isolate all private autosaves."""
    with (
        tempfile.TemporaryDirectory() as folder,
        serve(library_path=Path(folder) / "studies.db") as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(
            executable_path=os.getenv("METIR_CHROMIUM") or shutil.which("chromium")
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(30000)
        page.on("pageerror", lambda exc: print("Browser error", exc, flush=True))
        try:
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            yield page
        except Exception:
            print(page.locator("body").inner_text()[-1250:])
            raise
        finally:
            browser.close()
            server.shutdown()


def check(page, folder, output, screenshots=None):
    """Cover both UI data integrity checks and notebook reference results."""
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    if output:
        output.mkdir(exist_ok=True, parents=True)

    def capture(name):
        if screenshots:
            screenshots.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=screenshots / f"{name}.png")

    def click(action):
        page.locator(f'[data-act="{action}"]').first.click()

    def upload(locator, pattern):
        with page.expect_file_chooser() as picker:
            page.locator(locator).first.click()
        picker.value.set_files(next(folder.glob(pattern)))

    def export(locator, filename, signature=None):
        with page.expect_download() as downloaded:
            page.locator(locator).first.click()
        contents = downloaded.value.path().read_bytes()
        if signature:
            assert contents.startswith(signature), filename
        if output:
            downloaded.value.save_as(output / filename)
        return contents

    def sync():
        page.evaluate("finishWrites()")
        assert not page.evaluate("activeBook.error")

    page.wait_for_selector("#pipeline-title")
    capture("pipeline")
    page.fill("#pipeline-title", "Plasma Rat · RPPOS")
    start = perf_counter()
    upload('[data-act="pipeline-table"]', "01_*.csv")
    page.wait_for_selector(".sheet-scroll input")
    assert page.evaluate("aligned().length") == 2433
    assert page.locator(".sheet-scroll tbody tr").count() == 128
    sync()
    print("Aligned and saved", perf_counter() - start, flush=True)
    grid = page.query_selector(".sheet-scroll")
    for kind, pattern in [("samples", "Metadata*.xlsx"), ("injection", "RPPOS*.xlsx")]:
        upload(f'[data-grid="{kind}"]', pattern)
        page.wait_for_selector("#join-sheet:enabled")
        capture("join-" + kind)
        page.click("#join-sheet")
        page.wait_for_selector("#modal", state="hidden")
        sync()
        assert grid.evaluate("el => el === document.querySelector('.sheet-scroll')")
    assert page.evaluate("sheetData().imports.map(x=>[x.matched,x.extra.length])") == [
        [99, 0],
        [128, 7],
    ]
    assert page.evaluate(
        """sampleRows().filter(isBiological).every(s =>
            s.sample_group === [s.sex,s.group,s.phase].join('-'))"""
    )
    injection, original_group = page.evaluate(
        """() => {
            const [key, s] = Object.entries(p.samples.POS).find(([,s]) => isBiological(s));
            return [key, s.group];
        }"""
    )
    assert page.evaluate("sheetErrors().size") == 0
    capture("metadata")
    page.click('[data-grid="order-map"]')
    assert page.locator("#injection-map rect title").count() == 128 + 3 * 99
    assert "135" in page.locator("#injection-map text").all_text_contents()
    assert "sex" in page.locator("#modal .warn").inner_text()
    capture("order-map")
    if output:
        for fmt in ("SVG", "PNG", "PDF"):
            export(
                f"#injection-map .plot-tools button:text-is('{fmt}')",
                "figures/injection-order." + fmt.lower(),
            )
    click("close")
    export('[data-grid="csv"]', "sample-sheet.csv")
    click("go-processing")
    page.click("#theo")
    assert page.locator('#proc-form [type="submit"]').count() == 1
    assert "Process + PCA" in page.inner_text("#proc-run")
    start = perf_counter()
    page.click("#proc-run")
    page.wait_for_selector(".proc-tabs")
    sync()
    print("Processed, fitted PCA and saved", perf_counter() - start, flush=True)
    assert page.evaluate("activeData().summary.retained") == 1333
    assert page.evaluate("p.pca.POS.source === 'Filtered' && !activeData().studyPca")
    assert "8 fits" in page.inner_text("#proc-pca-status")
    automatic = page.evaluate("p.pca.POS.models[0]")
    assert abs(automatic["variance"][0] - 24.010803) < 0.0001
    assert abs(automatic["tests"][0]["rho"] + 0.837069) < 0.0001
    capture("processing")
    for i, stage in enumerate(["overview", "standard", "drift", "audit", "export"]):
        page.click(f'[data-proctab="{i}"]')
        capture(stage)
        if i < 3 and output:
            names = {
                "overview": [
                    "detection",
                    "rsd-robust",
                    "rsd-classical",
                    "dilution-response",
                ],
                "standard": ["standard"],
                "drift": ["before", "after", "dilution"],
            }

            def export_panels(stems):
                """Write each diagnostic as a vector file, a PNG and a PDF."""
                for index, stem in enumerate(stems):
                    for fmt, sig in [
                        ("SVG", b"<svg"),
                        ("PNG", b"\x89PNG"),
                        ("PDF", b"%PDF-"),
                    ]:
                        export(
                            f".plot-tools >> nth={index} >> button:text-is('{fmt}')",
                            "figures/" + stem + "." + fmt.lower(),
                            sig,
                        )

            export_panels(names[stage])
            if stage == "drift":
                # Export the one retained feature with sparse end coverage.
                edge = page.evaluate(
                    "activeData().metrics.find(m=>m.retained && m.poorEdge).id"
                )
                page.fill("#drift-id", edge)
                page.keyboard.press("Tab")
                assert (
                    "Review weak coverage" in page.locator("#proc-results").inner_text()
                )
                export_panels([f"edge-{edge}-{name}" for name in names[stage]])
    for key in ["audit", "standard", "settings", "analysis", "filtered", "curves"]:
        content = export(f'[data-matrix="{key}"]', key + ".csv")
        if key == "analysis":
            rows = list(csv.reader(content.decode().splitlines()))
            assert len(rows) == 129 and len(rows[0]) == 1350
    click("go-pca")
    page.wait_for_selector(".pca-plots")
    start = perf_counter()
    page.click("#pca-run")
    page.wait_for_function("() => !pendingJob")
    sync()
    print("PCA and saved", perf_counter() - start, flush=True)
    assert page.evaluate("p.pca.POS.models.length") == 8
    fit = page.evaluate("p.pca.POS.models[0]")
    assert abs(fit["variance"][0] - 24.010803) < 0.0001
    assert abs(fit["tests"][0]["rho"] + 0.837069) < 0.0001
    assert fit["blocks"]
    capture("pca")
    for kind in ("qc", "scores", "tests"):
        export(f'[data-pca-csv="{kind}"]', f"pca-{kind}.csv")
    if output:
        for i in range(page.locator("#study-pca .plot-tools").count()):
            for fmt in ("SVG", "PNG", "PDF"):
                export(
                    f"#study-pca .plot-tools >> nth={i} >> button:text-is('{fmt}')",
                    f"figures/pca-{i + 1}." + fmt.lower(),
                )
    saved = export('[data-act="save"]', "Plasma-Rat-RPPOS.metir")
    assert json.loads(saved)["processing"]["POS"]["summary"]["retained"] == 1333
    page.reload()
    click("project")
    page.locator("[data-book]").first.click()
    page.wait_for_selector("#save-state")
    assert page.evaluate("p.pca.POS.models.length") == 8
    click("go-mzmine")
    page.locator('main [data-act="go-explore"]').first.click()
    page.select_option("#filter", "Retained")
    assert page.evaluate("sorted().length") == 1333
    page.select_option("#feature-range", "3")
    assert page.locator(".listcard tbody tr").count() == 133
    assert page.locator("#cloud g[data-key]").count() == 1333
    assert page.evaluate("selected === sorted()[1200].key")
    capture("explorer")
    click("svg")
    for chart in (0, 1):
        controls = page.locator(f'#modal [data-plot="{chart}"]')
        assert controls.all_text_contents() == ["SVG", "PNG", "PDF", "CSV", "Style"]
    export('[data-plot="0"][data-format="SVG"]', "figures/feature-map.svg", b"<svg")
    if output:
        for fmt in ("PNG", "PDF"):
            export(
                f'[data-plot="0"][data-format="{fmt}"]',
                "figures/feature-map." + fmt.lower(),
            )
    click("close")
    click("go-fit")
    click("stats")
    page.select_option("#factor", "group")
    click("runstats")
    page.wait_for_selector(".chart svg")
    assert page.evaluate("p.statistics.POS.ids.length") == 99
    sync()
    click("go-asca")
    click("fit")
    page.select_option("#factor", "group")
    page.select_option("#second", "sex")
    page.select_option("#perms", "199")
    click("run")
    page.wait_for_selector(".large")
    sync()
    assert page.evaluate("p.models.POS[0].ids.length") == 99
    assert page.evaluate("aligned().filter(f=>f.effects.group).length") == 1333
    click("go-metadata")
    # Repeat the same workbook join, moving across the preview and the
    # underlying sheet. Neither hovering nor reapplying should replace cells.
    cell = page.query_selector(".sheet-scroll input")
    page.eval_on_selector(".sheet-scroll", "el => el.scrollTop = 500")
    upload('[data-grid="samples"]', "Metadata*.xlsx")
    # This check intentionally reapplies the same file. The default protects
    # earlier matches, which is covered independently by check_metadata_keep.
    page.uncheck("#keep-linked")
    page.wait_for_selector("#join-sheet:enabled")
    modal = page.locator("#modal")
    assert modal.evaluate(
        "el => getComputedStyle(el, '::backdrop').backdropFilter === 'none'"
    )
    bounds = modal.bounding_box()
    for x, y in ((0.95, 0.06), (0.25, 0.55), (0.04, 0.85), (1.1, 0.63), (0.5, 0.43)):
        page.mouse.move(
            bounds["x"] + x * bounds["width"],
            bounds["y"] + y * bounds["height"],
            steps=10,
        )
        assert modal.bounding_box() == bounds
        assert modal.evaluate("el => el.matches(':modal')")
    page.click("#join-sheet")
    modal.wait_for(state="hidden")
    sync()
    assert cell.evaluate("el => el.isConnected")
    assert page.eval_on_selector(".sheet-scroll", "el => el.scrollTop") == 500
    assert page.evaluate("sheetData().imports.length === 2 && p.models.POS.length > 0")
    assert page.evaluate("activeData().summary.retained") == 1333
    assert page.evaluate("p.pca.POS.models.length") == 8
    page.fill("#sheet-query", injection)
    row = page.locator(".sheet-scroll tbody tr")
    assert row.count() == 1
    page.get_by_label(f"{injection} group", exact=True).fill("Temporary")
    page.keyboard.press("Enter")
    sync()
    assert page.evaluate(
        "!activeData() && !p.pca.POS && !p.statistics.POS && !p.models.POS.length"
    )
    page.click('[data-grid="undo"]')
    sync()
    assert page.evaluate("key => p.samples.POS[key].group", injection) == original_group
    click("history")
    page.locator("[data-book]").filter(has_text="Study PCA").first.click()
    page.wait_for_selector("#modal", state="hidden")
    sync()
    assert page.evaluate("p.pca.POS.models.length") == 8
    click("go-processing")
    # Submitting from a field has to run the same combined job as a click.
    page.press('#proc-form [name="standard"]', "Enter")
    page.wait_for_function("() => !pendingJob")
    sync()
    assert "8 fits" in page.inner_text("#proc-pca-status")
    assert page.evaluate("p.pca.POS.models.length === 8 && !p.models.POS.length")
    # Editing a sorted range must update the visible samples only.
    click("go-metadata")
    page.fill("#sheet-query", original_group)
    page.click('[data-grid="new"]')
    page.fill("#column-name", "Check")
    page.click("#add-field")
    page.locator('.sheet-scroll input[aria-label$=" Check"]').first.evaluate(
        """input => {
            const data=new DataTransfer();
            data.setData("text/plain","alpha\\nbeta");
            input.dispatchEvent(new ClipboardEvent("paste",{clipboardData:data,bubbles:true}));
        }"""
    )
    assert page.evaluate("sampleRows().filter(row=>row.Check).length") == 2
    page.click('[data-grid="undo"]')
    assert page.evaluate("sampleRows().filter(row=>row.Check).length") == 0
    sync()
    assert not errors, errors
    print("Study workflow passed.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with studio() as page:
        check(
            page,
            Path(os.environ["METIR_REFERENCE_STUDY"]),
            args.output,
            args.screenshots,
        )
