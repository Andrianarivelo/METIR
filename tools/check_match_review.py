"""Review a synthetic polarity in an isolated METIR instance, without downloads."""

import argparse
import csv
from io import StringIO
from pathlib import Path

from check_pipeline import studio

from metir import io

CAFFEINE = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
TRP = "QIVBCDIJIAJPQS-VIFPVBQESA-N"


def study():
    project = io.project("Molecule review · synthetic data")
    project["matchSettings"] = {"POS": {"autoDownload": False, "adducts": ["[M+H]+"]}}
    standard = "chebi_id,rt_min,authentic,method\n27732,4.2,yes,LC1\n"
    project["matchFiles"] = {
        "POS": {"standards": {"text": standard, "name": "standards.csv"}}
    }
    for i, (mz, rt, q) in enumerate(
        [
            (195.087652, 4.2, 0.01),
            (205.09715409, 3.8, 0.055),
            (181.070665, 1.3, 0.06),
            (4811.12, 2.1, 0.05),
            (None, None, None),
            (166.086255, 4.7, 0.43),
        ],
        1,
    ):
        f = io.feature(project, "POS", str(i))
        f.update(
            mz=mz,
            rt=rt,
            aligned=True,
            effects={
                "Diet": {"source": "table", "q": q, "loading": 0.1 * i},
                "Sex": {"source": "table", "q": 0.17, "loading": 0.07 * i},
            },
        )
        if i in (1, 2):
            key = CAFFEINE if i == 1 else TRP
            f.update(spectra=[{"key": key, "cosine": 1, "matchedPeaks": 8}])
            if i == 2:
                f["candidates"] = [
                    {
                        "name": "L-tryptophan",
                        "inchikey": key,
                        "confidence": 1,
                        "rank": 1,
                    }
                ]
    return project


