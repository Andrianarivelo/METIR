"""Choose a safe display label without changing a candidate's evidence grade."""

import re

from rdkit import Chem

MODES = ("strong", "shared", "review")
NAMES = dict(strong="Strong only", shared="MS² supported", review="Ambiguous review")
# Standard InChIKey with an empty stereo, isotope and protonation layer.
UNSPECIFIED = "-UHFFFAOYSA-N"


def _graph(record):
    """Remove stereochemistry while retaining isotopes, charges and bonding."""
    smiles = record.get("smiles")
    if not smiles:
        return None
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    Chem.RemoveStereochemistry(mol)
    return Chem.MolToSmiles(mol)


def _shared(lead, siblings):
    """Only reuse a deposited stereo-unspecified name for this neutral graph.

    A connectivity prefix alone cannot distinguish e.g. isotopes, salts or
    normalized tautomers. Never guess a generic name by deleting characters.
    """
    prefix = lead["ref"][:14]
    neutral = next((r for r in siblings if r["ref"] == prefix + UNSPECIFIED), None)
    if not neutral:
        return None
    record = neutral["_record"]
    name = record.get("name", "").strip()
    if not name or re.search(r"(^|[\s-])([DLRS]-|\([RS]\)-)", name):
        return None
    graph = _graph(record)
    if not graph or any(
        r["adduct"] != lead["adduct"]
        or r["_record"]["formula"] != record["formula"]
        or _graph(r["_record"]) != graph
        for r in siblings
    ):
        return None
    # Deliberately omit the full key and specific accession. The exact
    # stereoisomer was never selected and cannot serve as a pathway ID.
    return dict(
        kind="shared",
        name=name,
        connectivity=prefix,
        smiles=graph,
        formula=record["formula"],
        alternatives=len(siblings),
    )


def label(ranked, opts, *, stereo, close_points, close_spectra):
    """Resolve a sole stereo block or present rivals as an unpinned question.

    The caller has already checked every non-ambiguity gate, including QC,
    score and workflow corroboration. Inspect the complete list before
    shortlisting so neither a discarded isomer nor a rival can be hidden.
    """
    lead = ranked[0]
    ms = lead["evidence"]["ms2"]
    if not (ms.get("local") and ms.get("verified") and ms["status"] == "support"):
        return
    siblings = [x for x in ranked if x["ref"][:14] == lead["ref"][:14]]
    if stereo and not close_points and not close_spectra:
        shared = _shared(lead, siblings)
        if shared:
            lead["pinLabel"] = shared
            return
    if opts["pinPolicy"] != "review":
        return
    # Preserve the competing experimental names, including the strongest
    # spectral rival even if it is outside the normal retained score window.
    choices = {}
    competitors = sorted(ranked[1:], key=lambda r: not r.get("spectralRivalOfLeader"))
    for row in [lead, *competitors]:
        ev = row["evidence"]
        if row["isotopeChild"] or any(x["status"] == "conflict" for x in ev.values()):
            continue
        same = row["ref"][:14] == lead["ref"][:14]
        near = (
            close_points
            and row.get("priority") == lead.get("priority")
            and lead["score"] - row["score"] < opts["margin"]
        )
        rival = close_spectra and row.get("spectralRivalOfLeader")
        if not (same or near or rival):
            continue
        if not same and not (ev["ms2"].get("verified") and ev["ms2"].get("local")):
            continue
        name = row["_record"].get("name")
        if name:
            choices.setdefault(name.casefold(), name)
    if len(choices) >= 2:
        names = list(choices.values())
        text = " / ".join(names[:2])
        if len(names) > 2:
            text += f" (+{len(names) - 2})"
        lead["pinLabel"] = dict(kind="review", name=text, alternatives=len(names))


def planar(ranked, siblings):
    """Name the connectivity when only stereochemistry or a tautomer is open.

    Prefer a deposited stereo-unspecified name. Otherwise keep the leading name
    and say what is missing, so it can never be read as one exact isomer.
    """
    lead = ranked[0]
    same = [r for r in siblings if r["ref"][:14] == lead["ref"][:14]]
    shared = _shared(lead, same) if len(same) > 1 else None
    if not shared:
        record = lead["_record"]
        name = (record.get("name") or "").strip()
        graph = _graph(record)
        if not name or not graph:
            return
        shared = dict(
            kind="shared",
            name=name + " (isomer not resolved)",
            connectivity=lead["ref"][:14],
            smiles=graph,
            formula=record["formula"],
            alternatives=len(siblings),
        )
    lead["pinLabel"] = shared


def describe(report):
    """Record the policy separately from strong identity counts and validation."""
    opts = report["settings"]
    policy = opts["pinPolicy"]
    labels = [r["pinLabel"]["kind"] for r in report["rows"] if "pinLabel" in r]
    report["ranking"].update(
        shared=labels.count("shared"), ambiguous=labels.count("review")
    )
    if not opts["autoPin"]:
        note = "Automatic pinning was off. No automatic labels were applied by this policy."
    else:
        note = f"Automatic pinning used {NAMES[policy]}. Only Good leaders qualified for exact automatic pins."
    if policy != "strong" and opts.get("workflow") == "odds":
        note += f" {labels.count('shared')} additional leaders passed the confidence threshold but several stereoisomers or tautomers share the structure. They received a planar name without an exact key."
    elif policy != "strong":
        note += f" {labels.count('shared')} additional leaders qualified for a common name after local MS² verification. Only stereochemistry was unresolved. A stereo-unspecified database entry and identical stereo-stripped graphs were required."
    if policy == "review":
        note += f" {labels.count('review')} rival sets qualified for provisional review labels without an exact structure pin."
    report["methods"]["details"].append(
        note
        + " These counts precede protection of manual choices and locks. Grades were unchanged."
    )
