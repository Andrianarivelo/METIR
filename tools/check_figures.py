"""Verify plots, table mapping and spectral inspection in the real desktop renderer.

Run with --shots DIR to capture captioned frames for the illustrated manual.
The browser and library are isolated from personal projects and external APIs.
"""

import argparse
import csv
import io
import struct
from pathlib import Path
from zipfile import ZipFile

from check_pipeline import studio

ROOT = Path(__file__).resolve().parents[1]


def inspect_figure(content, width=None):
    """Check media signatures, and exclude flattened PDF images."""
    with ZipFile(io.BytesIO(content)) as archive:

        def read(suffix):
            return archive.read(
                next(n for n in archive.namelist() if n.endswith(suffix))
            )

        assert b"<svg" in read(".svg")
        assert b"<script" not in read(".svg")
        pdf = read(".pdf")
        assert (
            pdf.startswith(b"%PDF-")
            and b"/Subtype /Image" not in pdf
            and b"/Font" in pdf
        )
        png = read(".png")
        assert png[:4] == b"\x89PNG"
        if width:
            assert struct.unpack(">I", png[16:20])[0] == width
        return [
            list(csv.DictReader(io.StringIO(archive.read(n).decode())))
            for n in archive.namelist()
            if n.endswith(".csv")
        ]


