"""Browser check: ASCA+ level labels and the missing-area policy on a real study.

Opens a saved study in an isolated server (temporary library, the input file
is only read), checks the design labels, the live missing-area summary, fits
ASCA+ with gaps and verifies the recorded policy. Screenshots contain study data.

    python tools/check_missing_areas.py --study D:/METIR_dataset/METIR-study.metir
"""

import argparse
import re
from pathlib import Path

from check_pipeline import studio

# ---------------------------------------------------------------- settings
FACTORS = ("group", "series")
PERMUTATIONS = "199"
# Thousands separators follow the browser locale (comma, space or narrow space).
DIGITS = "replace(/(\\d)[\\u202f\\u00a0, ](?=\\d{3})/g, '$1')"


def plain(text):
    """Remove locale thousands separators so counts compare exactly."""
    return re.sub(r"(?<=\d)[\u202f\u00a0, ](?=\d{3})", "", text)


def check(page, study, screenshots=None):
    """Drive the Fit ASCA+ dialog end to end and assert what the user sees."""
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(60000)

    def click(action):
        root = page.locator("#modal") if page.locator("#modal").is_visible() else page
        root.locator(f'[data-act="{action}"]:visible').first.click()

    def capture(name):
        if screenshots:
            screenshots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=screenshots / f"{name}.png")

    page.wait_for_selector("#pipeline-title")
    click("project")
    page.wait_for_selector('#modal[open] [data-act="open"]')
    with page.expect_file_chooser() as picker:
        click("open")
    picker.value.set_files(study)
    page.wait_for_function("() => !p.demo && p.processing?.POS?.summary.retained > 0")
    page.evaluate("finishWrites()")
    click("go-asca")
    click("fit")
    page.select_option("#factor", FACTORS[0])
    page.select_option("#second", FACTORS[1])
    page.select_option("#perms", PERMUTATIONS)
    page.wait_for_selector('#model-options [data-act="run"]:enabled')

    # 1. Level labels with counts on each term, cells on the interaction.
    terms = page.locator(".model-term")
    first = terms.nth(0).inner_text()
    assert "CPPE" in first and "nCPPE" in first, first
    cells = terms.nth(2).locator(".term-levels i")
    assert cells.count() == 4, cells.count()
    assert page.locator(".term-levels i.sparse").count() >= 1
    assert "(CPPE / SMM1)" in page.inner_text("#design-preview")

    # 2. Live missing-area summary for both policies.
    summary = plain(page.inner_text("#missing-summary"))
    assert "19282 of 22354" in summary and "Keeps 22354" in summary, summary
    capture("missing-replace")
    page.select_option("#missing-policy", "Complete only")
    page.wait_for_function(
        f"() => document.querySelector('#missing-summary').textContent.{DIGITS}.includes('keeps 3072')"
    )
    assert page.locator("#missing-fill").is_hidden()
    page.select_option("#missing-policy", "Replace missing")
    page.fill("#missing-max", "20")
    page.wait_for_function(
        f"() => document.querySelector('#missing-summary').textContent.{DIGITS}.includes('Keeps 6433')"
    )
    page.fill("#missing-max", "50")
    page.wait_for_selector('#model-options [data-act="run"]:enabled')
    assert not page.evaluate(
        "document.querySelector('#modal').scrollWidth > document.querySelector('#modal').clientWidth"
    )

    # 3. The fit now succeeds and records the policy.
    click("run")
    page.wait_for_function("() => p.models?.POS?.[0]?.missing?.kept === 22354", timeout=180000)
    info = page.evaluate("p.models.POS[0].missing")
    assert info["replaced"] == 82309 and info["withGaps"] == 19282, info
    assert "missing filled with 0.5" in page.locator("body").inner_text()
    capture("fitted")
    assert not errors, errors
    print("Missing-area and level-label checks passed:", info)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with studio() as page:
        check(page, args.study, args.screenshots)
