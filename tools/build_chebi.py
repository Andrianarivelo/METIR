"""Reproduce the offline ChEBI index using the pinned EMBL-EBI OBO release.

Run with the path to chebi.obo.gz. Add --crossrefs-only to rebuild the
accession links against the shipped index without regenerating structures.
No web access is needed during a scan.
"""

import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors as desc

DIGEST = "6724a218f7d39ecfaa5f40619f886fd63766f05cd671835f607c5b7ac56bc91f"
OUT = Path(__file__).resolve().parents[1] / "metir/data/chebi.json.gz"
LINKS = OUT.with_name("chebi_hmdb.json.gz")
RELEASE = 258
CHEBI_ID = re.compile(r"^id: CHEBI:(\d+)", re.M)
HMDB_ID = re.compile(r"^xref: hmdb:(HMDB[0-9]{5,9})\b", re.M)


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
    code = CHEBI_ID.search(block)[1]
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


def _blocks(path):
    """Verify the exact public release before using any structure or link."""
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError(
            "Expected chebi.obo.gz from release 258. Review changes before updating."
        )
    with gzip.open(path, "rt", encoding="utf-8") as file:
        block = []
        for line in file:
            if line.startswith("["):
                yield "".join(block)
                block = []
            block.append(line)
        yield "".join(block)


def build(path, crossrefs_only=False):
    """Preserve all explicit accession links for just the indexed ChEBI terms.

    An HMDB accession can be linked to different ChEBI records. Never use an
    accession, synonym or biological label as a proxy for structure identity.
    """
    records, links = [], {}
    if crossrefs_only:
        with gzip.open(OUT, "rt", encoding="utf-8") as file:
            data = json.load(file)
        if data["release"] != RELEASE:
            raise ValueError("ChEBI structure index and OBO releases must match.")
        selected = {row["id"] for row in data["records"]}
    for block in _blocks(path):
        if crossrefs_only:
            term = CHEBI_ID.search(block)
            if not term or term[1] not in selected:
                continue
            code = term[1]
        else:
            item = record(block)
            if not item:
                continue
            records.append(item)
            code = item["id"]
        if accessions := sorted(set(HMDB_ID.findall(block))):
            links[code] = accessions
    if not crossrefs_only:
        records.sort(key=lambda t: (t["mass"], t["id"]))
        content = json.dumps(
            dict(release=RELEASE, records=records),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        OUT.write_bytes(gzip.compress(content.encode(), compresslevel=9, mtime=0))
        print(len(records), "curated records", OUT.stat().st_size, "bytes")
    content = json.dumps(
        dict(release=RELEASE, crossrefs=links), sort_keys=True, separators=(",", ":")
    )
    LINKS.write_bytes(gzip.compress(content.encode(), compresslevel=9, mtime=0))
    print(len(links), "ChEBI terms with HMDB links", LINKS.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--crossrefs-only", action="store_true")
    args = parser.parse_args()
    build(args.path, args.crossrefs_only)
