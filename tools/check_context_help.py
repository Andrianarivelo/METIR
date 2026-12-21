"""Check contextual help in Chromium using only the isolated example study.

Run python tools/check_context_help.py from the checkout. The shared studio
fixture opens a disposable library. Optional screenshots go to --shots DIR.
"""

import argparse
from pathlib import Path

from check_pipeline import studio


def check(page, shots=None):
    """Check all navigation entries, changing plots, and non-destructive use."""
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.wait_for_selector("#pipeline-title")
    page.set_default_timeout(20000)
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    def shot(name):
        """Keep screenshots optional so automated runs leave no study files."""
        if shots:
            page.mouse.move(2, 2)
            page.screenshot(path=shots / f"{name}.png")

    def go(name):
        """Use the navigation button, including for tools below the fold."""
        page.click(f'nav [data-act="go-{name}"]')

    def lesson():
        """A missing selector must never turn into a broken location button."""
        assert not errors, errors
        data = page.evaluate("""() => {
            const guide = $("#help-reading");
            const steps = [...guide.querySelectorAll("li p")];
            return {
              name: $("#help-title")?.textContent,
              active: $("nav button.active").textContent.trim(),
              goal: $(".help-goal")?.textContent,
              steps: steps.map(el => el.textContent),
              takeaway: $(".help-interpret p")?.textContent,
              targets: [...guide.querySelectorAll("[data-locate]")].every(b =>
                  $("#main").querySelector(b.dataset.locate)?.getClientRects().length),
              overflow: guide.scrollWidth - guide.clientWidth,
            };
        }""")
        assert data["name"] == data["active"], data
        assert data["goal"] and data["takeaway"] and data["targets"], data
        assert data["overflow"] <= 1, data
        assert len(data["steps"]) >= 3 and all(data["steps"]), data
        return page.inner_text("#help-reading")

    def tabs(selector):
        """Compare the actual instructional text after each in-place redraw."""
        answers = set()
        buttons = page.locator(selector)
        count = buttons.count()
        assert count >= 2, selector
        for index in range(count):
            buttons.nth(index).click()
            lesson()
            answers.add(page.inner_text("#help-reading ol"))
        assert len(answers) == count, (selector, len(answers), count)

    def dialog_lesson():
        """Only report targets a reader can reach in the native top layer."""
        reader = page.locator("dialog[open] .dialog-guide:visible").last
        reader.wait_for()
        assert reader.locator("li").count() >= 3
        assert reader.locator(".help-interpret p").inner_text()
        assert reader.evaluate("""el => {
            const root = el.closest('dialog');
            const pane = el.querySelector('.help-reading');
            const rect = el.getBoundingClientRect();
            return rect.right <= innerWidth + 1 && rect.left >= 0 &&
                rect.bottom <= innerHeight + 1 && pane.scrollWidth <= pane.clientWidth + 1 &&
                (innerWidth < 1240 || rect.left >= root.getBoundingClientRect().right) &&
                [...pane.querySelectorAll('[data-locate]')].every(button => {
                  const target = root.querySelector(button.dataset.locate);
                  return target && (target.getClientRects().length ||
                    target.closest('details:not([open])')?.querySelector('summary')?.getClientRects().length);
                });
        }""")
        return reader.inner_text()

    # Discover routes from the real navigation, so adding an uncovered page
    # fails this check. Opening definitions or locating items must be read-only.
    pages = page.locator("nav button").evaluate_all(
        "buttons => buttons.map(b => b.dataset.act.slice(3))"
    )
    assert page.is_visible("#help-guide")
    for route in pages:
        go(route)
        lesson()
        before = page.evaluate("JSON.stringify(p)")
        page.click("#help-terms")
        assert page.locator("#help-reading dt").count() >= 3, route
        assert page.evaluate("$$('#help-reading dd').every(e => e.textContent.trim())")
        page.click("#help-steps")
        assert page.evaluate("""() => $$('[data-locate]').every(button => {
            const target = $('#main').querySelector(button.dataset.locate);
            button.click();
            return target.getAnimations().length && getComputedStyle(target).outlineStyle === 'solid';
        })"""), route
        assert page.evaluate("JSON.stringify(p)") == before, route

    # Toggle with a draft name in place. A full application render here would
    # reset the field, its identity, and any scroll position within the tool.
    go("pipeline")
    # Every supported import format gets its own instructions. A new format
    # must return to the steps even when the previous glossary was open.
    before = page.evaluate("JSON.stringify(p)")
    page.click('#head [data-act="import"]')
    kinds = page.eval_on_selector_all("#kind option", "rows => rows.map(r => r.value)")
    help_by_format = set()
    for kind in kinds:
        page.select_option("#kind", kind)
        help_by_format.add(dialog_lesson())
        page.locator("#modal-help .help-heading button").last.click()
        assert page.locator("#modal-help dt").count() >= 3
    assert len(help_by_format) == len(kinds)
    page.select_option("#kind", "injection")
    assert "acquisition log" in dialog_lesson()
    page.keyboard.press("Escape")
    assert page.evaluate("JSON.stringify(p)") == before
    page.locator("#help-reading .help-more summary").first.click()
    page.click("#help-terms")
    page.click("#help-steps")
    assert page.locator("#help-reading .help-more").first.evaluate("e => e.open")
    page.fill("#pipeline-title", "Uncommitted title")
    field = page.query_selector("#pipeline-title")
    main_width = page.locator("#main").bounding_box()["width"]
    page.click("#help-toggle")
    assert page.get_attribute("#help-toggle", "aria-expanded") == "false"
    assert page.locator("#main").bounding_box()["width"] > main_width
    shot("ribbon")
    page.click("#help-toggle")
    assert field.evaluate("e => e.isConnected && e.value === 'Uncommitted title'")
    # Use the same input path as a new user, even if the demo has no sheet.
    with page.expect_file_chooser() as picker:
        page.click('[data-act="pipeline-table"]')
    picker.value.set_files(Path(__file__).resolve().parents[1] / "examples/areas.csv")
    cell = page.wait_for_selector(".sheet-scroll input")
    page.click("#help-toggle")
    page.click("#help-toggle")
    assert cell.evaluate("e => e.isConnected")
    page.click("#help-toggle")
    go("explore")
    assert not page.is_visible("#help-guide")
    page.reload()
    page.wait_for_selector("#pipeline-title")
    assert not page.is_visible("#help-guide")
    page.focus("#help-toggle")
    page.keyboard.press("Enter")
    assert page.is_visible("#help-guide")

    # While the guide has focus the explorer's arrow shortcuts must stay idle.
    go("explore")
    selected = page.evaluate("selected")
    page.focus("#help-reading")
    page.keyboard.press("ArrowDown")
    assert page.evaluate("selected") == selected
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.id === 'help-toggle'")
    page.keyboard.press("Enter")
    tabs(".inspect .tabs button")
    go("results")
    tabs(".evidence-tabs button")
    go("fit")
    if not page.is_visible(".chart"):
        page.locator('[data-act="stats"]').first.click()
        page.click('[data-act="runstats"]')
        page.wait_for_selector(".chart")
    tabs('[data-act^="stat-"]')
    assert "color" in lesson().lower()
    shot("heatmap")

    # Test the actual processing, PCA and result updates without editing any
    # personal data. Reset the demo between tools with dependent fitted state.
    go("processing")
    page.focus('#proc-form [name="standard"]')
    assert "internal standard" in page.inner_text("#help-reading .help-field")
    page.click("#proc-run")
    page.wait_for_selector("#proc-panel")
    assert "Study PCA" in page.inner_text("#proc-pca-status")
    tabs("[data-proctab]")
    page.click('[data-proctab="3"]')
    page.locator("[data-drift]").first.click()
    assert "correction" in lesson().lower()
    assert page.inner_text(".help-topic span") == "Drift"
    go("pca")
    page.click("#pca-form summary")
    page.focus("#pca-scaling")
    assert "Pareto" in page.inner_text("#help-reading .help-field")
    page.click("#pca-run")
    page.wait_for_function("() => !pendingJob")
    page.wait_for_selector("#pca-model")
    assert "PCA fit" in lesson()
    page.reload()
    page.wait_for_selector("#pipeline-title")
    if "insights" in pages:
        go("insights")
        page.click("#ins-run")
        page.wait_for_selector("#ins-plot svg")
        tabs("[data-ins-tab]")
        go("pathways")
        page.select_option("#pw-method", "Paired")
        assert "Pair ID" in lesson()
        page.select_option("#pw-method", "Welch")
        page.click("#pw-run")
        page.wait_for_selector("#pw-tab")
        texts = set()
        for name in ("Effects", "Group means", "Enrichment"):
            page.select_option("#pw-tab", name)
            lesson()
            texts.add(page.inner_text("#help-reading ol"))
        assert len(texts) == 3
        go("blocks")
        tabs("[data-blktab]")
        page.reload()
        go("dual")
        page.click("#du-run")
        page.wait_for_selector("#du-report")
        tabs("[data-du-tab]")

    # Exercise both spectral states with the two fixture injections.
    page.reload()
    go("mzmine")
    page.click('[data-act="raw-example"]')
    page.wait_for_selector(".raw-actions")
    assert "purple" in lesson()
    shot("peaks")
    page.locator("[data-peak]").nth(1).click()
    assert "missing" in lesson()
    page.click('[data-act="raw-settings"]')
    assert "peak detection" in dialog_lesson()
    page.keyboard.press("Escape")
    assert page.is_visible("#help-guide"), "Dialog escape also hid help"

    # Reproduce the one-injection case with the bundled scans. The manager
    # edits the disposable example, never the source files or a user project.
    page.on("dialog", lambda dialog: dialog.accept())
    page.click('[data-act="raw-samples"]')
    dialog_lesson()
    page.check('[data-sample="synthetic-2.mzML"]')
    page.click('[data-act="samples-remove"]')
    page.click('[data-act="samples-apply"]')
    page.wait_for_function("() => p.raw[mode].runs.length === 1")
    assert "one detection in one injection" in lesson()
    shot("single-injection")

    # A narrow drawer closes after locating a control so the target is visible.
    for width in (1024, 820):
        page.set_viewport_size({"width": width, "height": 760})
        page.wait_for_selector("#help-guide", state="hidden")
        page.click("#help-toggle")
        lesson()
        box = page.locator("#help-guide").bounding_box()
        assert 0 <= box["x"] and box["x"] + box["width"] <= width + 1
        assert box["y"] + box["height"] <= 761
        page.locator("[data-locate]").first.click()
        assert not page.is_visible("#help-guide")

    # Opening help after editing a field on a small display must keep its
    # explanation, current input and form node. Escape dismisses help first.
    go("search")
    page.click('[data-act="match-settings"]')
    minimum = page.wait_for_selector("#am-opt-minScore")
    page.fill("#am-opt-minScore", "86")
    page.click("#modal .dialog-toggle span")
    assert "86/100" in dialog_lesson()
    assert "Raising the threshold" in page.inner_text("#modal-help .help-field")
    shot("compact-settings")
    page.keyboard.press("Escape")
    assert page.is_visible("#am-config") and not page.is_visible("#modal-help")
    page.click("#modal .dialog-toggle span")
    page.locator("#modal-help [data-locate]").first.click()
    assert not page.is_visible("#modal-help")
    assert minimum.evaluate("el => el.isConnected && el.value === '86'")
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 1440, "height": 900})
    # Restore the demo groups after the single-injection LC-MS exercise.
    page.reload()
    page.wait_for_selector("#pipeline-title")
    go("asca")
    page.locator('[data-act="fit"]').first.click()
    page.wait_for_selector("#design-preview > *")
    assert "Respect randomization" in dialog_lesson()
    page.focus("#depth")
    assert "interaction" in page.inner_text("#modal-help .help-field")
    shot("design-settings")
    page.keyboard.press("Escape")
    assert not errors, errors
    print(
        f"Context help passed for {len(pages)} tools, result tabs and compact layouts."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    with studio() as browser_page:
        check(browser_page, parser.parse_args().shots)
