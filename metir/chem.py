"""Small, transparent review aid. A common name alone is weak evidence."""

import json
import re
import urllib.request
from functools import lru_cache

from rdkit import Chem
from rdkit.Chem import rdMolDescriptors, rdDepictor
from rdkit.Chem.Draw import rdMolDraw2D

# Common name, SMILES, chemical family, biological context.
PANEL = [
    (
        "L-Tryptophan",
        "N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O",
        "Amino acids",
        "Aromatic amino acid and precursor of kynurenine and serotonin.",
    ),
    (
        "L-Phenylalanine",
        "N[C@@H](Cc1ccccc1)C(=O)O",
        "Amino acids",
        "Essential aromatic amino acid. Diet and feeding state matter.",
    ),
    (
        "L-Tyrosine",
        "N[C@@H](Cc1ccc(O)cc1)C(=O)O",
        "Amino acids",
        "Aromatic amino acid linked to phenylalanine metabolism.",
    ),
    (
        "L-Leucine",
        "CC(C)C[C@H](N)C(=O)O",
        "Amino acids",
        "Branched-chain amino acid. Check isoleucine and other isomers with a standard.",
    ),
    (
        "L-Glutamine",
        "NC(=O)CC[C@H](N)C(=O)O",
        "Amino acids",
        "Nitrogen transport. Check sample handling and degradation.",
    ),
    (
        "L-Carnitine",
        "C[N+](C)(C)C[C@H](O)CC(=O)[O-]",
        "Carnitines",
        "Acyl group transport. Compare free and acylated carnitines.",
    ),
    (
        "Acetyl-L-carnitine",
        "CC(=O)O[C@H](CC(=O)[O-])C[N+](C)(C)C",
        "Carnitines",
        "Short-chain acylcarnitine associated with acetyl group transfer.",
    ),
    (
        "Creatinine",
        "CN1CC(=O)N=C1N",
        "Guanidines",
        "Creatine turnover and renal clearance both influence circulating levels.",
    ),
    (
        "Cholic acid",
        "[H][C@@]12C[C@H](O)CC[C@]1(C)[C@@]1([H])C[C@H](O)[C@@]3(C)[C@@]([H])(CC[C@]3([H])[C@H](C)CCC(=O)O)[C@]1([H])[C@H](O)C2",
        "Bile acids",
        "Primary bile acid. Confirm stereochemistry and check feeding state.",
    ),
    (
        "Palmitic acid",
        "CCCCCCCCCCCCCCCC(=O)O",
        "Fatty acids",
        "Common saturated fatty acid. Also check background in solvents and blanks.",
    ),
    (
        "Oleic acid",
        r"CCCCCCCC/C=C\\CCCCCCCC(=O)O",
        "Fatty acids",
        "Monounsaturated fatty acid. Double bond position needs independent evidence.",
    ),
    (
        "Linoleic acid",
        r"CCCCC/C=C\\C/C=C\\CCCCCCCC(=O)O",
        "Fatty acids",
        "Dietary polyunsaturated fatty acid. Check isomers and oxidation.",
    ),
    (
        "Citric acid",
        "OC(CC(O)=O)(CC(O)=O)C(O)=O",
        "Organic acids",
        "TCA intermediate. Verify whether citrate anticoagulant was used.",
    ),
    (
        "Succinic acid",
        "OC(=O)CCC(O)=O",
        "Organic acids",
        "TCA intermediate. Sample processing can change the measured abundance.",
    ),
    (
        "Hippuric acid",
        "O=C(O)CNC(=O)c1ccccc1",
        "Organic acids",
        "Host–microbial co-metabolite linked to aromatic compound metabolism.",
    ),
    (
        "Uric acid",
        "O=c1[nH]c(=O)c2[nH]c(=O)[nH]c2[nH]1",
        "Purines",
        "Purine breakdown. Rats have uricase, so avoid using human reference ranges.",
    ),
    (
        "Hypoxanthine",
        "O=c1[nH]cnc2[nH]cnc12",
        "Purines",
        "Purine turnover. Delayed plasma separation may influence the signal.",
    ),
    (
        "Caffeine",
        "Cn1c(=O)c2c(ncn2C)n(C)c1=O",
        "Xanthines",
        "Check exposure, diet and blanks before biological interpretation.",
    ),
]


def normal(x):
    return re.sub("[^a-z0-9]", "", str(x).lower())


@lru_cache(maxsize=1)
def references():
    data = {}
    for name, smiles, family, note in PANEL:
        mol = Chem.MolFromSmiles(smiles)
        key = Chem.MolToInchiKey(mol)
        data[name] = dict(
            name=name,
            smiles=smiles,
            family=family,
            context=note,
            inchikey=key,
            formula=rdMolDescriptors.CalcMolFormula(mol),
            mass=rdMolDescriptors.CalcExactMolWt(mol),
        )
    return data


