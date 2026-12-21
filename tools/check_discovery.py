"""Verify the synthetic discovery workflows and grid editing in Chromium.

Use --shots DIR to capture the README walkthrough. The check uses a temporary
revision store and fails if any search or training step contacts an outside API.
"""

import argparse
import csv
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from metir.server import serve  # noqa: E402


def check(page, folder):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda r: (
            errors.append(r.url)
            if r.url.startswith("http") and not r.url.startswith("http://127.0.0.1:")
            else None
        ),
    )
    page.set_default_timeout(12000)

    def shot(n):
        if folder:
            page.wait_for_timeout(300)
            page.screenshot(path=folder / f"{n:02}.png")

    def click(selector):
        page.locator(selector).first.click()

    def go(name):
        click(f'nav [data-act="go-{name}"]')

    def cmd(name):
        click(f'[data-grid="{name}"]')

    def download(selector):
        with page.expect_download() as grab:
            click(selector)
        return grab.value.path()

    def cell(r, c):
        return page.locator(f'input[data-r="{r}"][data-c="{c}"]')

    def shift_click(r, c):
        cell(r, c).click(modifiers=["Shift"])

    def values(field):
        return page.evaluate("field=>sampleRows().map(r=>r[field])", field)

    go("metadata")
    original = values("Sex")
    cell(0, 4).click()
    shift_click(3, 4)
    shot(1)
    page.select_option("#grid-pick", "Male")
    assert values("Sex")[:4] == ["Male"] * 4
    cmd("undo")
    assert values("Sex") == original
    cmd("template")
    shot(2)
    click("#grid-add")
    assert not any(values("group"))
    cell(0, 4).click()
    page.select_option("#grid-pick", "Control")
    cell(0, 4).click()
    shift_click(2, 4)
    page.keyboard.press("Control+d")
    assert values("group")[:4] == ["Control"] * 3 + [""]
    cell(0, 4).click()
    shift_click(2, 4)
    page.keyboard.press("Control+c")
    cell(4, 4).click()
    page.keyboard.press("Control+v")
    page.wait_for_function("sampleRows()[6].group==='Control'")
    assert values("group").count("Control") == 6
    cmd("undo")
    assert values("group").count("Control") == 3
    cmd("pattern")
    page.select_option("#series-field", "group")
    page.fill("#series-length", "4")
    page.fill("#series-values", "Control, Treated")
    shot(3)
    click("#series-apply")
    assert values("group")[4:8] == ["Treated"] * 4
    cmd("undo")
    assert not values("group")[4]
    # Reload restores the pristine simulated study, including its fitted ASCA+.
    page.reload()
    go("search")
    shot(4)
    before = page.evaluate("JSON.stringify(p.features['POS/1042'].candidates)")
    click("#ref-run")
    page.wait_for_selector("#ref-pin")
    assert "L-tryptophan" in page.inner_text("#ref-detail")
    shot(5)
    page.fill("#ref-filter", "1042")
    with download("#ref-csv").open() as file:
        hits = list(csv.DictReader(file))
    assert hits[0]["agreement"] == "Full key" and hits[0]["ChEBI"] == "16828"
    assert len(hits) > 1
    click("#ref-pin")
    assert page.evaluate("p.features['POS/1042'].reference.id") == "16828"
    assert page.evaluate("JSON.stringify(p.features['POS/1042'].candidates)") == before
    click("#ref-detail [data-key]")
    assert "Pinned hypothesis" in page.inner_text("aside")
    go("search")
    page.fill("#ref-query", "C00078")
    click("#ref-find")
    page.wait_for_selector('#ref-detail a[href*="16828"]')
    shot(6)
    page.select_option("#ref-scope", "Enter m/z")
    page.fill("#ref-mass", "205.09715")
    click("#ref-run")
    page.wait_for_selector("#ref-csv")
    assert not page.locator("#ref-pin").count()
    go("insights")
    page.select_option("#ins-block", "Sex")
    click("#ins-run")
    page.wait_for_selector("#ins-plot svg")
    shot(7)
    assert page.evaluate("p.insights.POS.rows.length") == 158
    assert page.evaluate("p.insights.POS.rows.filter(x=>x.q<.05).length") == 10
    assert "<svg" in download("#ins-plot .plot-tools button").read_text()
    click('#ins-table [data-ion="POS/1079"]')
    assert "1079" in page.inner_text("#ins-profile")
    for idx, tab in enumerate(
        [
            "MA plot",
            "Detection",
            "Co-variation",
            "Scores",
            "Families",
            "Neural map",
            "Prediction",
        ]
    ):
        click(f'[data-ins-tab="{tab}"]')
        if tab == "Neural map":
            click("tr[data-sample='3']")
            assert "S04" in page.inner_text("#ins-drivers")
        if tab == "Families":
            click("[data-class-index]")
            assert page.locator("#ins-members button").count() > 0
        shot(8 + idx)
        with download("#ins-csv").open() as table:
            rows = list(csv.DictReader(table))
        assert rows and rows[0]["factor"] == "Diet" and rows[0]["demo"] == "true"
    click('#head [data-act="export"]')
    report = download('[data-act="report"]').read_text()
    assert (
        "Pinned ChEBI hypotheses" in report
        and "Study insights" in report
        and "four folds" in report
    )
    page.keyboard.press("Escape")
    study = json.loads(download('[data-act="save"]').read_text())
    assert study["features"]["POS/1042"]["reference"]["id"] == "16828"
    assert study["insights"]["POS"]["anchor"] == "POS/1042"
    click('[data-act="mode-NEG"]')
    assert not page.locator("#ins-results .tabs").count()
    click('[data-act="mode-POS"]')
    assert page.locator("#ins-results .tabs").count()
    go("metadata")
    cell(0, 4).fill("Changed")
    page.keyboard.press("Tab")
    assert page.evaluate(
        "!p.insights.POS && p.models.POS.length===0 && p.models.NEG.length>0"
    )
    assert (
        page.evaluate("p.features['POS/1042'].areas")
        == study["features"]["POS/1042"]["areas"]
    )
    assert page.evaluate("p.features['POS/1042'].reference.id") == "16828"

    # Start an aligned project in a different format. Paste a deliberately
    # reversed table and ensure the join follows IDs instead of row position.
    go("pipeline")
    with (root / "examples/areas.csv").open() as file:
        areas = json.dumps(list(csv.DictReader(file))).encode()
    with page.expect_file_chooser() as picker:
        click('[data-act="pipeline-table"]')
    picker.value.set_files(
        dict(name="areas.json", mimeType="application/json", buffer=areas)
    )
    page.wait_for_selector(".sheet-scroll input")
    cmd("paste-table")
    with (root / "examples/samples.csv").open() as file:
        header, *body = file.read().splitlines()
    page.fill("#grid-text", "\n".join([header, *reversed(body)]))
    click("#grid-join")
    click("#join-sheet")
    page.wait_for_selector("#modal", state="hidden")
    assert page.evaluate("p.samples.POS.S01.Diet") == body[0].split(",")[1]
    go("insights")
    click("#ins-run")
    page.wait_for_selector("#ins-plot svg")
    assert page.evaluate("!!p.insights.POS.neural.reason")
    page.evaluate("finishWrites()")
    assert page.evaluate("!!activeBook.id && !activeBook.error")
    click('[data-act="project"]')
    click("[data-book]")
    page.wait_for_selector("#modal", state="hidden")
    go("insights")
    page.wait_for_selector("#ins-plot svg")
    assert page.evaluate("p.insights.POS.rows.length") == 6
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory() as temp,
        serve(library_path=Path(temp) / "studies.db") as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(
            executable_path=os.getenv("METIR_CHROMIUM") or shutil.which("chromium")
        )
        page = browser.new_page(
            viewport={"width": 1380, "height": 920},
            permissions=["clipboard-read", "clipboard-write"],
        )
        try:
            page.goto(f"http://127.0.0.1:{server.server_port}")
            check(page, args.shots)
            print("Discovery checks passed.")
        except Exception:
            if args.shots:
                page.screenshot(path=args.shots / "error.png")
            raise
        finally:
            browser.close()
            server.shutdown()