def check(page, shots=None):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.wait_for_selector("#pipeline-title")
    page.set_default_timeout(12000)

    # Pass the same --shots directory to tools/build_guide.py for the manual.
    captions = {
        "molecules": "Choose Review on any row. Read identity confidence and feature q separately.",
        "structure": "Enlarge the structure and compare its full key with the database entry.",
        "overview": "Open Overview. Select Near significance to see the two ions just above the cutoff.",
        "verdict": "Check why the leading structure fell short. These isomers share connectivity.",
        "alternative": "Select another rank to compare its evidence. This leaves the current pin intact.",
        "pin": "A manual choice changes the label. The evidence stays Poor and q remains 0.055.",
    }

    def capture(name):
        if shots:
            folder = shots / "matching"
            folder.mkdir(exist_ok=True, parents=True)
            prefix = folder / f"{list(captions).index(name):02d}"
            prefix.with_suffix(".txt").write_text(captions[name], encoding="utf-8")
            page.wait_for_timeout(300)
            page.screenshot(path=prefix.with_suffix(".png"))

    def read_csv():
        with page.expect_download() as downloaded:
            page.click("#am-csv")
        return list(
            csv.DictReader(
                StringIO(downloaded.value.path().read_text(encoding="utf-8-sig"))
            )
        )

    page.evaluate("project => resetStudy(project,null,'asca')", study())
    page.select_option("#term", "Diet")
    page.click('[data-act="match-asca"]')
    page.wait_for_function("() => !pendingJob && p.matching?.POS?.scanned===2")
    page.locator('[data-act="go-search"]:visible').first.click()
    assert "2 near" in page.inner_text("#am-all")
    assert page.evaluate("p.features['POS/1'].reference.method==='auto'")
    initial = page.evaluate("JSON.stringify(p.features)")
    page.click("#am-all")
    page.wait_for_function("() => !pendingJob && p.matching?.POS?.scanned===6")
    assert page.evaluate("JSON.stringify(p.features)") == initial
    assert page.locator("[data-am-review]").count() == 6
    assert page.locator('#am-list [data-grade="Good"]').count() == 1
    assert page.locator('#am-list [data-grade="Average"]').count() == 1
    assert page.locator('#am-list [data-grade="Poor"]').count() == 4
    assert page.is_disabled('[data-am-select="POS/1"]')  # Prior auto-pin
    assert page.is_disabled('[data-am-select="POS/5"]')  # No match
    page.click("#am-average")
    assert page.input_value("#am-filter") == "Average leaders"
    assert page.locator("[data-am-select]").count() == 1
    page.check('[data-am-select="POS/2"]')
    assert page.is_enabled("#am-pin-selected")
    page.fill("#am-find", "#1")
    assert page.is_disabled("#am-pin-selected")
    page.click("#am-average")
    assert page.locator("[data-am-select]:checked").count() == 0
    page.click("#am-strong")
    assert page.locator("[data-am-review]").count() == 1
    with page.expect_download() as downloaded:
        page.click("#am-strong-csv")
    with downloaded.value.path().open(encoding="utf-8-sig") as file:
        strong = list(csv.DictReader(file))
    assert len(strong) == 1 and strong[0]["candidate_confidence"] == "Good"
    assert strong[0]["full_inchikey"] == CAFFEINE
    page.click("#am-strong")
    assert page.locator("[data-am-review]").count() == 6
    # A blinded, post-hoc check uses the frozen leaders, including abstentions.
    page.click("#am-info")
    with page.expect_download() as downloaded:
        page.click("#am-methods")
    text = downloaded.value.path().read_text(encoding="utf-8")
    assert "MIST" in text and "1 of 6" in text and "≥ 0.05" in text
    page.click("#am-validation summary")
    truth = f"feature_key,inchikey\nPOS/1,{CAFFEINE}\nPOS/2,{TRP}\n"
    page.set_input_files(
        "#am-truth", dict(name="truth.csv", mimeType="text/csv", buffer=truth.encode())
    )
    page.wait_for_selector("#am-validation-csv")
    result = page.inner_text("#am-validation-result")
    assert "50.0%" in result and "100.0%" in result and "1 without a Good" in result
    assert page.evaluate("JSON.stringify(p.features)") == initial
    page.keyboard.press("Escape")
    page.click('[data-am-review="POS/1"]')
    page.wait_for_function("() => document.querySelector('#am-draw')?.naturalWidth>0")
    assert "purine alkaloid" in page.inner_text("#am-detail")
    assert "ChEBI 27732" in page.inner_text("#am-detail")
    page.locator(".am-switch").evaluate("el=>el.scrollIntoView({block:'start'})")
    if shots:
        page.wait_for_selector(".toast", state="hidden")
    capture("molecules")
    page.click("#am-zoom")
    page.wait_for_function("() => document.querySelector('#am-large')?.naturalWidth>0")
    assert CAFFEINE in page.inner_text("#modal")
    capture("structure")
    page.keyboard.press("Escape")
    page.click("#am-stats")
    assert "33.3%" in page.inner_text(
        '#am-overview [data-am-filter="Near significance"].am-stat'
    )
    assert "16.7%" in page.inner_text('#am-overview [data-am-filter="Good"]')
    capture("overview")
    page.click('.am-stat[data-am-filter="Near significance"]')
    assert page.locator("[data-am-review]").count() == 2
    page.click('[data-am-review="POS/2"]')
    assert "Near significance" in page.inner_text("#am-detail")
    assert "connectivity" in page.inner_text(".am-verdict")
    page.locator(".am-verdict").evaluate("el=>el.scrollIntoView({block:'center'})")
    capture("verdict")
    page.click('[data-am-rank="2"]')
    assert "Rank 2" in page.inner_text(".am-verdict") or "Tied" in page.inner_text(
        ".am-verdict"
    )
    assert page.evaluate("JSON.stringify(p.features)") == initial
    page.wait_for_function("() => document.querySelector('#am-draw')?.naturalWidth>0")
    capture("alternative")
    grade = page.inner_text(".am-grade")
    page.click("#am-pin")
    assert "Manually pinned" in page.inner_text("#am-list")
    assert grade == page.inner_text(".am-grade")
    capture("pin")
    page.click("#am-detail [data-key]")
    page.click('[data-act="review-feature"][data-feature="POS/2"]')
    assert page.input_value("#am-alt") == "1"
    page.click("#am-stats")
    assert "16.7%" in page.inner_text('.am-stat[data-am-filter="Manually pinned"]')
    page.click('.am-stat[data-am-filter="Manually pinned"]')
    assert page.input_value("#am-alt") == "1"
    assert page.inner_text("#am-pin") == "Remove pin"
    entries = read_csv()
    pinned = [
        r
        for r in entries
        if r["feature_key"] == "POS/2" and r["is_pinned_candidate"].lower() == "true"
    ]
    assert len(pinned) == 1 and pinned[0]["rank"] == "2"
    assert pinned[0]["candidate_confidence"] == "Poor"
    assert pinned[0]["significance_flag"] == "Near significance"
    assert pinned[0]["families"] and pinned[0]["review_advice"]
    assert sum(x["feature_key"] == "POS/5" for x in entries) == 1
    page.select_option("#am-filter", "Unmatched")
    page.click('[data-am-review="POS/5"]')
    assert "Missing precursor" in page.inner_text("#am-detail")
    assert not page.locator("#am-pin").count()
    page.select_option("#am-filter", "All ions")
    page.fill("#am-find", "purine alkaloid")
    assert page.locator('[data-am-review="POS/1"]').count() == 1
    page.fill("#am-find", "")
    page.set_viewport_size({"width": 850, "height": 760})
    page.click('[data-am-review="POS/2"]')
    assert page.locator("#am-detail").evaluate(
        "el=>document.activeElement===el && el.scrollWidth<=el.clientWidth+1"
    )
    assert page.evaluate("""() => {
        const q=matchReview.windowFor(matchReview.comparisons(
            {settings:p.matching.POS.settings}, [], {contrasts:['A','B'],tests:[
               {key:'A',valid:true,q:0.05}, {key:'B',valid:false,q:0.01},
               {key:'C',valid:true,q:0.049}, {key:'D',valid:true,q:0.06001},
            ]})[0],{nearPercent:20});
        return matchReview.significance(q,'A')==='Near significance' &&
          matchReview.significance(q,'B')==='No feature q' &&
          matchReview.significance(q,'C')==='Significant' &&
          matchReview.significance(q,'D')==='Above window';
    }""")
    page.click('[data-am-review="POS/1"]')
    page.click("#am-keep")
    assert page.evaluate("p.features['POS/1'].reference.method==='manual'")
    page.locator('[data-act="match-run"]:visible').first.click()
    page.wait_for_function("()=>!pendingJob && p.matching.POS.scanned===5")
    assert page.evaluate("p.features['POS/2'].reference.method==='manual'")
    page.select_option("#am-filter", "Near significance")
    assert page.locator("[data-am-review]").count() == 2
    page.select_option("#am-comparison", index=1)
    assert page.locator("[data-am-review]").count() == 0
    check_bulk_pins(page)
    assert not errors, errors
    print(
        "Match scope, confidence, near q, overview, single and bulk pins, CSV and narrow view passed."
    )


