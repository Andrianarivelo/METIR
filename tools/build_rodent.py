"""Reproduce the rodent study index with python tools/build_rodent.py.

The default build fetches pinned public data from EMBL-EBI and NIH. Supply
--from-dir to use an offline folder containing the two MetaboLights study
directories and the original mouse supplement ZIP. See RODENT_NOTICE.txt.
The installed application only reads the resulting index.
"""

import argparse
from collections import defaultdict
from contextlib import closing
import csv
import gzip
import hashlib
from http.client import IncompleteRead
import io
import json
import math
from pathlib import Path
import re
import time
import urllib.error
import urllib.request
from zipfile import ZipFile

from openpyxl import load_workbook
from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors


DATA = Path(__file__).resolve().parents[1] / "metir/data"
OUTPUT = DATA / "rodent.json.gz"
EBI = "https://ftp.ebi.ac.uk/pub/databases/metabolights/studies/public/"
PMC = "https://pmc-oa-opendata.s3.amazonaws.com/PMC6571919.1/"
MOUSE = "metabolites-09-00101-s001.zip"
MOUSE_SHA = "13f75d10c88954ea78189d444340a9f9087bec55b5c00a7836a6d1dd38c13d08"
RAT_SERUM = "MTBLS13869"
RAT_PLASMA = "MTBLS12949"
# Each study has an ISA sample sheet, followed by its negative and positive
# metabolite assignment files. Pin the exact bytes before parsing the tables.
RAT_SHA = {
    RAT_SERUM: (
        "22558f7bdfbaea70df8dbb9204f12385c2796386b0fd61e2cd8042498ad965d1",
        "bcd471d73dc56af11ba7b87b8c8c85849ba7735a4480f6a768526fba8b5e17d6",
        "209b015b7950ceecbc1b689410e3604072880a0fa0e7f5767f93e70d6e4aebaa",
    ),
    RAT_PLASMA: (
        "85087e8b5e82637b540945f360f6290869169c7e5382effd1be65f2bc1702a09",
        "83a24827bd71338c3abd2c2d30dd9737703898ca2f809d0386f23e5f4db692ee",
        "f04613604be854f37ae5895a82b4019459a083c5135867237eed6486199f50c8",
    ),
}
KEY = re.compile(r"[A-Z]{14}-[A-Z]{10}-[A-Z]")
PROTON = 1.007276467
PPM = 5
MIN_POSITIVE = 3
STUDIES = (
    dict(
        species="rat",
        matrix="serum",
        accession=RAT_SERUM,
        source="MetaboLights",
        url=f"https://www.ebi.ac.uk/metabolights/{RAT_SERUM}",
        mapping="reported_key",
        basis="Reported InChIKey, SMILES, formula and ion mass agree. Putative MSI level 2 annotation.",
    ),
    dict(
        species="rat",
        matrix="plasma",
        accession=RAT_PLASMA,
        source="MetaboLights",
        url=f"https://www.ebi.ac.uk/metabolights/{RAT_PLASMA}",
        mapping="accession_mass",
        basis="Indirect link via a unique HMDB accession in the local ChEBI index and matching ion mass. No reported key.",
    ),
    dict(
        species="mouse",
        matrix="plasma",
        accession="ST001154",
        source="Metabolomics Workbench",
        url="https://doi.org/10.3390/metabo9050101",
        mapping="reported_key",
        basis="Reported InChIKey and SMILES agree in the IMPC plasma dataset. Annotation methods vary by assay.",
    ),
)


def _read(directory, base, path, digest):
    """New file revisions require review before they can replace the index."""
    if directory is not None:
        data = (directory / path).read_bytes()
    else:
        for attempt in range(3):
            try:
                with urllib.request.urlopen(base + path, timeout=30) as response:
                    data = response.read(10 * 1024**2)
                break
            except (urllib.error.URLError, TimeoutError, IncompleteRead):
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected revision of {path}. Verify the public source.")
    return data


def _positive(values):
    """Require a positive finite signal in at least three biological samples."""
    n = 0
    for cell in values:
        try:
            v = float(cell)
        except (ValueError, TypeError):
            continue
        if math.isfinite(v) and v > 0:
            n += 1
            if n >= MIN_POSITIVE:
                return True
    return False


def _verified(key, smiles):
    """Reject ambiguous structures and any disagreement, including stereochemistry."""
    if not KEY.fullmatch(key or "") or not smiles or re.search(r"[.*\s]", smiles):
        return None
    mol = Chem.MolFromSmiles(smiles)
    if mol and not Chem.GetFormalCharge(mol) and Chem.MolToInchiKey(mol) == key:
        return mol
    return None


