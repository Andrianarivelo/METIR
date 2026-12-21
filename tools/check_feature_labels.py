"""Exercise label changes in a temporary desktop library using only the demo."""

import csv
import io

from check_pipeline import studio


def check(page):
    """Keep feature keys and fitted data unchanged throughout a review cycle."""
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.wait_for_selector("#pipeline-title")
    page.set_default_timeout(12000)
    key = "POS/1042"
    name = "Label <A&B>"

    def go(view):
        page.locator(f'nav [data-act="go-{view}"]').first.click()

    def exported(selector):
        with page.expect_download() as downloaded:
            page.locator(selector).click()
        text = downloaded.value.path().read_text(encoding="utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        return next(r for r in rows if r["feature"] == key)

    def frozen():
        return page.evaluate(
            """key => {
                const f = p.features[key];
                return JSON.stringify([f.key, f.id, f.effects, f.areas, f.candidates,
                                       p.statistics.POS, p.models.POS]);
            }""",
            key,
        )

    before = frozen()
    original = page.evaluate("k => display(p.features[k])", key)
    go("asca")
    page.click('[data-act="match-asca"]')
    page.wait_for_function(
        "() => !pendingJob && p.matching?.POS?.screen?.term === term"
    )
    assert page.evaluate(
        """key => {
            const r = p.matching.POS, s = r.screen;
            const eligible = Object.entries(s.tests)
                .filter(([k,t]) => t.q != null && t.q <= s.alpha).map(([k]) => k);
            return eligible.includes(key) && r.scanned === eligible.length &&
                r.rows.every(row => eligible.includes(row.key));
        }""",
        key,
    )
    go("search")
    page.click(f'[data-am-key="{key}"]')
    page.select_option("#am-alt", index=1)
    reviewed = page.inner_text(".am-molecule h2")
    page.click("#am-pin")
    assert page.evaluate("k => p.features[k].reference.method", key) == "manual"
    go("asca")
    row = page.locator(f'.driver[data-key="{key}"]')
    assert reviewed in row.text_content()
    # A fixture with markup-like characters checks SVG, HTML and CSV escaping.
    page.evaluate(
        """async ([key, name]) => {
            const f = p.features[key];
            f.reference = {name, method:'auto', source:'Example', id:'ref-1', score:86};
            await render();
        }""",
        [key, name],
    )
    assert name in row.text_content()
    row.click()
    assert page.evaluate("selected") == key
    assert name in page.locator(f'#cloud [data-key="{key}"] title').text_content()
    assert name in page.locator("#cloud svg[role=img] text").all_text_contents()
    data = exported('#cloud .plot-tools button:text-is("CSV")')
    assert data["name"] == data["feature_name"] == name
    assert data["pin_source"] == "Example" and data["pin_accession"] == "ref-1"
    assert data["pin_method"] == "auto" and float(data["pin_score"]) == 86
    report = page.evaluate("insights.report()")
    assert name not in report and "Label &lt;A&amp;B&gt;" in report
    assert "Example" in report and "ref-1" in report
    # A narrow loading chart must fit both the current label and the top
    # alternatives. Wide capital letters exercise actual font measurement.
    assert page.evaluate(
        """() => {
            const rows = all().slice(0,30).map((f,i)=>({
                ...f, reference:{name:i%2 ? 'MWLMWLMWLMWLMWLWMWW' : 'Cortisone 21-phosphate'}
            }));
            const tmp = document.createElement('div');
            tmp.innerHTML = cloud(rows,rows[1].key,'loading',520,225);
            document.body.append(tmp);
            try {
                const seen = [];
                const labels = [...tmp.querySelectorAll('g[pointer-events=none]')];
                return labels.length >= 2 && labels.length <= 6 && labels.every(el=>{
                    const box = el.querySelector('rect').getBBox();
                    const text = el.querySelector('text').getBBox();
                    const {x,y,width,height} = box;
                    if (text.x < x || text.x + text.width > x + width || x < 0 ||
                        x + width > 520 || y < 0 || y + height > 225) return false;
                    if (seen.some(b => x < b.x+b.width && b.x < x+width &&
                         y < b.y+b.height && b.y < y+height)) return false;
                    seen.push(box);
                    return true;
                });
            } finally { tmp.remove(); }
        }"""
    )
    go("fit")
    stats = exported('[data-act="statscsv"]')
    assert stats["feature_name"] == name and stats["pin_method"] == "auto"
    assert stats["PC1_loading"] and stats["PC2_loading"]
    page.click('[data-act="stat-Volcano"]')
    assert name in page.locator(f'main [data-key="{key}"] title').first.text_content()
    assert name in page.locator(f'main [data-pin-label="{key}"] text').text_content()
    page.click('[data-act="stat-Heatmap"]')
    assert name in page.locator(f'main [data-key="{key}"] text').text_content()
    assert (
        "#1042" in page.locator(f'main [data-key="{key}"] title').first.text_content()
    )
    # A manual replacement and removal must take effect on existing models.
    page.evaluate(
        """async k => {
            p.features[k].reference = {name:'Updated', method:'manual'};
            await render();
        }""",
        key,
    )
    assert "Updated" in page.locator(f'main [data-key="{key}"] text').text_content()
    page.evaluate(
        """async k => {
            const f = p.features[k];
            matching.unpin(f);
            f.matchPreview = {name:'Provisional', score:66};
            await render();
        }""",
        key,
    )
    assert (
        original in page.locator(f'main [data-key="{key}"] title').first.text_content()
    )
    assert page.evaluate(
        """k => {
            const f = p.features[k], noHit = {...f, candidates:[]};
            const a = featureAssignment(noHit);
            return a.feature_name === '? Provisional' && a.preview_score === 66 &&
                a.pin_method === '' && !featureAssignment(f).preview_score &&
                featureLabel({...noHit, matchPreview:null}) === '#1042' &&
                cloud([noHit], null, 'loading', 600, 300).includes('? Provisional');
        }""",
        key,
    )
    assert frozen() == before
    # Replacing a raw alignment clears only the derived state of its polarity.
    assert page.evaluate(
        """() => {
            const both = {POS:{kept:false},NEG:{kept:true}};
            const copy = withoutPolarity({...p, matching:both,
                matchSettings:both, matchFiles:both}, 'POS', []);
            return ['matching','matchSettings','matchFiles'].every(name =>
                !copy[name].POS && copy[name].NEG.kept && both.POS);
        }"""
    )
    assert not errors, errors


if __name__ == "__main__":
    with studio() as page:
        check(page)
    print("ASCA+, Explore, plotting, CSV and review labels passed")
