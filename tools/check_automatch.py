"""Exercise one-click matching, file installation and review in a private test library.

All observations below are synthetic. Never read or modify the default study
library. No live downloads are needed for this browser regression.
"""

import csv
from io import StringIO

from check_pipeline import studio
from metir import io

KEY = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
MZ = 195.087652
MGF = f"""BEGIN IONS
SPECTRUMID=CCMSLIB00000000001
NAME=Synthetic standard
SMILES=Cn1c(=O)c2c(ncn2C)n(C)c1=O
PEPMASS={MZ}
ADDUCT=[M+H]+
76.1 3
118.064 13
146.06 9
END IONS
"""
TABLE = f"""accession,name,formula,monoisotopic_mass,inchikey,biospecimen_locations
HMDB0001847,Caffeine,C8H10N4O2,194.08037556,{KEY},Blood
"""
ATLAS = f"""Name: Synthetic atlas lead
PrecursorMZ: {MZ}
Precursor_type: [M+H]+
Ion_mode: Positive
CompoundClass: Test
Num Peaks: 3
76.1 3
118.064 13
146.06 9
"""


def check(page):
    """Install temporary reference files, apply pins and test review persistence."""
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.wait_for_selector("#pipeline-title")
    page.set_default_timeout(35000)
    p = io.project("Synthetic identification test")
    for mode in ("POS", "NEG"):
        for i in ("1", "2"):
            f = io.feature(p, mode, i)
            f.update(
                mz=MZ,
                rt=4.2,
                aligned=True,
                effects={
                    "Group": dict(
                        source="table", q=0.01 if i == "1" else 0.45, loading=0.8
                    )
                },
            )
    page.evaluate("project => resetStudy(project,null,'search')", p)

    def act(action):
        page.locator(f'[data-act="{action}"]:visible').first.click()

    def file(selector, name, data):
        page.set_input_files(
            selector, dict(name=name, mimeType="text/plain", buffer=data.encode())
        )

    act("match-settings")
    page.wait_for_selector("#modal-help")
    page.focus("#am-opt-margin")
    assert "runner-up" in page.inner_text("#modal-help .help-field")
    page.uncheck("#am-opt-autoDownload")
    # MIST runs automatically if installed. RT and library agree independently.
    page.locator("details.am-group").first.locator("summary").click()
    assert not page.locator("#am-opt-mist").count()
    assert page.input_value("#am-opt-mistWeight") == "24"
    assert page.input_value("#am-opt-mistMargin") == "0.05"
    page.uncheck("#am-opt-ms2query")
    page.locator("details.am-group").first.locator("summary").click()
    page.click("[data-preset=strict]")
    assert page.input_value("#am-opt-minScore") == "90"
    assert "90/100" in page.inner_text("#modal-help-reading")
    page.click("[data-preset=balanced]")
    page.select_option("#am-species", "Rat")
    page.fill("[data-opt=matrix]", "plasma")
    page.locator("[data-slider=hmdbWeight]").press("End")
    assert page.input_value("#am-opt-hmdbWeight") == "10"
    assert "10 points" in page.inner_text("#modal-help-reading")
    assert page.input_value("#am-opt-workflow") == "combined"
    assert page.is_visible("#am-lipidmaps-download")
    page.select_option("#am-opt-workflow", "classic")
    assert page.is_checked("#am-opt-ms2query") and page.is_disabled("#am-opt-sirius")
    page.select_option("#am-opt-workflow", "combined")
    assert not page.is_checked("#am-opt-ms2query")
    page.select_option("#am-opt-workflow", "classic")
    for source, name, text in (
        ("hmdb", "test.csv", TABLE),
        ("gnps", "ref.mgf", MGF),
        ("msdial", "atlas.msp", ATLAS),
    ):
        file("#am-file-" + source, name, text)
        page.wait_for_function(
            "([k,v])=>!pendingJob && document.querySelector('#am-'+k+'-source').textContent.startsWith(v)",
            arg=[source, name],
        )
    page.click("#am-evidence summary")
    file("#am-study-standards", "rt.csv", "chebi_id,rt_min,authentic\n27732,4.2,yes\n")
    file(
        "#am-study-mgf",
        "ions.mgf",
        MGF.replace("SPECTRUMID=CCMSLIB00000000001", "FEATURE_ID=1"),
    )
    page.click("#am-config button[type=submit]")
    page.wait_for_selector("#am-config", state="hidden")
    act("go-asca")
    page.select_option("#term", "Group")
    assert "imported feature q" in page.inner_text("#help-reading")
    act("match-asca")
    # The first classic run also loads the installed model files from disk.
    page.wait_for_selector(".am-q", timeout=180000)
    assert "1 of 2 features" in page.inner_text("#help-reading")
    assert "1 had a direct HMDB hit" in page.inner_text("#help-reading")
    assert page.evaluate(
        "p.matching.POS.scanned===1 && p.matching.POS.rows[0].eligible"
    )
    assert page.evaluate("p.features['POS/1'].reference.method==='auto'")
    assert page.evaluate(
        "!p.features['NEG/1'].reference && !p.features['POS/2'].reference"
    )
    act("match-list-Named")
    assert "Named is selected" in page.inner_text("#help-reading")
    assert page.locator(".driver").count() == 1
    assert "caffeine" in page.locator(".driver").inner_text().lower()
    act("go-search")
    page.wait_for_selector("#am-draw:visible")
    assert page.input_value("#am-filter") == "Strong leaders"
    assert "Blood" in page.inner_text("#am-detail .am-bio")
    assert "GNPS" in page.inner_text("#am-detail")
    assert "HMDB · 1 feature" in page.inner_text("#am-human")
    assert page.evaluate(
        "p.matching.POS.settings.workflow==='classic' && !p.matching.POS.settings.sirius"
    )
    page.select_option("#am-filter", "MS-DIAL screen passed")
    assert "Synthetic atlas lead" in page.inner_text("#am-lipids")
    with page.expect_download() as lipid_csv:
        page.click("#am-lipid-csv")
    assert "Synthetic atlas lead" in lipid_csv.value.path().read_text(
        encoding="utf-8-sig"
    )
    before_preview = page.evaluate("JSON.stringify(p.features)")
    page.click("#am-stats")
    page.click("#am-human")
    assert page.is_visible("#am-review")
    assert page.input_value("#am-filter") == "HMDB candidates"
    assert "HMDB rank 1 of" in page.inner_text("#am-list")
    assert "HMDB0001847" in page.inner_text("#am-detail")
    assert "HMDB contributed 10 points" in page.inner_text("#help-reading")
    page.click("#am-human")
    assert page.input_value("#am-filter") == "All ions"
    assert page.evaluate("JSON.stringify(p.features)") == before_preview
    assert "auto-pinned" in page.inner_text("#help-reading")
    # Review a score using the recorded settings even after the next run's
    # thresholds change. Asking for an explanation cannot pin or edit a row.
    current = page.evaluate("JSON.stringify(p)")
    for check_key in page.locator("[data-explain]").evaluate_all(
        "els => els.map(el => el.dataset.explain)"
    ):
        page.click(f'[data-explain="{check_key}"]')
        explain = page.inner_text("#help-reading .help-field")
        assert "pts" in explain and len(explain) > 85
    assert page.evaluate("JSON.stringify(p)") == current
    act("match-settings")
    page.fill("#am-opt-minScore", "80")
    page.click("#am-config button[type=submit]")
    page.wait_for_selector("#am-config", state="hidden")
    assert "threshold of 75" in page.inner_text("#help-reading")
    assert "80" in page.inner_text(".am-status")
    page.fill("#am-find", "#99999999")
    assert "Reset the filter" in page.inner_text("#help-reading")
    page.fill("#am-find", "")
    assert "auto-pinned" in page.inner_text("#help-reading")
    with page.expect_download() as downloaded:
        page.click("#am-csv")
    rows = list(
        csv.DictReader(
            StringIO(downloaded.value.path().read_text(encoding="utf-8-sig"))
        )
    )
    assert rows[0]["pin_method"] == "auto" and float(rows[0]["human_points"]) == 10
    assert rows[0]["spectrum_accession"] == "CCMSLIB00000000001"
    assert rows[0]["workflow"] == "Classic database workflow"
    assert float(rows[0]["combined_similarity"]) > 0.999
    assert rows[-1]["decision_basis"] == "Outside screen"
    page.click("#am-pin")
    assert "locked" in page.inner_text("#help-reading")
    act("match-run")
    page.wait_for_function("() => !pendingJob && p.matching.POS.scanned===2")
    assert page.evaluate(
        "p.features['POS/1'].matchLocked&&!p.features['POS/1'].reference"
    )
    page.fill("#am-find", "POS/1")
    page.click("#am-pin")
    assert "manually" in page.inner_text("#help-reading")
    act("match-run")
    page.wait_for_function("() => !pendingJob&&!document.querySelector('#modal').open")
    page.evaluate("finishWrites()")
    assert not page.evaluate("activeBook.error")
    assert page.evaluate("p.features['POS/1'].reference.method") == "manual"
    page.reload()
    act("project")
    page.locator("[data-book]").first.click()
    page.wait_for_function("() => p.matching?.POS?.matched===2")
    assert page.evaluate(
        "p.features['POS/1'].reference.method==='manual' && p.matchSettings.POS.hmdbWeight===10 && p.matchFiles.POS.mgf.name==='ions.mgf'"
    )
    assert page.evaluate(
        "p.matchSettings.POS.workflow==='classic' && p.matching.POS.lipids['POS/1'].passed===1"
    )
    # Switch a restored project to the third policy. Existing pins stay manual
    # and identification evidence remains separate from the ASCA feature q.
    act("go-search")
    act("match-settings")
    page.select_option("#am-opt-workflow", "tiers")
    assert page.is_visible("#am-tier-settings")
    assert page.is_disabled("#am-opt-preview") and not page.is_checked(
        "#am-opt-preview"
    )
    assert page.input_value("#am-opt-tierBlankRatio") == "5"
    page.fill("#am-opt-minExplained", "0.61")
    page.locator("details.am-group").first.locator("summary").click()
    page.fill("[data-opt=method]", "LC1")
    page.click("#am-evidence summary")
    file(
        "#am-study-standards",
        "rt.csv",
        "chebi_id,rt_min,authentic,method\n27732,4.2,yes,LC1\n",
    )
    page.click("#am-config button[type=submit]")
    page.wait_for_selector("#am-config", state="hidden")
    act("match-run")
    page.wait_for_function(
        "() => !pendingJob && p.matching.POS.settings.workflow==='tiers'",
        timeout=180000,
    )
    assert page.evaluate("p.matching.POS.settings.minExplained===0.61")
    assert page.evaluate("p.features['POS/1'].reference.method==='manual'")
    page.click('[data-am-level="Putative structure"]')
    assert page.locator("[data-am-review]").count() == 1
    assert "Putative structure" in page.inner_text(".am-tier-note")
    assert "Read the evidence level" in page.inner_text("#help-reading")
    for selector in ("#am-features", "#am-csv"):
        with page.expect_download() as downloaded:
            page.click(selector)
        records = list(
            csv.DictReader(
                StringIO(downloaded.value.path().read_text(encoding="utf-8-sig"))
            )
        )
        assert {r["feature_key"] for r in records} == {"POS/1", "POS/2"}
        assert all(
            r["neutral_group"] == r["feature_key"] and None not in r for r in records
        )
        assert records[0]["run_level"] == "Putative structure"
        if selector == "#am-features":
            assert len(records) == 2 and records[1]["run_level"] == "Unresolved"
        else:
            assert float(records[0]["explained_query_intensity"]) > 0.999
    act("match-settings")
    assert page.input_value("#am-opt-workflow") == "tiers"
    page.select_option("#am-opt-workflow", "combined")
    assert page.is_enabled("#am-opt-preview") and page.is_checked("#am-opt-preview")
    assert not page.is_visible("#am-tier-settings")
    page.keyboard.press("Escape")
    assert not errors, errors
    print(
        "GNPS, HMDB, Evidence tiers, settings, ASCA subset, pins, linked CSV and restored project passed."
    )


if __name__ == "__main__":
    with studio() as tab:
        check(tab)
