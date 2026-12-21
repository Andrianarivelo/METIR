"""Verify the model controls, restoration and exports on a local RPPOS snapshot.

Prepare the snapshot with check_pipeline.py --output first. Never writes to the
desktop study library or the input file. Optional screenshots contain study data.
"""

import argparse
import csv
from io import StringIO
from pathlib import Path

from check_pipeline import studio


def check(page, study, screenshots=None):
    """Run the full design, adjusted pair and conditional PCA in a temporary project."""
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(18000)

    def click(action):
        root = page.locator("#modal") if page.locator("#modal").is_visible() else page
        root.locator(f'[data-act="{action}"]:visible').first.click()

    def capture(name):
        if screenshots:
            screenshots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=screenshots / f"{name}.png")

    def save_csv(button):
        with page.expect_download() as downloaded:
            button.click()
        content = downloaded.value.path().read_text(encoding="utf-8-sig")
        return list(csv.DictReader(StringIO(content)))

    def option(role, key):
        return page.locator(f'#model-options input[name="{role}"][value="{key}"]')

    def check_preview(button):
        page.wait_for_selector(f'#model-options [data-act="{button}"]:enabled')
        assert page.inner_text("#design-state") == "Review warnings"
        assert not page.evaluate(
            "document.querySelector('#modal').scrollWidth > document.querySelector('#modal').clientWidth"
        )

    page.wait_for_selector("#pipeline-title")
    click("project")
    page.wait_for_selector('#modal[open] [data-act="open"]')
    with page.expect_file_chooser() as picker:
        click("open")
    picker.value.set_files(study)
    page.wait_for_function(
        "() => !p.demo && p.processing?.POS?.summary.retained === 1333"
    )
    page.evaluate("finishWrites()")
    click("go-asca")
    click("fit")
    page.select_option("#factor", "group")
    page.select_option("#second", "sex")
    option("extra", "phase").check()
    page.select_option("#depth", "full")
    option("covariate", "injection_order").check()
    option("block", "sex").check()
    option("block", "phase").check()
    page.select_option("#perms", "199")
    page.fill("#seed", "91")
    check_preview("run")
    assert page.locator(".model-term").count() == 7
    assert page.locator(".model-term .warn").count() == 3
    assert "13 / 13" in page.inner_text("#design-preview")
    capture("design")
    page.locator("#design-preview .cell-view summary").click()
    assert page.inner_text("#design-state") == "Review warnings"
    assert page.locator("#design-preview .cell-view-row svg").count() == 12
    assert page.locator("#design-preview .cell-view-row line").count() == 99
    capture("sequence")
    page.locator("#design-preview .cell-view summary").click()
    # Blocking every treatment cell removes all supported factorial comparisons.
    bounds = page.locator("#modal").bounding_box()
    option("block", "group").check()
    page.wait_for_function(
        "() => document.querySelector('#design-state').textContent === 'Check settings'"
    )
    assert page.locator('[data-act="run"]').is_disabled()
    assert page.locator("#modal").bounding_box() == bounds
    capture("blocked")
    option("block", "group").uncheck()
    check_preview("run")
    click("run")
    page.wait_for_selector("#modal", state="hidden")
    page.evaluate("finishWrites()")
    assert page.evaluate(
        "p.models.POS.length === 7 && p.models.POS.every(m => m.seed === 91 && m.df[1] === 86)"
    )
    assert page.evaluate("p.models.POS.filter(m=>m.p===null && m.q===null).length") == 3
    page.select_option("#term", "sex")
    assert "Descriptive only" in page.inner_text("main")
    page.locator("details.model-output > summary").click()
    assert page.locator("details.model-output .cell-view-row line").count() == 99
    rows = save_csv(page.locator('[data-act="asca-csv"]'))
    assert len(rows) == 7 and sum(r["p"] == "" for r in rows) == 3
    assert all(r["covariates"] == "injection_order" and r["warnings"] for r in rows)
    capture("effects")
    click("fit")
    check_preview("run")
    assert page.input_value("#depth") == "full"
    assert option("block", "sex").is_checked() and page.input_value("#seed") == "91"
    click("close")
    click("go-fit")
    click("stats")
    page.select_option("#contrast-method", "adjusted")
    page.select_option("#factor", "group")
    page.select_option("#base", "Saline")
    page.select_option("#other", "CPPE")
    option("adjust", "sex").check()
    option("adjust", "phase").check()
    option("covariate", "injection_order").check()
    check_preview("runstats")
    capture("adjustment")
    click("runstats")
    page.wait_for_selector("#modal", state="hidden")
    page.evaluate("finishWrites()")
    assert page.evaluate(
        "p.statistics.POS.ids.length === 70 && p.statistics.POS.df === 65"
    )
    rows = save_csv(page.locator('[data-act="statscsv"]'))
    assert len(rows) == 1333 and rows[0]["method"] == "OLS HC3"
    assert any(r["CI_95_low"] and r["CI_95_high"] for r in rows)
    page.locator("details.model-output > summary").click()
    capture("confidence")
    click("go-pca")
    page.locator("#pca-form summary").click()
    page.select_option("#pca-orderBlock", "sex")
    page.click("#pca-run")
    page.wait_for_function("() => p.pca.POS.models[0].orderBlock==='sex'")
    page.evaluate("finishWrites()")
    rows = save_csv(page.locator('[data-pca-csv="tests"]'))
    assert (
        rows[0]["p_and_q_test"] == "conditional_rho" and rows[0]["p_asymptotic"] == ""
    )
    assert rows[0]["conditional_rho"] and rows[0]["order_block"] == "sex"
    capture("order")
    click("export")
    with page.expect_download() as report:
        click("report")
    html = report.value.path().read_text(encoding="utf-8")
    assert "OLS HC3" in html and "permute within" in html and "Within rho" in html
    # The standalone export must render its ticks without Studio's CSS bundle.
    exported = page.context.browser.new_page()
    try:
        exported.set_content(html)
        exported.locator(".cell-view summary").click()
        ticks = exported.locator(".cell-view-row line")
        assert ticks.count() == 99
        assert ticks.first.evaluate("(e) => getComputedStyle(e).stroke !== 'none'")
        assert (
            exported.locator(".cell-view-row svg").first.bounding_box()["height"] == 14
        )
    finally:
        exported.close()
    page.reload()
    click("project")
    page.locator("[data-book]").first.click()
    page.wait_for_function(
        "() => p.models.POS.length === 7 && p.statistics.POS.df === 65"
    )
    assert page.evaluate("p.pca.POS.models[0].orderBlock==='sex'")
    page.set_viewport_size(dict(width=980, height=670))
    click("go-asca")
    click("fit")
    check_preview("run")
    assert option("extra", "phase").is_checked()
    capture("compact")
    assert not errors, errors
    print(
        "Design preview, restrictions, HC3, conditional PCA, downloads and recovery passed."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with studio() as page:
        check(page, args.study, args.screenshots)