def check_bulk_pins(page):
    """Repeat an ion across pages and protect manual decisions in a synthetic study."""
    project = study()
    for i in range(7, 54):
        f = io.feature(project, "POS", str(i))
        f.update(
            {
                k: v
                for k, v in project["features"]["POS/2"].items()
                if k not in ("key", "id")
            }
        )
    for i, status in [(7, "Hold"), (8, "Exclude")]:
        project["features"][f"POS/{i}"]["status"] = status
    project["features"]["POS/9"]["matchLocked"] = True
    project["features"]["POS/10"]["choice"] = 0
    page.evaluate("project => resetStudy(project,null,'search')", project)
    page.locator('[data-act="match-run"]:visible').first.click()
    page.wait_for_function("()=>!pendingJob && p.matching?.POS?.scanned")
    page.click("#am-all")
    page.wait_for_function("()=>!pendingJob && p.matching.POS.settings.reviewAll")
    # Exclusion lowers this candidate to Poor. Check it before filtering.
    page.fill("#am-find", "#8")
    assert page.is_disabled('[data-am-select="POS/8"]')
    page.click("#am-average")
    for i in (7, 9, 10):
        assert page.locator(f'[data-am-select="POS/{i}"]:disabled').count() == 1
    page.click('[data-am-review="POS/2"]')
    page.click('[data-am-rank="2"]')
    page.click("#am-pin")
    assert page.is_disabled('[data-am-select="POS/2"]')
    page.click("#am-select-all")
    assert "43 of 43" in page.inner_text("#am-selected")
    page.click("#am-next")
    assert page.locator("[data-am-select]:checked").count() == 7
    page.click("#am-clear-selection")
    assert page.is_disabled("#am-pin-selected")
    page.click("#am-select-all")
    page.uncheck('[data-am-select="POS/53"]')
    page.click("#am-prev")
    page.click('[data-am-review="POS/11"]')
    page.click('[data-am-rank="2"]')
    assert "42 of 43" in page.inner_text("#am-selected")
    before = page.evaluate("p.history.length")
    page.click("#am-pin-selected")
    assert page.evaluate("p.history.length") == before + 1
    assert page.is_disabled("#am-pin-selected")
    assert page.evaluate("""() => p.matching.POS.rows.every(row => {
        const f=p.features[row.key], i=Number(f.id);
        if (i===2) return matchReview.isPin(f,row)===(row.rank===2);
        if (i<7) return true;
        if (i<=10 || i===53) return !f.reference;
        return f.reference?.method==='manual' && f.reference.confidence==='Average'
          && matchReview.isPin(f,row)===(row.rank===1);
    })""")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    with studio() as tab:
        check(tab, parser.parse_args().shots)
