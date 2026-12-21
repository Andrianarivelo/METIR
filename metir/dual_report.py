"""A French, self-contained print view. No scripts or network access."""

import re
from html import escape

from . import __version__

COLORS = ("#007f7c", "#7150ad")
LABELS = {
    "Sex": "Sexe",
    "Phenotype": "Phénotype",
    "Phase": "Phase",
    "Nested_Series": "Séries emboîtées",
}


def _e(value):
    return escape(str(value))


def _n(value, digits=2):
    if value is None:
        return "—"
    if 0 < abs(value) < 10**-digits and digits:
        return f"{value:.1e}".replace(".", ",")
    return (
        f"{value:.{digits}f}".rstrip("0").rstrip(",").replace(".", ",")
        if digits
        else str(round(value))
    )


def _effect(name):
    return " × ".join(LABELS.get(k, k) for k in name.split("_x_"))


def _table(headers, rows):
    return (
        "<table><thead><tr>"
        + "".join(f"<th>{_e(h)}</th>" for h in headers)
        + "</tr></thead><tbody>"
        + "".join(
            "<tr>" + "".join(f"<td>{_e(x)}</td>" for x in row) + "</tr>" for row in rows
        )
        + "</tbody></table>"
    )


def _chart(rows, label="Part ajustée de la somme des carrés"):
    """Dumbbell chart. Open circles are the initial model, solids include order."""
    modes = ("POS", "NEG")
    cols = ("Adjusted_SS_percent", "Adjusted_SS_percent_with_order")
    peak = max(
        [1] + [r.get(m, {}).get(k) or 0 for r in rows for k in cols for m in modes]
    )
    h = 34 + len(rows) * 35
    out = [
        f'<svg role="img" aria-label="{_e(label)}" viewBox="0 0 720 {h}" xmlns="http://www.w3.org/2000/svg">',
        '<g fill="#20354b" font-size="12" font-family="Arial,sans-serif">',
    ]
    for i, m in enumerate(modes):
        x = 206 + 260 * i
        color = COLORS[i]
        out.append(
            f'<text x="{x}" y="14" fill="{color}" font-weight="bold">R{m} · %</text><text x="{x + 156}" y="14">initial → ajusté</text>'
        )
        for j, r in enumerate(rows):
            y = 41 + 35 * j
            if not i:
                caption = _effect(r["name"])
                out.append(f'<text x="0" y="{y + 4}">{_e(caption[:31])}</text>')
            a, b = (r.get(m, {}).get(k) for k in cols)
            out.append(f'<path d="M{x} {y}h146" stroke="#dae2e8" stroke-width="2"/>')
            if a is not None:
                ax = x + 146 * a / peak
                bx = x + 146 * (b if b is not None else a) / peak
                out.append(
                    f'<path d="M{ax} {y}H{bx}" stroke="{color}" stroke-width="3"/><circle cx="{ax}" cy="{y}" r="5" stroke="{color}" fill="white" stroke-width="2"/>'
                )
                if b is not None:
                    out.append(f'<circle cx="{bx}" cy="{y}" r="4" fill="{color}"/>')
            out.append(f'<text x="{x + 156}" y="{y + 4}">{_n(a)} → {_n(b)}</text>')
    return "".join(out) + "</g></svg>"


