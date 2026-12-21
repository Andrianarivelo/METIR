"""Verify pin controls, real local scoring and labels in an isolated studio."""

import argparse
import csv
import json
from pathlib import Path
import sys

from check_pipeline import studio
from metir import io

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_pin_policy import MZ, MSP, PEAKS, STANDARDS  # noqa: E402


def check(page, shots=None):
    """Use a synthetic demo to avoid installing models or touching the user library."""
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.wait_for_selector("#pipeline-title")
    project = io.project("Pinning policy test")
    project.update(
        demo=True,
        matchSettings={
            "POS": dict(
                autoDownload=False, workflow="tiers", method="LC1", adducts=["[M+H]+"]
            )
        },
        matchFiles={
            "POS": dict(
                msp=dict(name="reference.msp", text=MSP),
                standards=dict(name="standards.csv", text=STANDARDS),
            )
        },
    )
    for i in ("1", "2"):
        f = io.feature(project, "POS", i)
        f.update(
            mz=MZ,
            rt=3.2,
            aligned=True,
            fragment=dict(precursor=MZ, peaks=PEAKS),
            effects={"Group": dict(source="table", q=0.01, loading=0.8)},
        )
    project["features"]["POS/2"]["matchLocked"] = True
    page.evaluate("d => resetStudy(d,null,'search')", project)

    def act(key):
        page.locator(f'[data-act="{key}"]:visible').first.click()

    def choose(key):
        act("match-settings")
        page.wait_for_selector("#am-opt-pinPolicy")
        assert page.locator("[name=pinPolicy]").count() == 3
        assert page.is_checked(
            "#am-policy-" + page.evaluate("p.matchSettings.POS.pinPolicy || 'strong'")
        )
        page.uncheck("#am-opt-autoPin")
        assert page.is_disabled("#am-policy-review")
        page.check("#am-opt-autoPin")
        page.check("#am-policy-" + key)
        if shots and key == "shared":
            shots.mkdir(parents=True, exist_ok=True)
            page.locator("#am-opt-pinPolicy").evaluate(
                "el=>el.scrollIntoView({block:'center'})"
            )
            page.screenshot(path=shots / "pin-options.png")
        page.click("#am-config button[type=submit]")
        page.wait_for_selector("#am-config", state="hidden")
        assert page.evaluate("p.matchSettings.POS.pinPolicy") == key
        act("match-run")
        page.wait_for_function(
            "key=>!pendingJob && p.matching?.POS?.settings.pinPolicy===key", arg=key
        )
        assert page.evaluate(
            "!p.features['POS/2'].reference && !p.features['POS/2'].matchPreview"
        )
        assert page.evaluate("p.matching.POS.ranking.strong===0")

    choose("strong")
    assert page.evaluate("featureLabel(p.features['POS/1'])") == "#1"
    choose("shared")
    assert page.evaluate("featureLabel(p.features['POS/1'])") == "valine"
    assert page.evaluate("!p.features['POS/1'].reference.inchikey")
    page.select_option("#am-filter", "Shared MS² pin")
    assert page.locator("[data-am-review]").count() == 1
    assert "Stereochemistry unresolved" in page.inner_text(".am-state")
    with page.expect_download() as downloaded:
        page.click("#am-csv")
    with downloaded.value.path().open(encoding="utf-8-sig") as file:
        rows = [r for r in csv.DictReader(file) if r["feature_key"] == "POS/1"]
    assert (
        rows[0]["feature_name"] == "valine"
        and rows[0]["proposed_label_type"] == "shared"
    )
    assert not any(r["is_pinned_candidate"].lower() == "true" for r in rows)
    # Round-trip the saved project and make sure no full key appeared.
    with page.expect_download() as saved:
        page.keyboard.press("Control+s")
    restored = json.loads(saved.value.path().read_text(encoding="utf-8"))
    assert restored["matchSettings"]["POS"]["pinPolicy"] == "shared"
    assert "inchikey" not in restored["features"]["POS/1"]["reference"]
    page.evaluate("d => resetStudy(d,null,'search')", restored)
    act("go-asca")
    page.select_option("#term", "Group")
    assert "valine" in page.locator(".driver").first.inner_text()
    act("go-search")
    choose("strong")
    assert page.evaluate("featureLabel(p.features['POS/1'])") == "#1"
    choose("shared")
    page.select_option("#am-filter", "Shared MS² pin")
    page.click("#am-clear")
    assert page.evaluate("p.features['POS/1'].matchLocked")
    # Removing a pin removes its row from the shared pin filter.
    page.select_option("#am-filter", "Unpinned · locked")
    page.click('[data-am-review="POS/1"]')
    page.click("#am-release")
    page.evaluate(
        "text => {p.matchFiles.POS.msp.text=text}",
        MSP + "\n" + MSP.replace("16414", "27477"),
    )
    choose("review")
    assert page.evaluate(
        "featureLabel(p.features['POS/1']).startsWith('? L-valine / D-valine')"
    )
    assert page.evaluate("!p.features['POS/1'].reference")
    page.select_option("#am-filter", "Ambiguous review")
    assert page.locator("[data-am-review]").count() == 1
    assert "Pin target · L-valine" in page.inner_text("#am-list")
    page.click("#am-pin")
    assert page.evaluate("p.features['POS/1'].reference.method==='manual'")
    choose("strong")
    assert page.evaluate("p.features['POS/1'].reference.method==='manual'")
    assert not errors, errors
    print(
        "Three pin policies, ASCA labels, evidence export, locks and manual pins passed."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    with studio() as page:
        check(page, parser.parse_args().shots)
