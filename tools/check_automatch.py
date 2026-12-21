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


def check(page):
    """Install temporary reference files, apply pins and test review persistence."""
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.wait_for_selector("#pipeline-title")
    page.set_default_timeout(12000)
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
    page.uncheck("#am-opt-autoDownload")
    page.click("[data-preset=strict]")
    assert page.input_value("#am-opt-minScore") == "90"
    page.click("[data-preset=balanced]")
    page.select_option("#am-species", "Rat")
    page.fill("[data-opt=matrix]", "plasma")
    page.locator("[data-slider=hmdbWeight]").press("End")
    assert page.input_value("#am-opt-hmdbWeight") == "10"
    for source, name, text in (("hmdb", "test.csv", TABLE), ("gnps", "ref.mgf", MGF)):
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
    act("match-asca")
    page.wait_for_selector(".am-q")
    assert page.evaluate(
        "p.matching.POS.scanned===1 && p.matching.POS.rows[0].eligible"
    )
    assert page.evaluate("p.features['POS/1'].reference.method==='auto'")
    assert page.evaluate(
        "!p.features['NEG/1'].reference && !p.features['POS/2'].reference"
    )
    act("match-list-Named")
    assert page.locator(".driver").count() == 1
    assert "caffeine" in page.locator(".driver").inner_text().lower()
    act("go-search")
    page.wait_for_function("document.querySelector('#am-draw')?.naturalWidth>0")
    assert "Blood" in page.inner_text("#am-detail")
    assert "GNPS" in page.inner_text("#am-detail")
    with page.expect_download() as downloaded:
        page.click("#am-csv")
    rows = list(
        csv.DictReader(
            StringIO(downloaded.value.path().read_text(encoding="utf-8-sig"))
        )
    )
    assert rows[0]["pin_method"] == "auto" and float(rows[0]["human_points"]) == 10
    assert rows[0]["spectrum_accession"] == "CCMSLIB00000000001"
    assert rows[-1]["decision_basis"] == "Outside screen"
    page.click("#am-pin")
    act("match-run")
    page.wait_for_function("() => !pendingJob && p.matching.POS.scanned===2")
    assert page.evaluate(
        "p.features['POS/1'].matchLocked&&!p.features['POS/1'].reference"
    )
    page.fill("#am-find", "POS/1")
    page.click("#am-pin")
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
    assert not errors, errors
    print(
        "GNPS, HMDB, settings, ASCA subset, automatic and manual pins, CSV and restored project passed."
    )


if __name__ == "__main__":
    with studio() as tab:
        check(tab)