def _insights(rows):
    out = []
    valid = [
        r
        for r in rows
        if all(
            r.get(m, {}).get("Feature_rank_rho_with_order") is not None
            for m in ("POS", "NEG")
        )
    ]
    significant = [
        r
        for r in valid
        if all(
            (q := r[m].get("Permutation_BH")) is not None and q < 0.05
            for m in ("POS", "NEG")
        )
    ]
    if significant:
        best = max(
            significant,
            key=lambda r: min(
                r[m]["Feature_rank_rho_with_order"] for m in ("POS", "NEG")
            ),
        )
        a, b = best["POS"], best["NEG"]
        out.append(
            f"<b>{_e(_effect(best['name']))}</b> ressort dans les deux modèles initiaux (q de permutation de {_n(a['Permutation_BH'], 4)} et {_n(b['Permutation_BH'], 4)}). Avec l’ordre, la corrélation des rangs atteint {_n(a['Feature_rank_rho_with_order'], 4)} en RPOS et {_n(b['Feature_rank_rho_with_order'], 4)} en RNEG. Vérifier les contrastes par strate et leur sens avant de conclure."
        )
    weak = [
        _effect(r["name"])
        for r in valid
        if all(r[m]["Feature_rank_rho_with_order"] < 0.4 for m in ("POS", "NEG"))
    ]
    if weak:
        out.append(
            f"<b>Priorité au contrôle technique.</b> Pour {_e(' et '.join(weak))}, les rangs changent fortement dans les deux modes (ρ &lt; 0,4). Examiner l’ordre des injections par série et les QC avant de retenir des marqueurs."
        )
    discordant = [
        _effect(r["name"])
        for r in rows
        if all(r.get(m, {}).get("Permutation_BH") is not None for m in ("POS", "NEG"))
        and (r["POS"]["Permutation_BH"] < 0.05) != (r["NEG"]["Permutation_BH"] < 0.05)
    ]
    if discordant:
        out.append(
            f"<b>{_e(', '.join(discordant))}.</b> Un seul mode franchit le seuil de 5 % pour cet effet global. Cet écart de significativité ne démontre pas une différence entre modes."
        )
    return "".join(f"<p>{x}</p>" for x in out)


def _bars(rows):
    h = 24 + len(rows) * 32
    body = [
        f'<svg role="img" aria-label="Couverture moléculaire des panneaux" viewBox="0 0 720 {h}"><g fill="#253b50" font-size="12">'
    ]
    for i, color in enumerate(COLORS):
        x = 282 + 226 * i
        body.append(
            f'<text x="{x}" y="14" fill="{color}" font-weight="bold">{["RPOS", "RNEG"][i]}</text>'
        )
        for j, r in enumerate(rows):
            y = 29 + j * 32
            if i == 0:
                body.append(f'<text x="0" y="{y + 10}">{_e(r["name"][:38])}</text>')
            k = r[["pos", "neg"][i]]
            body.append(
                f'<rect x="{x}" y="{y}" width="145" height="10" rx="4" fill="#eaf0f3"/><rect x="{x}" y="{y}" width="{145 * k / r["expected"]}" height="10" rx="4" fill="{color}"/><text x="{x + 155}" y="{y + 10}">{k} / {r["expected"]}</text>'
            )
    return "".join(body) + "</g></svg>"


CSS = """
@page{size:A4;margin:12mm 15mm}
*{box-sizing:border-box}body{margin:auto;max-width:825px;background:#edf2f5;color:#183349;font:15px/1.48 Arial,sans-serif}
article{background:white;margin:20px auto;padding:40px;break-before:page}article:first-child{break-before:auto}
header,footer{display:flex;align-items:center;justify-content:space-between;font-size:12px;letter-spacing:1px;color:#527085}
header{border-top:4px solid #007f7c;padding-top:12px}header b{color:#007f7c;font-size:15px;letter-spacing:3px}
footer{letter-spacing:0;border-top:1px solid #dfe6ec;margin-top:24px;padding-top:12px}
h1{font-size:30px;line-height:1.13;letter-spacing:-.7px;margin:23px 0 10px}h2{font-size:18px;margin:21px 0 7px;break-after:avoid}
p{margin:8px 0}small,.muted{display:block;color:#526b80;font-size:12px;line-height:1.42}
h1,p,td,th{overflow-wrap:anywhere}svg{width:100%;display:block;margin:14px 0 4px;break-inside:avoid}
aside{background:#edf7f6;border-left:3px solid #007f7c;padding:9px 16px;margin:13px 0;break-inside:avoid}
table{width:100%;border-collapse:collapse;font-size:12px;margin:10px 0;font-variant-numeric:tabular-nums}tr{break-inside:avoid}
td,th{padding:7px 6px;text-align:right;border-bottom:1px solid #e1e9ee}th{background:#eff4f7;color:#335367}
td:first-child,th:first-child{text-align:left}.metrics{display:flex;gap:12px;margin:16px 0}.metrics div{background:#f0f5f7;padding:12px;flex:1;font-size:12px;border-radius:8px}
strong{display:block;font-size:25px;color:#007f7c}li{margin:7px 0}ol{padding-left:22px}
@media print{footer{margin-top:12px;padding-top:8px}td,th{padding:5px}h1{margin-top:15px}h2{margin-top:12px}aside{padding:6px 12px;margin:9px 0}svg{margin:8px 0 0}.metrics{margin:9px 0}body{background:white;line-height:1.36;font-size:13px;print-color-adjust:exact;-webkit-print-color-adjust:exact}article{padding:0;margin:0}h1{font-size:27px}small,.muted{font-size:11.5px}}
figure{margin:18px 0 0;padding-top:12px;border-top:1px solid #dfe6ec;display:grid;grid-template-columns:66% 1fr;gap:14px;align-items:center;break-inside:avoid}
figure img{width:100%;height:auto;max-height:340px;object-fit:contain}
figcaption{overflow-wrap:anywhere;font-size:12px}figcaption b{font-size:15px;color:#007f7c}
@media(max-width:600px){figure{display:block}article{padding:14px}.metrics{flex-wrap:wrap}td,th{padding:5px 2px;font-size:10px}}
"""


