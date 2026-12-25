"""Choose Open-world odds in the settings, run it and read the result as a user.

The study is synthetic and lives in a private temporary library. Nothing is
downloaded.
"""

import sys
from pathlib import Path

from check_pipeline import studio
from metir import io

MZ = 195.087652
FRAGMENTS = [[42.0338, 8], [69.0447, 12], [83.0604, 9], [110.0713, 25], [138.0662, 100]]


def check(page, shots=None):
    """Settings, odds, pins, help and a second workflow afterwards."""
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.wait_for_selector("#pipeline-title")
    page.set_default_timeout(30000)
    p = io.project("Synthetic odds test")
    for i, peaks in (("1", FRAGMENTS), ("2", None)):
        f = io.feature(p, "POS", i)
        f.update(mz=MZ, rt=4.2, aligned=True)
        if peaks:
            f["fragment"] = dict(precursor=MZ, adduct="", charge=1, peaks=peaks)
    page.evaluate("project => resetStudy(project,null,'search')", p)

    def act(action):
        page.locator(f'[data-act="{action}"]:visible').first.click()

    def shot(name):
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=shots / f"{name}.png")

    act("match-settings")
    page.wait_for_selector("#modal-help")
    assert not page.is_visible("#am-opt-minConfidence")
    assert page.is_checked("#am-policy-strong")
    page.select_option("#am-opt-workflow", "odds")
    assert page.is_visible("#am-opt-minConfidence")
    assert not page.is_visible("#am-opt-minScore")
    assert page.is_checked("#am-policy-shared")
    assert page.is_disabled("#am-opt-ms2query")
    assert "None of these" in page.inner_text("#am-workflow-note")
    assert "Open-world odds" in page.inner_text("#modal-help")
    # Leaving gives the earlier choices back.
    page.select_option("#am-opt-workflow", "combined")
    assert page.is_checked("#am-policy-strong") and page.is_visible("#am-opt-minScore")
    page.select_option("#am-opt-workflow", "odds")
    page.click("[data-preset=strict]")
    assert page.input_value("#am-opt-minConfidence") == "0.95"
    page.click("[data-preset=balanced]")
    assert page.input_value("#am-opt-minConfidence") == "0.85"
    assert not page.is_visible("#am-policy-review")
    page.fill("#am-opt-minConfidence", "0.5")
    page.uncheck("#am-opt-autoDownload")
    for source in ("gnps", "hmdb", "hmdb_ms", "metlin", "lipidmaps", "msdial"):
        page.uncheck("#am-opt-" + source)
    page.locator("#am-opt-workflow").scroll_into_view_if_needed()
    shot("settings")
    page.click('#am-config [type="submit"]')
    page.wait_for_selector("#am-config", state="hidden")
    status = page.inner_text(".am-status")
    assert "Open-world odds" in status and "50%" in status
    act("match-run")
    page.wait_for_function(
        "() => !pendingJob && p.matching?.POS?.settings.workflow==='odds'"
    )
    page.wait_for_selector("#am-detail .am-verdict")
    rows = page.evaluate("p.matching.POS.rows.filter(r => r.rank === 1)")
    stated = {r["key"]: r["odds"].get("confidence") for r in rows}
    assert stated["POS/1"] is not None and stated["POS/2"] is None
    page.select_option("#am-filter", "All ions")
    page.locator('[data-am-key="POS/1"]').first.click()
    detail = page.inner_text("#am-detail")
    assert "What the odds rest on" in detail and "none of the candidates" in detail
    assert "% confidence" in detail and "/ 100" not in detail
    shot("result")
    with page.expect_download() as table:
        page.locator("button", has_text="Evidence CSV").first.click()
    text = table.value.path().read_text(encoding="utf-8-sig")
    assert "odds_none_of_these" in text and "Open-world odds" in text
    assert "Combined evidence" not in text
    page.locator('[data-am-key="POS/2"]').first.click()
    detail = page.inner_text("#am-detail")
    assert "Link measured fragments" in detail and "Not judged" in detail
    assert "0.0%" not in detail and "What the odds rest on" not in detail
    assert page.evaluate("!p.features['POS/2'].reference")
    # A rejected rival was judged. Only an ion without a spectrum was not.
    texts = page.evaluate("""() => {
      const r = p.matching.POS, rows = r.rows.filter(x => x.key === 'POS/1');
      return rows.map(x => [x.odds.leader, x.odds.chance, x.score]);
    }""")
    assert all(leader is not None for leader, _, _ in texts)
    # Opening and saving the settings again must not change the method.
    act("match-settings")
    page.wait_for_selector("#modal-help")
    assert page.input_value("#am-opt-workflow") == "odds"
    page.click('#am-config [type="submit"]')
    page.wait_for_selector("#am-config", state="hidden")
    kept = page.evaluate("p.matchSettings.POS")
    assert kept["workflow"] == "odds" and kept["minConfidence"] == 0.5
    assert kept["pinPolicy"] == "shared" and kept["combinedPolicy"] == "strong"

    def save(workflow):
        """Reopen the settings, choose a workflow, save and return the settings."""
        act("match-settings")
        page.wait_for_selector("#modal-help")
        page.select_option("#am-opt-workflow", workflow)
        page.click('#am-config [type="submit"]')
        page.wait_for_selector("#am-config", state="hidden")
        return page.evaluate("p.matchSettings.POS")

    # Trying the odds must leave the pins of every other workflow as they were.
    kept = save("tiers")
    assert kept["pinPolicy"] == "strong" and "combinedPolicy" not in kept
    assert save("odds")["pinPolicy"] == "shared"
    # A leftover invalid value in a hidden field must not block saving.
    act("match-settings")
    page.wait_for_selector("#modal-help")
    page.fill("#am-opt-minConfidence", "85")
    page.select_option("#am-opt-workflow", "combined")
    assert page.is_checked("#am-policy-strong")
    page.check("#am-policy-review")
    page.fill("#am-opt-minScore", "40")
    page.select_option("#am-opt-workflow", "odds")
    assert page.input_value("#am-opt-minConfidence") == "0.85"
    page.fill("#am-opt-minConfidence", "0.855")
    page.click('#am-config [type="submit"]')
    page.wait_for_selector("#am-config", state="hidden")
    assert "85.5%" in page.inner_text(".am-status")
    kept = save("combined")
    assert kept["pinPolicy"] == "review" and kept["minScore"] == 75
    # Presets in the odds leave the hidden thresholds of the others alone.
    act("match-settings")
    page.wait_for_selector("#modal-help")
    page.fill("#am-opt-minScore", "82")
    page.select_option("#am-opt-workflow", "odds")
    page.click("[data-preset=strict]")
    page.select_option("#am-opt-workflow", "combined")
    assert page.input_value("#am-opt-minScore") == "82"
    # The odds keep their own policy too, across saves of another workflow.
    page.select_option("#am-opt-workflow", "odds")
    page.check("#am-policy-strong")
    for other in ("tiers", "odds"):
        page.select_option("#am-opt-workflow", other)
    assert page.is_checked("#am-policy-strong")
    page.fill("#am-opt-minConfidence", "0.95")
    page.select_option("#am-opt-workflow", "combined")
    assert page.is_checked("#am-policy-review")
    page.click("[data-preset=explore]")
    page.click('#am-config [type="submit"]')
    page.wait_for_selector("#am-config", state="hidden")
    kept = save("odds")
    assert kept["pinPolicy"] == "strong" and kept["minConfidence"] == 0.95
    # An emptied field that disappears gets its default back.
    act("match-settings")
    page.wait_for_selector("#modal-help")
    page.fill("#am-opt-minConfidence", "")
    page.dispatch_event("#am-opt-minConfidence", "change")
    assert "NaN" not in page.inner_text("#modal-help")
    page.select_option("#am-opt-workflow", "combined")
    page.select_option("#am-opt-workflow", "odds")
    assert page.input_value("#am-opt-minConfidence") == "0.85"
    # Short plot labels keep the open stereochemistry visible.
    short = page.evaluate("""() => {
      const f = {...p.features['POS/1'], reference: {name: 'L-tryptophan (isomer not resolved)'}};
      return [featureLabel(f, 19), featureLabel(f, 10), featureLabel(f), featureLegend(f, 22)];
    }""")
    assert short[0] == "L-tryptophan (?)" and short[1].endswith("(?)"), short
    assert short[2].endswith("(isomer not resolved)")
    assert "(?)" in short[3] and short[3].endswith("#1"), short
    assert not errors, errors
    return stated


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with studio() as page:
        print("Stated confidence", check(page, folder))
    print("Settings, odds, explanations and refusals passed.")
