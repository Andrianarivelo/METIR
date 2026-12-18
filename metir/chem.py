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
    ("L-Tryptophan", "N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O", "Amino acids", "Aromatic amino acid and precursor of kynurenine and serotonin."),
    ("L-Phenylalanine", "N[C@@H](Cc1ccccc1)C(=O)O", "Amino acids", "Essential aromatic amino acid. Diet and feeding state matter."),
    ("L-Tyrosine", "N[C@@H](Cc1ccc(O)cc1)C(=O)O", "Amino acids", "Aromatic amino acid linked to phenylalanine metabolism."),
    ("L-Leucine", "CC(C)C[C@H](N)C(=O)O", "Amino acids", "Branched-chain amino acid. Check isoleucine and other isomers with a standard."),
    ("L-Glutamine", "NC(=O)CC[C@H](N)C(=O)O", "Amino acids", "Nitrogen transport. Check sample handling and degradation."),
    ("L-Carnitine", "C[N+](C)(C)C[C@H](O)CC(=O)[O-]", "Carnitines", "Acyl group transport. Compare free and acylated carnitines."),
    ("Acetyl-L-carnitine", "CC(=O)O[C@H](CC(=O)[O-])C[N+](C)(C)C", "Carnitines", "Short-chain acylcarnitine associated with acetyl group transfer."),
    ("Creatinine", "CN1CC(=O)N=C1N", "Guanidines", "Creatine turnover and renal clearance both influence circulating levels."),
    ("Cholic acid", "C[C@H](CCC(=O)O)[C@H]1CC[C@H]2[C@@H]3[C@H](O)C[C@H]4C[C@@H](O)CC[C@]4(C)[C@H]3C[C@H](O)[C@]12C", "Bile acids", "Primary bile acid. Confirm stereochemistry and check feeding state."),
    ("Palmitic acid", "CCCCCCCCCCCCCCCC(=O)O", "Fatty acids", "Common saturated fatty acid. Also check background in solvents and blanks."),
    ("Oleic acid", r"CCCCCCCC/C=C\\CCCCCCCC(=O)O", "Fatty acids", "Monounsaturated fatty acid. Double bond position needs independent evidence."),
    ("Linoleic acid", r"CCCCC/C=C\\C/C=C\\CCCCCCCC(=O)O", "Fatty acids", "Dietary polyunsaturated fatty acid. Check isomers and oxidation."),
    ("Citric acid", "OC(CC(O)=O)(CC(O)=O)C(O)=O", "Organic acids", "TCA intermediate. Verify whether citrate anticoagulant was used."),
    ("Succinic acid", "OC(=O)CCC(O)=O", "Organic acids", "TCA intermediate. Sample processing can change the measured abundance."),
    ("Hippuric acid", "O=C(O)CNC(=O)c1ccccc1", "Organic acids", "Host–microbial co-metabolite linked to aromatic compound metabolism."),
    ("Uric acid", "O=c1[nH]c(=O)c2[nH]c(=O)[nH]c2[nH]1", "Purines", "Purine breakdown. Rats have uricase, so avoid using human reference ranges."),
    ("Hypoxanthine", "O=c1[nH]cnc2[nH]cnc12", "Purines", "Purine turnover. Delayed plasma separation may influence the signal."),
    ("Caffeine", "Cn1c(=O)c2c(ncn2C)n(C)c1=O", "Xanthines", "Check exposure, diet and blanks before biological interpretation."),
]


def normal(x):
    return re.sub("[^a-z0-9]", "", str(x).lower())


@lru_cache(maxsize=1)
def references():
    data = {}
    for name, smiles, family, note in PANEL:
        mol = Chem.MolFromSmiles(smiles)
        key = Chem.MolToInchiKey(mol)
        data[name] = dict(name=name, smiles=smiles, family=family, context=note, inchikey=key,
                          formula=rdMolDescriptors.CalcMolFormula(mol),
                          mass=rdMolDescriptors.CalcExactMolWt(mol))
    return data


def annotate(candidate):
    """Match identity before name. Never infer rat occurrence from a mass match."""
    key = candidate.get("inchikey", "").upper()
    smiles = candidate.get("smiles", "")
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if mol is not None:
        computed = Chem.MolToInchiKey(mol)
        if key and key[:14] != computed[:14]:
            candidate["warning"] = "SMILES and InChIKey disagree. Check the source."
            return candidate
        if not key:
            candidate["inchikey"] = key = computed
    for ref in references().values():
        matches = key and key[:14] == ref["inchikey"][:14]
        named = normal(candidate.get("name", "")) == normal(ref["name"])
        if matches or (not key and named):
            candidate["family"] = candidate.get("family") or ref["family"]
            candidate["context"] = ref["context"]
            candidate["basis"] = "Connectivity match" if matches else "Name only"
            candidate["plasma"] = ("Check exposure" if ref["name"] == "Caffeine" else
                                   "Plausible · verify" if matches else "Verify identity")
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
    o.padding = .12
    o.useBWAtomPalette()
    o.updateAtomPalette({i: (.78, .85, .96) for i in range(1,119)})
    o.updateAtomPalette({7: (.4,.73,1),8: (1,.48,.56),16:(1,.77,.32)})
    d.DrawMolecule(m)
    d.FinishDrawing()
    return d.GetDrawingText()


def pubchem(key):
    """Explicit, single-key PUG REST request. Never send feature or project data."""
    if not re.fullmatch(r"[A-Z]{14}-[A-Z]{10}-[A-Z]", key):
        raise ValueError("A full InChIKey is required.")
    url = ("https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/inchikey/" + key +
           "/property/IUPACName,InChIKey/JSON")
    with urllib.request.urlopen(url, timeout=12) as res:
        entries = json.load(res)["PropertyTable"]["Properties"]
    for entry in entries:
        if entry["InChIKey"] == key and entry.get("IUPACName"):
            return dict(iupac=entry["IUPACName"], cid=entry["CID"])
    raise ValueError("No exact PubChem match with an IUPAC name.")
