"""Reproduce the offline ChEBI index using the pinned EMBL-EBI OBO release.

Run with the path to chebi.obo.gz. No web access is needed during a scan.
The compressed JSON contains only the fields used for search and review.
"""

import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors as desc

DIGEST = "6724a218f7d39ecfaa5f40619f886fd63766f05cd671835f607c5b7ac56bc91f"
OUT = Path(__file__).resolve().parents[1] / "metir/data/chebi.json.gz"


def record(block):
    """Keep individual, curated neutral structures, avoiding salts and polymers."""
    if "\nsubset: 3:STAR\n" not in block or "is_obsolete: true" in block:
        return
    props = dict(re.findall(r'^property_value: chemrof:(\w+) "([^"]+)"', block, re.M))
    mass = float(props.get("monoisotopic_mass", 0))
    key = props.get("inchi_key_string", "")
    formula = props.get("generalized_empirical_formula", "")
    smiles = props.get("smiles_string", "")
    if (
        props.get("charge") != "0"
        or not 40 <= mass <= 1800
        or not smiles
        or "." in smiles
        or "*" in smiles
        or not re.fullmatch(r"[A-Z]{14}-[A-Z]{10}-[A-Z]", key)
        or not re.fullmatch(r"C\d*(?:H|N|O|P|S|F|Cl|Br|I|Si|Se|B|C|\d)*", formula)
        or re.search(r"\[\d", smiles)
    ):
        return
    # OBO exports can lose [nH] or stereochemistry. Only ship a drawing
    # if RDKit recovers the source formula, full key and exact mass.
    with rdBase.BlockLogs():
        for parse, value in (
            (Chem.MolFromSmiles, smiles),
            (Chem.MolFromInchi, props.get("inchi_string", "")),
        ):
            if not value:
                continue
            mol = parse(value)
            if (
                mol
                and not Chem.GetFormalCharge(mol)
                and desc.CalcMolFormula(mol) == formula
                and abs(desc.CalcExactMolWt(mol) - mass) < 0.00002
                and Chem.MolToInchiKey(mol) == key
            ):
                smiles = Chem.MolToSmiles(mol)
                mass = round(desc.CalcExactMolWt(mol), 8)
                break
        else:
            return
    code = re.search(r"^id: CHEBI:(\d+)", block, re.M)[1]
    name = re.search(r"^name: (.*)", block, re.M)[1]
    kegg = re.search(r"^xref: kegg.compound:(C\d+)", block, re.M)
    synonyms = re.findall(r'^synonym: "([^"]{2,48})" (?:EXACT|RELATED) \[', block, re.M)
    aliases = sorted(
        {s for s in synonyms if s.lower() != name.lower()}, key=lambda s: (len(s), s)
    )[:5]
    parents = re.findall(r"^is_a: CHEBI:\d+ ! (.+)", block, re.M)
    roles = re.findall(
        r"^relationship: RO:0000087 CHEBI:\d+ ! has role (.+metabolite)$", block, re.M
    )
    return dict(
        id=code,
        name=name,
        formula=formula,
        mass=mass,
        key=key,
        smiles=smiles,
        aliases=aliases,
        parents=parents[:4],
        roles=roles[:8],
        kegg=kegg[1] if kegg else "",
    )


def build(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError(
            "Expected chebi.obo.gz from release 258. Review changes before updating."
        )
    records = []
    with gzip.open(path, "rt", encoding="utf-8") as file:
        block = []
        for line in file:
            if line.startswith("["):
                if item := record("".join(block)):
                    records.append(item)
                block = []
            block.append(line)
        if item := record("".join(block)):
            records.append(item)
    records.sort(key=lambda t: (t["mass"], t["id"]))
    content = json.dumps(
        dict(release=258, records=records), ensure_ascii=False, separators=(",", ":")
    )
    OUT.write_bytes(gzip.compress(content.encode(), compresslevel=9, mtime=0))
    print(len(records), "curated records", OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