def check(page, shots):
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
    page.set_viewport_size({"width": 1320, "height": 820})
    page.set_default_timeout(12000)

    def click(q):
        page.locator(q).first.click()

    def go(name):
        click(f'nav [data-act="go-{name}"]')

    def act(name):
        click(f'[data-act="{name}"]')

    def fresh():
        page.reload()
        page.wait_for_selector("#pipeline-title")

    def capture(group, caption, focus=None):
        print(group, caption, flush=True)
        if not shots:
            return
        folder = shots / group
        folder.mkdir(parents=True, exist_ok=True)
        if focus:
            item = page.locator(focus).first
            item.scroll_into_view_if_needed()
            item.evaluate(
                """e=>{ e.style.outline='3px solid #ffbc63';e.style.outlineOffset='2px'; }"""
            )
        page.mouse.move(2, 2)
        page.wait_for_timeout(350)
        image = folder / f"{len(list(folder.glob('*.png'))):02}.png"
        page.screenshot(path=image)
        image.with_suffix(".txt").write_text(caption, encoding="utf-8")
        if focus:
            item.evaluate("e=>{e.style.outline='';e.style.outlineOffset=''}")

    def download(q):
        with page.expect_download() as grab:
            click(q)
        return grab.value.path().read_bytes()

    def upload(q, name):
        with page.expect_file_chooser() as picker:
            click(q)
        picker.value.set_files(ROOT / "examples" / name)

    def check_charts():
        assert page.evaluate(
            """() => [...document.querySelectorAll('main svg[role=img],#modal[open] svg[role=img]')].every(el=>plotRows.get(el)?.length>0 && el.nextElementSibling?.classList.contains('plot-tools'))"""
        )

    page.wait_for_selector("#pipeline-title")
    go("explore")
    page.wait_for_selector("#cloud .plot-tools")
    check_charts()
    capture(
        "style",
        "Select a feature, then open Style under its map.",
        "#cloud .plot-tools button:last-child",
    )
    click("#cloud .plot-tools button:last-child")
    capture(
        "style",
        "Start with the original colors or choose a paper palette.",
        "#fl-theme",
    )
    page.select_option("#fl-theme", "Paper")
    page.fill("#fl-caption", "A   ·   Positive mode")
    page.fill("#fl-notes", "Simulated plasma   /   Retention time in minutes")
    click("#fl-preview text:text-is('m/z')")
    page.fill("#fl-label", "Mass / charge")
    capture(
        "style",
        "Click an axis label to rename it or adjust its position.",
        "#fl-labels",
    )
    page.fill("#fl-width", "150")
    page.select_option("#fl-dpi", "150")
    click("#fl-copy")
    capture(
        "style",
        "Choose the physical width and resolution. Export all formats with the plotted CSV.",
        "#fl-ZIP",
    )
    (rows,) = inspect_figure(download("#fl-ZIP"), round(150 * 150 / 25.4))
    assert len(rows) == 158 and rows[0]["polarity"] == "POS"
    for row in rows:
        assert float(row["mz"]) == page.evaluate(
            "key=>p.features[key].mz", row["feature"]
        )
    click("#fl-add")
    capture(
        "board",
        "Add a panel to the board. Close it to visit another chart.",
        "#fl-close",
    )
    click("#fl-close")
    click("aside .plot-tools button:last-child")
    click("#fl-paste")
    page.fill("#fl-caption", "B   ·   Peak areas")
    capture(
        "board", "On the second plot, paste the style and set a panel title.", "#fl-add"
    )
    click("#fl-add")
    capture(
        "board",
        "Arrange panels side by side or change the column count.",
        "#fl-columns",
    )
    page.select_option("#fl-columns", "1")
    click("#fl-up1")
    capture(
        "board",
        "Move panels up or down. The ZIP has a separate CSV for each panel.",
        "#fl-ZIP",
    )
    files = inspect_figure(download("#fl-ZIP"))
    assert [len(r) for r in files] == [32, 158]
    click("#fl-close")
    # Restore a saved board and verify the figure is still editable and vector.
    page.evaluate("""async () => {
        const copy = JSON.parse(JSON.stringify(p));
        copy.figureBoard[0].geometry[2].push(["script", [], ["invalid"]]);
        await resetStudy(copy,null,"explore");
        figuresLab.board();
    }""")
    assert page.input_value("#fl-columns") == "1"
    assert page.input_value("#fl-width") == "150"
    assert page.locator("#fl-preview script").count() == 0
    assert "Mass / charge" in page.text_content("#fl-preview")
    assert inspect_figure(download("#fl-ZIP")) == files
    click("#fl-close")
    page.fill("#query", "1042")
    filtered = list(
        csv.DictReader(
            io.StringIO(download("#cloud .plot-tools button:text-is('CSV')").decode())
        )
    )
    assert [row["feature"] for row in filtered] == ["POS/1042"]
    go("fit")
    if not page.locator(".chart svg").count():
        act("stats")
        act("runstats")
    page.wait_for_selector(".chart svg")
    check_charts()
    capture(
        "statistics",
        "PCA displays the largest sources of variation in the selected samples.",
    )
    act("stat-Volcano")
    check_charts()
    capture(
        "statistics",
        "Use the volcano plot to relate effect size to the adjusted q value.",
    )
    act("stat-Heatmap")
    check_charts()
    capture(
        "statistics",
        "Open Style below the heatmap.",
        ".chart .plot-tools button:last-child",
    )
    click(".chart .plot-tools button:last-child")
    page.select_option("#fl-theme", "Paper")
    page.select_option("#fl-scale", "Viridis")
    page.fill("#fl-low", "-1.5")
    page.fill("#fl-high", "1.5")
    capture(
        "statistics",
        "Change the color range. CSV retains the original z scores.",
        "#fl-scale",
    )
    (z,) = inspect_figure(download("#fl-ZIP"))
    assert len(z) == page.locator("#fl-preview rect").count() - 101
    assert max(abs(float(v["z"])) for v in z) > 1.5
    click("#fl-close")

    fresh()
    go("mzmine")
    capture("spectra", "Go to MZmine and open Browse spectra.", '[data-act="spectra"]')
    act("spectra")
    capture("spectra", "Open a peak list or try a synthetic pair.", "#sp-load")
    upload("#sp-load", "library.msp")
    page.wait_for_selector("#sp-figure svg")
    check_charts()
    capture(
        "spectra", "Compare the query above the baseline with the reference below it."
    )
    page.fill("#sp-min", "25")
    page.fill("#sp-lo", "100")
    page.fill("#sp-hi", "200")
    capture(
        "spectra",
        "Limit the mass range and hide peaks below 25% of each base peak.",
        "#sp-min",
    )
    csv_rows = list(
        csv.DictReader(
            io.StringIO(
                download("#sp-figure .plot-tools button:text-is('CSV')").decode()
            )
        )
    )
    assert len(csv_rows) == 5 and float(csv_rows[-1]["display"]) < 0
    assert page.evaluate("p.demo")
    click('#modal [data-act="close"]')
    capture(
        "raw",
        "Start from the synthetic study and try two simulated injections.",
        '[data-act="raw-example"]',
    )
    act("raw-example")
    page.wait_for_selector('[data-act="raw-mgf"]', timeout=30000)
    check_charts()
    assert page.evaluate("p.raw.POS.runs.length") == 2
    capture("raw", "Check scan counts, aligned features and presence across runs.")
    capture(
        "raw",
        "Inspect the ion trace and its associated fragments.",
        "main .plot-tools >> nth=2",
    )
    act("spectra")
    click("#sp-study")
    capture(
        "raw",
        "Open Study fragments to inspect the measured spectra for this alignment.",
        "#sp-figure",
    )
    fresh()
    act("import")
    page.select_option("#kind", "mapped")
    capture(
        "mapping",
        "Choose Map columns for XCMS, MS-DIAL or a custom feature table.",
        "#kind",
    )
    upload('[data-act="choose"]', "xcms.csv")
    page.wait_for_selector("#map-unit")
    capture(
        "mapping",
        "Check the proposed ID and coordinates. This example uses seconds.",
        "#map-unit",
    )
    page.fill("#map-filter", "S0")
    click("#map-visible")
    capture(
        "mapping",
        "Select only the sample intensities. Leave the p column out.",
        "#map-confirm",
    )
    click("#map-confirm")
    page.wait_for_selector(".sheet-scroll input")
    assert abs(page.evaluate("p.features['POS/101'].rt") - 6.18) < 1e-10
    assert page.evaluate("Object.keys(p.features['POS/101'].areas).length") == 8
    capture("mapping", "Check that all eight samples appeared in Metadata.")
    fresh()
    go("metadata")
    capture(
        "metadata",
        "One injection per row. Open Presets to add study-specific columns.",
        '[data-grid="template"]',
    )
    click('[data-grid="template"]')
    capture(
        "metadata",
        "Choose the fields to add. Existing values stay in place.",
        "#grid-add",
    )
    click("#grid-add")
    click('input[data-r="0"][data-c="4"]')
    page.locator('input[data-r="3"][data-c="4"]').click(modifiers=["Shift"])
    page.select_option("#grid-pick", "Control")
    capture(
        "metadata",
        "Shift-click to select a range and choose a value for the whole block.",
        'input[data-r="0"][data-c="4"]',
    )
    click('[data-grid="pattern"]')
    page.select_option("#series-field", "group")
    page.fill("#series-length", "4")
    page.fill("#series-values", "Control, Treated")
    capture(
        "metadata",
        "Use Pattern to preview repeating groups. Check the sort order before applying.",
        "#series-apply",
    )
    fresh()
    go("processing")
    capture(
        "quality",
        "Check the standard and QC settings. Leave absent controls off.",
        "#proc-run",
    )
    click("#proc-run")
    page.wait_for_selector(".proc-tabs")
    check_charts()
    capture("quality", "Check how many features passed each filter.")
    click('[data-proctab="3"]')
    capture("quality", "Open Feature audit to inspect the reasons for exclusion.")
    go("pca")
    page.wait_for_selector(".pca-plots")
    capture(
        "quality",
        "Review the automatic fit or change the settings and rerun Study PCA.",
        "#pca-run",
    )
    check_charts()
    capture(
        "quality",
        "Check the scores and component variance before fitting group effects.",
        ".pca-plots svg",
    )
    go("asca")
    check_charts()
    capture(
        "model", "Read the effect size and permutation p value for the selected term."
    )
    act("fit")
    capture("model", "Choose two independent factors and check the scaling.", "#perms")
    act("run")
    page.wait_for_selector(".large")
    capture(
        "model", "Compare group scores and inspect the strongest feature contributions."
    )
    go("explore")
    page.select_option("#map", "Loading × m/z")
    capture("model", "Check the selected effect in loading space.", "#map")
    go("classes")
    check_charts()
    capture("model", "Open Classes to compare the chemical families represented.")
    fresh()
    go("search")
    click("#ref-run")
    page.wait_for_selector("#ref-pin")
    scan_rows = download("#ref-csv")
    page.evaluate("() => resetStudy(JSON.parse(JSON.stringify(p)),null,'search')")
    page.wait_for_selector("#ref-pin")
    assert download("#ref-csv") == scan_rows
    capture(
        "insights",
        "Run a local scan to compare candidates with the current structure.",
        "#ref-pin",
    )
    go("insights")
    page.select_option("#ins-block", "Sex")
    click("#ins-run")
    page.wait_for_selector("#ins-plot svg")
    check_charts()
    capture("insights", "Inspect group differences and their intervals.")
    for tab in [
        "MA plot",
        "Detection",
        "Co-variation",
        "Scores",
        "Families",
        "Neural map",
        "Prediction",
    ]:
        click(f'[data-ins-tab="{tab}"]')
        check_charts()
        if tab in ["Co-variation", "Scores", "Neural map", "Prediction"]:
            capture(
                "insights",
                {
                    "Co-variation": "Inspect co-varying features around the anchor ion.",
                    "Scores": "Compare intensities with a numeric measurement.",
                    "Neural map": "Look for samples the model reconstructs poorly.",
                    "Prediction": "Compare held-out predictions with shuffled labels.",
                }[tab],
            )
    fresh()
    for kind, name in [
        ("notebook", "selection.ipynb"),
        ("mzmine", "areas.csv"),
        ("samples", "samples.csv"),
        ("sirius", "structures.csv"),
        ("canopus", "classes.tsv"),
        ("spectral", "matches.tsv"),
    ]:
        act("import")
        page.select_option("#kind", kind)
        upload('[data-act="choose"]', name)
        page.locator("#modal").wait_for(state="hidden")
        if kind == "notebook":
            page.fill("#figterm", "Diet contrast")
            capture(
                "review",
                "In Figures, check the proposed effect and IDs before confirming.",
                "#figids",
            )
            act("confirm")
            page.get_by_text("Selection recorded").wait_for()
    go("explore")
    page.fill("#query", "101")
    act("detail-Evidence")
    capture(
        "review",
        "Compare SIRIUS candidates and check the supporting evidence.",
        "#candidate",
    )
    act("detail-Review")
    capture("review", "Record a review decision and a note before selecting a feature.")
    go("transfer")
    capture(
        "review",
        "Use the matching MGF and check which feature IDs are missing.",
        '[data-act="subset"]',
    )
    act("export")
    capture(
        "review",
        "Export review rows, the report or selected IDs. Save the project too.",
    )
    click('#modal [data-act="close"]')
    go("help")
    act("manual")
    viewer = page.frame_locator(".guide-frame")
    viewer.locator("nav a").first.wait_for()
    search = viewer.locator("input")
    search.fill("mirror")
    assert "Inspect spectra" in viewer.locator("nav a:visible").all_text_contents()
    search.fill("")
    images = viewer.locator("main img")
    assert images.count() == 15
    for i in range(images.count()):
        image = images.nth(i)
        image.scroll_into_view_if_needed()
        assert image.evaluate(
            "async im=>{await im.decode();return im.naturalWidth>950}"
        )
    images.first.click()
    viewer.locator("dialog[open]").wait_for()
    viewer.locator("dialog button").click()
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with studio() as page:
        check(page, args.shots)
    print("Figure checks passed.")