def report(r, title, demo=False, figures=()):
    """Illustrate only data actually available. Never infer identities from labels."""
    modes = ("POS", "NEG")
    c, opts = r["coverage"], r["settings"]
    links = r["links"]
    keys = [x for x in links if x["status"] == "Key"]
    unique = len({x["key"] for x in keys})
    tentative = sum(x["status"] == "Mass + RT" for x in links)
    other = len(links) - len(keys) - tentative
    pages = []
    effects = r["effects"]
    contrasts = r["contrasts"]

    def page(section, body):
        badge = "SIMULATION · " if demo else ""
        pages.append(
            f"<article><header><b>METIR</b><span>{badge}RPOS + RNEG　/　{section}</span></header>{body}<footer><span>METIR {_e(__version__)}　·　Analyse exploratoire</span><span>{len(pages) + 1:02}</span></footer></article>"
        )

    if effects:
        body = f"<h1>{_e(title)}</h1><p>Quel effet reste visible quand on tient compte de l’ordre d’injection ?</p>"
        body += (
            "<aside>"
            + (
                _insights(effects)
                or "Comparer les effets dans les deux modes et contrôler la stabilité des rangs."
            )
            + "</aside>"
        )
        body += "<h2>Sensibilité des effets ASCA+ à l’ordre d’injection</h2><small>Part ajustée de la somme des carrés, en %. Le cercle vide montre le modèle initial et le point plein le modèle avec ordre. Échelle commune aux deux modes.</small>"
        body += _chart(effects[:10])
        body += "<small>Les effets sont ajustés séparément et ne se somment pas nécessairement à 100 %. La stabilité des rangs mesure la sensibilité du classement à l’ordre. Elle ne donne ni le sens des variations ni la significativité du second modèle. Un tiret indique une valeur indisponible.</small>"
        if any(
            x.get("POS", {}).get("Permutation_BH") is not None
            or x.get("NEG", {}).get("Permutation_BH") is not None
            for x in effects
        ):
            body += "<h2>Tests globaux du modèle initial</h2>" + _table(
                ["Effet", "q RPOS", "q RNEG", "ρ RPOS", "ρ RNEG"],
                [
                    [
                        _effect(x["name"]),
                        *[
                            _n(x.get(m, {}).get(k), 4)
                            for k in ("Permutation_BH", "Feature_rank_rho_with_order")
                            for m in modes
                        ],
                    ]
                    for x in effects
                    if any(
                        x.get(m, {}).get("Permutation_BH") is not None for m in modes
                    )
                ],
            )
        page("MODÈLES ENREGISTRÉS", body)
    body = "<h1>" + ("Du signal aux molécules" if effects else _e(title)) + "</h1>"
    body += (
        '<div class="metrics">'
        + "".join(
            f"<div><strong>{v}</strong>{label}</div>"
            for v, label in [
                (unique, "clés de structure communes"),
                (tentative, "paires masse + temps"),
                (other, "paires à arbitrer"),
                (r["matchedSamples"], "spécimens appariés"),
            ]
        )
        + "</div>"
    )
    if contrasts:
        body += "<h2>Contrastes enregistrés dans les notebooks</h2>"
        body += _table(
            [
                "Comparaison",
                "RPOS · BH / total",
                "Robustes",
                "RNEG · BH / total",
                "Robustes",
            ],
            [
                [
                    x["name"].replace("|overall", "").replace("_vs_", " vs "),
                    *[
                        v
                        for m in modes
                        for v in (
                            _n(x.get(m, {}).get("N_BH_below_alpha"), 0)
                            + " / "
                            + _n(x.get(m, {}).get("N_features"), 0),
                            _n(x.get(m, {}).get("N_robust"), 0),
                        )
                    ],
                ]
                for x in contrasts
            ],
        )
        body += "<small>BH indique le nombre de signaux sous le seuil ajusté du notebook. « Robustes » reprend sa vérification de sensibilité. Un signal peut figurer dans plusieurs contrastes. Les totaux ne sont pas des nombres de molécules.</small>"
        best = max(contrasts, key=lambda x: x.get("POS", {}).get("N_robust") or 0)
        if best.get("POS", {}).get("N_robust"):
            body += f"<p>En RPOS, commencer par <b>{_e(best['name'].replace('|overall', '').replace('_vs_', ' vs '))}</b> qui présente le plus de signaux robustes. Examiner leur direction par phase et contrôler les spectres MS².</p>"
    body += "<h2>Quelles données permettent une correspondance ?</h2>"
    body += _table(
        [
            "Mode",
            "Lignes disponibles",
            "m/z et temps",
            "Clés distinctes",
            "Ions regroupés",
            "Écartés",
        ],
        [
            [
                "R" + m,
                *[
                    c[m][k]
                    for k in ("total", "coordinates", "keys", "grouped", "skipped")
                ],
            ]
            for m in modes
        ],
    )
    if not unique:
        body += "<aside><b>Recouvrement moléculaire indéterminé.</b> Aucune paire réciproque ne partage une clé de structure exploitable. L’absence de correspondance ne permet pas de conclure à l’absence biologique d’une molécule commune.</aside>"
    else:
        body += "<aside>Une clé InChIKey complète commune soutient une même annotation candidate. Vérifier les fragments, les isomères et un standard authentique avant toute identification définitive.</aside>"
    if any(c[m]["coordinates"] < c[m]["total"] for m in modes):
        body += "<p>Seules les lignes disponibles avec masse et temps entrent dans la recherche par masse. Les étiquettes de figures donnent une sélection partielle. Les identifiants de lignes sont locaux à chaque mode.</p>"
    if not unique or (not r["counts"] and not r["changes"]):
        body += "<h2>Comment compléter cette analyse dans METIR ?</h2><ol><li>Charger les deux tables MZmine alignées d’origine et les résultats ASCA+ correspondants. Conserver les identifiants propres à chaque polarité.</li><li>Ajouter les candidats SIRIUS avec adduit et InChIKey. Vérifier les temps, les blancs, les QC et les spectres des ions prioritaires.</li><li>Dans Combine, choisir un identifiant unique par prélèvement et le même contraste biologique. Il faut au moins deux composés communs quantifiables par panneau pour comparer les scores.</li></ol>"
    body += f"<small>Recherche locale · {_e(opts['ppm'])} ppm · fenêtre ±{_e(opts['rt'])} min · décalage RNEG − RPOS de {_e(opts['shift'])} min · ρ minimal {_e(opts['minimum'])} si calculable sur au moins six paires positives. Les aires des deux modes restent séparées.</small>"
    page("COUVERTURE", body)
    if links or r["edges"]:
        body = "<h1>Correspondances à vérifier</h1><p>Les paires sont classées par niveau de preuve, puis par écart de masse absolu. Les écarts de temps sont corrigés du décalage choisi.</p>"
        kinds = {
            "Key": "Clé commune",
            "Mass + RT": "Masse et temps",
            "Conflict": "Conflit",
            "Ambiguous": "Ambigu",
        }
        body += _table(
            ["Annotation", "RPOS", "RNEG", "Preuve", "ppm", "Δ min", "ρ"],
            [
                [
                    x["name"] or "—",
                    x["pos"][4:],
                    x["neg"][4:],
                    kinds[x["status"]],
                    _n(x["ppm"]),
                    _n(x["dt"], 3),
                    _n(x["rho"]),
                ]
                for x in links[:14]
            ],
        )
        body += f"<small>{min(14, len(links))} sur {len(links)} paires. Un nom affiché peut provenir d’un seul mode. Une clé commune peut manquer de contrôle de masse ou de temps (—). Exporter le CSV pour les adducts, les clés et les conflits.</small>"
        if r["edges"]:
            body += "<h2>Familles d’ions</h2>"
            grouped = [x for x in r["edges"] if x["status"] == "Grouped"]
            body += (
                _table(
                    ["Parent", "Ion", "Hypothèse", "Adduit", "ppm", "Δ min", "ρ"],
                    [
                        [
                            x["parent"],
                            x["child"],
                            x["role"],
                            x["adduct"],
                            _n(x["ppm"]),
                            _n(x["dt"], 3),
                            _n(x["rho"]),
                        ]
                        for x in grouped[:6]
                    ],
                )
                if grouped
                else "<p>Aucune famille non ambiguë.</p>"
            )
        page("CANDIDATS", body)
    if r["changes"]:
        changes = r["changes"]
        source = opts["contrast"]
        caption = (
            _e(source)
            if source
            else f"{_e(opts['factor'])} · {_e(opts['levels'][1])} − {_e(opts['levels'][0])}"
        )
        body = f"<h1>Dans quel sens varient les candidats ?</h1><p>{caption}</p>"
        body += (
            "<p>Log₂FC et q du même contraste sauvegardé pour chaque mode. La stabilité exige le même signe avant et après ajustement dans chaque mode, avec q &lt; 0,05 pour les quatre tests.</p>"
            if source
            else "<p>Variation moyenne de log₂(1 + aire) entre les deux groupes. Les q sont ajustés séparément sur les composés comparables dans chaque mode.</p>"
        )
        concordant = sum(x["pattern"] == "Same direction" for x in changes)
        both = sum(x["pattern"] == "Same direction" and x["bothBH"] for x in changes)
        body += f"<aside>Sur {len(changes)} paires quantifiables, {concordant} varient dans le même sens. Parmi celles-ci, {both} franchissent le seuil de 5 % dans les deux modes. Les mesures peuvent provenir des mêmes prélèvements.</aside>"
        body += _table(
            ["Candidat", "Δ RPOS", "q", "Δ RNEG", "q", "Sens"]
            + (["Stable"] if source else []),
            [
                [
                    x["name"] or x["pos"],
                    *[_n(x[m + k], 3) for m in modes for k in ("delta", "q")],
                    {
                        "Opposite": "Opposé",
                        "Same direction": "Identique",
                        "Flat": "Nul",
                    }[x["pattern"]],
                ]
                + (
                    [{True: "Oui", False: "Non", None: "—"}[x["stable"]]]
                    if source
                    else []
                )
                for x in changes[:16]
            ],
        )
        body += "<small>Jusqu’à 16 paires. Vérifier les effets de matrice et la coélution en priorité pour les variations de sens opposé. Une concordance entre polarités ne constitue pas une réplication indépendante.</small>"
        page("VARIATIONS", body)
    panels = [x for x in r["panels"] if x["pos"] or x["neg"]]
    if panels:
        body = "<h1>Voies et groupes de métabolites</h1><p>Couverture de chaque panneau par les candidats reliés à KEGG. Les barres indiquent une fraction du catalogue. Elles ne mesurent pas un flux biologique.</p>"
        body += _bars(panels[:9])
        tested = [x for x in panels if x["used"] >= 2]
        if tested:
            body += f"<h2>{_e(opts['factor'])} · {_e(opts['levels'][1])} − {_e(opts['levels'][0])}</h2><p>{_e(opts['method'])} · RPOS {_e(r['counts'][0])} et RNEG {_e(r['counts'][1])} par groupe dans l’ordre de référence puis de comparaison.</p>"
            body += _table(
                ["Panneau", "Communs", "Δ RPOS", "q", "Δ RNEG", "q"],
                [
                    [
                        x["name"],
                        x["used"],
                        *[_n(x[m + k], 3) for m in modes for k in ("delta", "q")],
                    ]
                    for x in tested[:8]
                ],
            )
            body += "<small>Moyenne des profils log₂(1 + aire) centrés et réduits par composé, sur les mêmes composés dans les deux modes. Ajustement BH séparé par polarité. Les groupes biologiques des deux modes peuvent se recouvrir.</small>"
            both = [
                x
                for x in tested
                if all(x[m + "q"] is not None and x[m + "q"] < 0.05 for m in modes)
            ]
            if both:
                top = both[0]
                direction = (
                    "de même signe"
                    if top["pattern"] == "Same direction"
                    else "de signes opposés"
                )
                body += f"<aside><b>{_e(top['name'])}</b> présente des variations {direction} avec q &lt; 0,05 dans les deux modes. Vérifier les contributions individuelles et la stabilité entre séries avant une interprétation mécanistique.</aside>"
            else:
                body += "<aside>Aucun panneau ne franchit le seuil de 5 % dans les deux modes. Examiner la couverture et les intervalles de confiance avant de conclure.</aside>"
        else:
            body += "<aside>Comparaison descriptive. Aucun score commun disponible. Contrôler le contraste, la présence de deux composés communs au minimum et la complétude des aires dans les deux modes.</aside>"
        body += "".join(f"<p>{_e(w)}</p>" for w in r["warnings"])
        body += f"<small>Extrait de {len(panels)} panneaux couverts. Les résultats complets et les intervalles à 95 % figurent dans le CSV de METIR.</small>"
        page("VOIES", body)
    # Notebook figures are opt-in. Accept only local raster data, never
    # executable notebook HTML, remote links, file paths or embedded SVG.
    features = {x["id"]: x for x in r["ions"]}
    gallery = []
    for fig in figures[:8]:
        image = fig.get("image", "")
        ion = features.get(fig.get("key"))
        if (
            not ion
            or len(image) > 4_000_000
            or not re.fullmatch(
                r"data:image/(?:png|jpeg);base64,[A-Za-z0-9+/]+={0,2}", image
            )
        ):
            continue
        alt = _e(fig.get("title") or ion["id"])
        name = (_e(str(ion["name"])[:65]) + " · ") if ion.get("name") else ""
        note = _e(str(fig.get("notes") or "")[:360])
        caption = _e(str(fig.get("caption") or fig.get("term") or "")[:190])
        gallery.append(
            f'<figure><img alt="{alt}" src="{image}"><figcaption><b>{name}R{_e(ion["id"])}</b><p>m/z {_n(ion["mz"], 4)} · {_n(ion["rt"])} min</p><p>{note}</p><small>{caption}</small></figcaption></figure>'
        )
    for i in range(0, len(gallery), 2):
        page(
            "PROFILS SÉLECTIONNÉS",
            "<h1>Quels signaux vérifier en MS² ?</h1><p>Les figures originales sont accompagnées des notes de revue de l’étude. Les probabilités affichées sont arrondies. Vérifier les contrastes et les intégrations dans les fichiers sources.</p>"
            + "".join(gallery[i : i + 2])
            + "<aside>Comparer les formes de pics, les blancs et les QC. Vérifier la détection dans chaque groupe avant d’attribuer une différence au phénotype.</aside>",
        )
    return f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; img-src data:; style-src &#39;unsafe-inline&#39;"><title>METIR · {_e(title)}</title><style>{CSS}</style></head><body>{"".join(pages)}</body></html>'