def annotate(candidate):
    """Match identity before name. Never infer rat occurrence from a mass match."""
    key = candidate.get("inchikey", "").upper()
    smiles = candidate.get("smiles", "")
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if mol is not None:
        computed = Chem.MolToInchiKey(mol)
        # Compare the neutral structure with the reported neutral formula. Never
        # reconstruct a precursor mass from a charged structure or assumed adduct.
        if not Chem.GetFormalCharge(mol) and candidate.get("formula"):
            if rdMolDescriptors.CalcMolFormula(mol) != candidate["formula"]:
                candidate["warning"] = (
                    "SMILES and reported formula differ. Check salts and charge."
                )
        if key and len(key) == 27 and key != computed and key[:14] == computed[:14]:
            candidate["warning"] = (
                "Connectivity matches but stereochemistry or protonation differs."
            )

        if key and key[:14] != computed[:14]:
            candidate["warning"] = "SMILES and InChIKey disagree. Check the source."
            return candidate
        if not key:
            candidate["inchikey"] = key = computed
    for ref in references().values():
        matches = key and key[:14] == ref["inchikey"][:14]
        named = normal(candidate.get("name", "")) == normal(ref["name"])
        if matches or (not key and named):
            # A connectivity-only match cannot distinguish enantiomers. Do not
            # transfer a stereospecific physiological label across structures.
            if matches and key != ref["inchikey"]:
                candidate["family"] = candidate.get("family") or ref["family"]
                candidate["basis"] = "Connectivity only"
                candidate["plasma"] = "Check stereochemistry"
                candidate["context"] = (
                    "Related connectivity. Check stereochemistry and ionization independently."
                )
                break
            candidate["family"] = candidate.get("family") or ref["family"]
            candidate["context"] = ref["context"]
            candidate["basis"] = "Full key match" if matches else "Name only"
            candidate["plasma"] = (
                "Check exposure"
                if ref["name"] == "Caffeine"
                else "Plausible · verify"
                if matches
                else "Verify identity"
            )
            break
    return candidate


@lru_cache(maxsize=512)
def drawing(smiles):
    if not smiles or len(smiles) > 1600:
        return ""
    m = Chem.MolFromSmiles(smiles)
    if m is None or m.GetNumAtoms() > 200:
        return ""
    rdDepictor.Compute2DCoords(m)
    d = rdMolDraw2D.MolDraw2DSVG(500, 198)
    o = d.drawOptions()
    o.clearBackground = False
    o.bondLineWidth = 3.2
    o.padding = 0.12
    o.useBWAtomPalette()
    o.updateAtomPalette({i: (0.78, 0.85, 0.96) for i in range(1, 119)})
    o.updateAtomPalette({7: (0.4, 0.73, 1), 8: (1, 0.48, 0.56), 16: (1, 0.77, 0.32)})
    d.DrawMolecule(m)
    d.FinishDrawing()
    return d.GetDrawingText()


def pubchem(key):
    """Explicit, single-key PUG REST request. Never send feature or project data."""
    if not re.fullmatch(r"[A-Z]{14}-[A-Z]{10}-[A-Z]", key):
        raise ValueError("A full InChIKey is required.")
    url = (
        "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/inchikey/"
        + key
        + "/property/IUPACName,InChIKey/JSON"
    )
    with urllib.request.urlopen(url, timeout=12) as res:
        entries = json.load(res)["PropertyTable"]["Properties"]
    for entry in entries:
        if entry["InChIKey"] == key and entry.get("IUPACName"):
            return dict(iupac=entry["IUPACName"], cid=entry["CID"])
    raise ValueError("No exact PubChem match with an IUPAC name.")


def npclassifier(smiles):
    from urllib.parse import urlencode

    if not smiles or len(smiles) > 1500 or not Chem.MolFromSmiles(smiles):
        raise ValueError("A valid structure SMILES is required.")
    url = "https://npclassifier.gnps2.org/classify?" + urlencode({"smiles": smiles})
    with urllib.request.urlopen(
        urllib.request.Request(
            url, headers={"User-Agent": "METIR-Studio/0.1 (metabolomics desktop)"}
        ),
        timeout=18,
    ) as res:
        data = json.load(res)
    prediction = {
        name: data[name + "_results"] for name in ("pathway", "superclass", "class")
    }
    # A model prediction never overrides elementary connectivity checks.
    mol = Chem.MolFromSmiles(smiles)
    names = " ".join(prediction["class"]).lower()
    warnings = []
    if "unsaturated" in names and not mol.HasSubstructMatch(
        Chem.MolFromSmarts("[#6]=[#6]")
    ):
        warnings.append(
            "Unsaturated class predicted without a carbon–carbon double bond."
        )
    if "branched" in names and not any(
        sum(b.GetAtomicNum() == 6 for b in a.GetNeighbors()) >= 3
        for a in mol.GetAtoms()
    ):
        warnings.append("Branched class predicted without a carbon branch.")
    prediction["alert"] = " ".join(warnings)
    return prediction


def search(query):
    from urllib.parse import quote
    from urllib.error import HTTPError

    query = query.strip()
    if not 1 <= len(query) <= 180:
        raise ValueError(
            "Use a short name, formula, CID, KEGG compound ID or InChIKey."
        )
    if re.fullmatch(r"C\d{5}", query):
        with urllib.request.urlopen(
            "https://rest.kegg.jp/get/" + query, timeout=12
        ) as res:
            entry = res.read().decode()
        return dict(kegg=entry[:6000])
    kind = (
        "cid"
        if query.isdigit()
        else "inchikey"
        if re.fullmatch("[A-Z]{14}-[A-Z]{10}-[A-Z]", query)
        else "fastformula"
        if re.fullmatch("([A-Z][a-z]?[0-9]*){2,}", query)
        else "name"
    )
    path = (
        "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/"
        + kind
        + "/"
        + quote(query, safe="")
    )
    if kind == "fastformula":
        with urllib.request.urlopen(
            path + "/cids/JSON?MaxRecords=10", timeout=14
        ) as res:
            cids = json.load(res)["IdentifierList"]["CID"][:10]
        path = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/" + ",".join(
            map(str, cids)
        )
    try:
        with urllib.request.urlopen(
            path + "/property/Title,IUPACName,InChIKey,MolecularFormula,ExactMass/JSON",
            timeout=14,
        ) as res:
            return dict(results=json.load(res)["PropertyTable"]["Properties"][:10])
    except HTTPError as exc:
        if exc.code == 404:
            raise ValueError("No PubChem match. Try a synonym or identifier.") from exc
        raise