def _mouse(directory):
    """Join S13 to S14 by compound ID and check sample IDs against S15."""
    raw = _read(directory, PMC, MOUSE, MOUSE_SHA)
    with ZipFile(io.BytesIO(raw)) as archive:
        xlsx = archive.read("metabolites-505978-SI/Supplementary Tables.xlsx")
    with closing(
        load_workbook(io.BytesIO(xlsx), read_only=True, data_only=True)
    ) as book:
        samples = book["TableS15_SampleMeta"].iter_rows(min_row=2, values_only=True)
        ids = {f"KOMP_{row[0]}" for row in samples}
        matrix = book["TableS14_DataMat"].values
        header = next(matrix)
        if len(ids) != 220 or len(header) != 221 or set(header[1:]) != ids:
            raise ValueError("Check mouse plasma matrix and sample IDs.")
        observed = {row[0] for row in matrix if _positive(row[1:])}
        records = book["TableS13_DataDict"].iter_rows(min_row=2, values_only=True)
        return {
            row[8]
            for row in records
            if row[3] == "TargetCPD"
            and row[0] in observed
            and _verified(row[8], row[11])
        }


def _accessions():
    """Resolve the plasma study's IDs only when one full structure is possible.

    Resolve accession links in the curated ChEBI 258 subset. Remove every
    ambiguous accession and any structure with potential atom or bond
    stereochemistry, which an ion mass cannot distinguish.
    """
    with gzip.open(DATA / "chebi.json.gz", "rt", encoding="utf-8") as file:
        chebi = json.load(file)
    with gzip.open(DATA / "chebi_hmdb.json.gz", "rt", encoding="utf-8") as file:
        links = json.load(file)
    if chebi["release"] != 258 or links["release"] != 258:
        raise ValueError("Review rodent evidence before changing the ChEBI release.")
    by_id = defaultdict(dict)
    for record in chebi["records"]:
        for acc in links["crossrefs"].get(record["id"], ()):
            by_id[acc][record["key"]] = record
    allowed = {}
    for acc, structures in by_id.items():
        if len(structures) != 1:
            continue
        key, record = next(iter(structures.items()))
        mol = Chem.MolFromSmiles(record["smiles"])
        if mol and not Chem.FindPotentialStereo(mol):
            allowed[acc] = (key, record["mass"])
    return allowed


def _rat_entry(row, polarity, proxies):
    """Check the supplied structure or unique accession against measured m/z."""
    if proxies is None:
        # This pinned assignment table stores full keys with an 'InChI=' prefix.
        key = row["inchi"].removeprefix("InChI=")
        adduct = "[M+H]+" if polarity == 1 else "[M-H]-"
        if row["reliability"] != "MSI:2" or row["modifications"] != adduct:
            return None
        mol = _verified(key, row["smiles"])
        if not mol or rdMolDescriptors.CalcMolFormula(mol) != row["chemical_formula"]:
            return None
        mass = rdMolDescriptors.CalcExactMolWt(mol)
    else:
        # The plasma study did not report a key or adduct. Use [M+H]+ or
        # [M-H]- as a consistency filter only, and keep the result indirect.
        candidate = proxies.get(row["database_identifier"])
        if not candidate:
            return None
        key, mass = candidate
    theory = mass + polarity * PROTON
    measured = float(row["mass_to_charge"])
    return key if abs(measured - theory) <= theory * PPM * 1e-6 else None


def _rat(directory, accession):
    """Join positive and negative LC-MS rows to biological specimens only."""
    digests = RAT_SHA[accession]

    def rows(name, digest):
        data = _read(directory, EBI, f"{accession}/{name}", digest)
        return csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter="\t")

    serum = accession == RAT_SERUM
    samples = rows(f"s_{accession}.txt", digests[0])
    names = {
        row["Sample Name"] + ("_AUC" if serum else "")
        for row in samples
        if row["Characteristics[Organism]"]
        == ("Rattus norvegicus" if serum else "Rattus norvegicus domestica")
        and row["Characteristics[Organism part]"]
        == ("blood serum" if serum else "plasma")
        and row["Characteristics[Sample type]"]
        == ("experimental sample" if serum else "")
    }
    if len(names) != (10 if serum else 24):
        raise ValueError(f"Verify specimens in {accession}.")
    proxies = None if serum else _accessions()
    keys = set()
    for polarity, mode, digest in (
        (-1, "negative", digests[1]),
        (1, "positive", digests[2]),
    ):
        file = (
            f"m_{accession}_LC-MS_{mode}_reverse-phase_metabolite_profiling_v2_maf.tsv"
        )
        for row in rows(file, digest):
            if _positive(row[name] for name in names):
                if key := _rat_entry(row, polarity, proxies):
                    keys.add(key)
    return keys


def build(directory=None):
    """Keep only full keys and study references. Never package sample values."""
    records = defaultdict(list)
    with rdBase.BlockLogs():
        for i, study in enumerate(STUDIES):
            accession = study["accession"]
            keys = (
                _rat(directory, accession)
                if accession in RAT_SHA
                else _mouse(directory)
            )
            if not keys:
                raise ValueError(
                    f"Empty study {accession}. Check the annotation tables."
                )
            for key in keys:
                records[key].append(i)
            print(accession, len(keys), "unique structures")
    data = json.dumps(
        dict(version=1, studies=STUDIES, records=records),
        sort_keys=True,
        separators=(",", ":"),
    )
    OUTPUT.write_bytes(gzip.compress(data.encode(), compresslevel=9, mtime=0))
    print(len(records), "distinct full keys", OUTPUT.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-dir", type=Path)
    build(parser.parse_args().from_dir)
