"""Open-world odds: one calibrated answer per ion, with "none of these" allowed.

The other workflows add points. This one asks how often a leader with this exact
pattern of evidence was right on thousands of public spectra whose answers are
known. In two thirds of the training lists the true structure was absent, so the
model also learned what a convincing wrong answer looks like.

1. Compare the measured fragments with every reference spectrum of a candidate.
2. Cut each candidate with virtual scissors, also when it has no reference.
3. Turn both into odds. All candidates and "none of these" share 100%.
4. Report the chance that the leader is right. Pin it only above the threshold.

A confidence describes connectivity on spectra similar to the public ones. It
never resolves stereochemistry and it does not replace an authentic standard.
"""

from collections import OrderedDict
from functools import lru_cache
from itertools import chain
import math
from pathlib import Path

import numpy as np
from rdkit import Chem, DataStructs, rdBase
from rdkit.Chem import rdFingerprintGenerator, rdMolHash
from scipy.optimize import nnls

from . import reference
from .scissors import Formulas, Scissors, ion_formula

LABEL = "Open-world odds"
VERSION = "1.1"
DATA = Path(__file__).with_name("data") / "open_world.npz"
FORMS = {
    mode: [*forms, next(iter(forms)).replace("[M", "[2M")]
    for mode, forms in reference.ADDUCTS.items()
}
EVIDENCE = dict(quantified=4, detected=3, expected=2, predicted=1)
CLOSE = 0.45


# --- Spectra --------------------------------------------------------------------
def _ranges(start, count):
    """Concatenate start[i] .. start[i] + count[i] without a Python loop."""
    ends = np.cumsum(count)
    return np.arange(ends[-1] if len(ends) else 0) + np.repeat(
        start - (ends - count), count
    )


def _strongest(owner, weight, limit):
    """Keep at most `limit` peaks per spectrum, the earliest on ties."""
    order = np.lexsort((-weight, owner))
    count = np.bincount(owner)
    place = np.empty(len(owner), int)
    place[order] = np.arange(len(owner)) - np.repeat(np.cumsum(count) - count, count)
    return place < limit


def clean(owner, mz, weight, precursor):
    """Merge split centroids and drop the precursor region, for many spectra."""
    ok = np.isfinite(mz) & np.isfinite(weight) & (mz > 0) & (weight > 0)
    ok &= mz < precursor[owner] - 1.6
    owner, mz, weight = owner[ok], mz[ok], weight[ok]
    if not len(owner):
        return owner, mz, weight
    order = np.lexsort((mz, owner))
    owner, mz, weight = owner[order], mz[order], weight[order]
    apart = np.diff(mz) > np.maximum(0.003, 8e-6 * mz[1:])
    group = np.r_[0, np.cumsum(apart | (owner[1:] != owner[:-1]))]
    total = np.bincount(group, weight)
    mz = np.bincount(group, mz * weight) / total
    owner = owner[np.r_[0, np.flatnonzero(np.diff(group)) + 1]]
    top = np.zeros(len(precursor))
    np.maximum.at(top, owner, total)
    ok = total >= 0.002 * top[owner]
    owner, mz, weight = owner[ok], mz[ok], total[ok] / top[owner[ok]]
    ok = _strongest(owner, weight, 100)
    return owner[ok], mz[ok], weight[ok]


def focus(owner, mz, weight):
    """Peaks used for comparison: at least 1% of the base peak, at most 60."""
    ok = weight >= 0.01
    owner, mz, weight = owner[ok], mz[ok], weight[ok]
    ok = _strongest(owner, weight, 60) if len(owner) else ok[:0]
    return owner[ok], mz[ok], weight[ok]


def _entropy_weights(owner, weight, size):
    """Soften spectra with little information, as in entropy similarity."""
    total = np.bincount(owner, weight, size)
    p = weight / total[owner]
    entropy = np.bincount(owner, -p * np.log(p), size)
    soft = np.where(entropy < 3, 0.25 + 0.25 * entropy, 1.0)
    p = p ** soft[owner]
    return p / np.bincount(owner, p, size)[owner], entropy


def _xlogx(x):
    return x * np.log2(np.maximum(x, 1e-30))


class References:
    """Reference spectra of one polarity in flat arrays, grouped by structure."""

    def __init__(self, dbs, mode, study=()):
        """Index the libraries `dbs` and measured references from the study."""
        rows = []
        for db in dbs:
            columns = {row[1] for row in db.execute("PRAGMA table_info(spectra)")}
            origin = "origin" if "origin" in columns else "'GNPS'"
            rows.append(
                db.execute(
                    f"SELECT id,adduct,key,precursor,{origin},peaks FROM spectra WHERE mode=?",
                    (mode,),
                )
            )
        self.damaged = 0
        meta, parts, size = [], [], 0
        blobs, owners = [], []
        forms = {form: i for i, form in enumerate(FORMS[mode])}

        def flush():
            if not blobs:
                return
            peaks = np.frombuffer(b"".join(blobs), "<f8").reshape(-1, 2)
            count = np.array([len(b) // 16 for b in blobs])
            base = owners[0]
            precursor = np.array([m[3] for m in meta[base : base + len(blobs)]])
            o, m, w = clean(
                np.repeat(np.arange(len(blobs)), count),
                peaks[:, 0],
                peaks[:, 1],
                precursor,
            )
            o, m, w = focus(o, m, w)
            p, entropy = _entropy_weights(o, w, len(blobs))
            q = np.sqrt(w / np.bincount(o, w, len(blobs))[o]) if len(o) else w
            parts.append((o + base, m, p.astype("f4"), q.astype("f4"), entropy))
            blobs.clear()
            owners.clear()

        for accession, adduct, key, precursor, source, peaks in chain(*rows, study):
            if adduct not in forms:
                continue
            # One damaged record must not stop a run of thousands of ions.
            if (
                not isinstance(key, str)
                or len(key) < 14
                or not isinstance(precursor, (int, float))
                or not 0 < precursor < math.inf
                or not isinstance(peaks, bytes)
                or not peaks
                or len(peaks) % 16
            ):
                self.damaged += 1
                continue
            meta.append((accession, forms[adduct], key[:14], precursor, source))
            owners.append(size)
            blobs.append(peaks)
            size += 1
            if len(blobs) == 40_000:
                flush()
        flush()
        self.id = np.array([m[0] for m in meta], object)
        self.form = np.array([m[1] for m in meta], int)
        self.origin = np.array([m[4] or "GNPS" for m in meta], object)
        names = sorted({m[2] for m in meta})
        self.structure = {name: i for i, name in enumerate(names)}
        self.conn = np.array([self.structure[m[2]] for m in meta], int)
        self.precursor = np.array([m[3] for m in meta], float)
        owner, self.mz, self.p, self.q = (
            np.concatenate([x[i] for x in parts]) if parts else np.zeros(0)
            for i in range(4)
        )
        owner = owner.astype(int)
        self.entropy = np.concatenate([x[4] for x in parts] or [np.zeros(0)])
        self.count = np.bincount(owner, minlength=size)
        self.start = np.cumsum(self.count) - self.count
        order = np.lexsort((self.precursor, self.conn))
        order = order[self.count[order] > 0]
        self.order = order
        self.first = np.searchsorted(self.conn[order], np.arange(len(names) + 1))
        self._commonness(owner)

    def _commonness(self, owner):
        """How many structures share a fragment mass? Rare matches mean more."""
        bins = np.rint(self.mz * 100).astype(np.int64)
        pairs = np.unique((self.conn[owner].astype(np.int64) << 20) | bins)
        self.common = np.bincount(pairs & ((1 << 20) - 1), minlength=200_000)
        used = self.count > 0
        whole = np.rint(self.precursor[used]).astype(np.int64)
        pairs = np.unique((self.conn[used].astype(np.int64) << 20) | whole)
        heavier = np.bincount(pairs & ((1 << 20) - 1), minlength=2001)[:2001]
        self.heavier = np.cumsum(heavier[::-1])[::-1]

    def surprise(self, mz):
        b = np.clip(np.rint(mz * 100).astype(int), 1, len(self.common) - 2)
        seen = np.maximum.reduce([self.common[b + k] for k in (-1, 0, 1)])
        pool = self.heavier[np.minimum(mz.astype(int), 2000)]
        return -np.log((seen + 1) / (pool + 20))

    def of(self, conn):
        i = self.structure.get(conn)
        if i is None:
            return self.order[:0]
        return self.order[self.first[i] : self.first[i + 1]]


def similarities(refs, rows, mz, weight, surprise):
    """Every spectral clue between one query and many references, in one pass."""
    p, entropy = _entropy_weights(np.zeros(len(mz), int), weight, 1)
    q = np.sqrt(weight / weight.sum())
    count = refs.count[rows]
    owner = np.repeat(np.arange(len(rows)), count)
    peak = _ranges(refs.start[rows], count)
    x = refs.mz[peak]
    j = np.searchsorted(mz, x)
    below, above = np.maximum(j - 1, 0), np.minimum(j, len(mz) - 1)
    near = np.where(np.abs(mz[below] - x) <= np.abs(mz[above] - x), below, above)
    off = x - mz[near]
    ok = np.abs(off) <= np.maximum(0.01, 15e-6 * x)
    owner, peak, near, off = owner[ok], peak[ok], near[ok], off[ok] / x[ok] * 1e6
    # One reference peak per query peak: keep the strongest.
    order = np.lexsort((-refs.q[peak], owner * len(mz) + near))
    word = (owner * len(mz) + near)[order]
    order = order[np.r_[True, word[1:] != word[:-1]]] if len(order) else order
    owner, peak, near, off = owner[order], peak[order], near[order], off[order]
    n = len(rows)
    a, b = p[near] / 2, refs.p[peak] / 2
    qa, qb = q[near], refs.q[peak]
    cosine = np.bincount(owner, qa * qb, n)
    mine = np.bincount(owner, qa * qa, n)
    theirs = np.bincount(owner, qb * qb, n)
    return dict(
        ent=np.bincount(owner, _xlogx(a + b) - _xlogx(a) - _xlogx(b), n),
        cos=cosine,
        cnt=np.bincount(owner, minlength=n),
        eq=mine,
        el=theirs,
        rev=cosine / np.sqrt(np.maximum(theirs, 1e-9) * np.maximum(mine, 1e-9)),
        dppm=np.bincount(owner, np.abs(off) * qa * qb, n) / np.maximum(cosine, 1e-9),
        sur=np.bincount(owner, surprise[near] * np.minimum(qa, qb), n),
        pairs=(owner, near, peak),
    )


# --- Structures --------------------------------------------------------------------
@lru_cache(maxsize=1)
def _fingerprints():
    return rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)


def _bits(words):
    """Fingerprints as zeros and ones. Sums of products then count shared bits."""
    return np.unpackbits(words.view(np.uint8), axis=1).astype("f4")


@lru_cache(maxsize=60_000)
def _substance(smiles):
    """Identity without heteroatom tautomers, and a fingerprint for look-alikes."""
    with rdBase.BlockLogs():
        mol = Chem.MolFromSmiles(smiles or "")
        if mol is None:
            return smiles or "", np.zeros(32, np.uint64)
        bits = _fingerprints().GetFingerprint(mol)
        Chem.RemoveStereochemistry(mol)
        name = rdMolHash.MolHash(mol, rdMolHash.HashFunction.HetAtomTautomer)
    return name, np.frombuffer(DataStructs.BitVectToBinaryText(bits), "<u8")


# --- Learned model ------------------------------------------------------------------
class Trees:
    """Boosted decision trees as plain arrays."""

    def __init__(self, data, name):
        self.__dict__.update(
            {k[len(name) + 1 :]: data[k] for k in data.files if k.startswith(name + "_")}
        )

    def __call__(self, x):
        at = np.tile(self.roots, (len(x), 1))
        row = np.arange(len(x))[:, None]
        while True:
            leaf = self.leaf[at]
            if leaf.all():
                break
            value = x[row, self.feature[at]]
            left = np.where(
                np.isnan(value), self.missing_left[at], value <= self.threshold[at]
            )
            at = np.where(leaf, at, np.where(left, self.left[at], self.right[at]))
        return 1 / (1 + np.exp(-(self.base[0] + self.value[at].sum(1))))


@lru_cache(maxsize=1)
def model():
    """Load the scissors networks and both stages of the judge once."""
    try:
        return _load()
    except Exception as exc:  # A damaged archive can fail in many ways.
        raise ValueError(
            "The Open-world odds weights are missing or damaged. Reinstall METIR."
        ) from exc


def _load():
    with np.load(DATA, allow_pickle=False) as data:
        nets = []
        while f"n{len(nets)}_e0" in data.files:
            tag = f"n{len(nets)}_"
            net = {k[len(tag) :]: data[k] for k in data.files if k.startswith(tag)}
            nets.append(
                {
                    k: (v * net[k + "_s"]).astype("f4") if k + "_s" in net else v
                    for k, v in net.items()
                    if not k.endswith("_s")
                }
            )
        columns = [str(c) for c in data["columns"]]
        return nets, Trees(data, "one"), Trees(data, "two"), columns


FIRST = 41  # clues of the first stage; the second stage adds comparisons
SPECTRAL = "ent cos cnt eq el rev dppm sur".split()


class Judge:
    """Rank the candidates of one ion and say how likely the leader is right."""

    def __init__(self, mode, dbs=(), study=()):
        self.mode = mode
        self.sign = 1 if mode == "POS" else -1
        nets, self.one, self.two, self.columns = model()
        self.scissors = Scissors(nets)
        study = list(study)
        self.refs = References(dbs, mode, study) if dbs or study else None
        self.formulas = OrderedDict()

    def spectrum(self, peaks, precursor):
        """Same cleaning as the reference library. None without usable fragments."""
        peaks = np.asarray(peaks, float).reshape(-1, 2)
        zero = np.zeros(len(peaks), int)
        _, mz, weight = clean(zero, peaks[:, 0], peaks[:, 1], np.array([precursor]))
        return (mz, weight) if len(mz) else None

    def _formula(self, formula, form):
        token = formula, form
        if token not in self.formulas:
            ion = ion_formula(formula, form)
            self.formulas[token] = None if ion is None else Formulas(ion)
            while len(self.formulas) > 24:
                self.formulas.popitem(last=False)
        return self.formulas[token]

    def _library(self, rows, mz, weight, surprise, skip=None):
        """Best and replicate agreement with each candidate's own references."""
        n = len(rows)
        out = {k: np.full(n, np.nan) for k in SPECTRAL}
        for k in ("ent3", "mix", "xent", "xcnt", "nref", "ngrp", "refS", "refn"):
            out[k] = np.full(n, np.nan)
        hits = [None] * n
        if self.refs is None:
            return out, hits
        refs, ids, own, other = self.refs, [], [], []
        for i, row in enumerate(rows):
            r = refs.of(row["conn"])
            if skip is not None:
                r = r[~skip(refs, r)]
            same = refs.form[r] == row["index"]
            for part, cross in ((r[same], False), (r[~same][:24], True)):
                ids.append(part)
                own.append(np.full(len(part), i))
                other.append(np.full(len(part), cross))
        ids, own, other = map(np.concatenate, (ids, own, other))
        if not len(ids):
            return out, hits
        z = similarities(refs, ids, mz, weight, surprise)
        r_, near, peak = z["pairs"]
        order = np.lexsort((-(0.5 * z["ent"] + 0.5 * z["cos"]), other, own))
        cross = order[other[order]]
        if len(cross):
            first = np.r_[True, own[cross][1:] != own[cross][:-1]]
            out["xent"][own[cross][first]] = z["ent"][cross[first]]
            out["xcnt"][own[cross][first]] = z["cnt"][cross[first]]
        direct = order[~other[order]]
        if not len(direct):
            return out, hits
        k = own[direct]
        first = np.flatnonzero(np.r_[True, k[1:] != k[:-1]])
        for name in SPECTRAL:
            out[name][k[first]] = z[name][direct[first]]
        out["refS"][k[first]] = refs.entropy[ids[direct[first]]]
        out["refn"][k[first]] = refs.count[ids[direct[first]]]
        out["nref"][:] = np.bincount(k, minlength=n)
        root = np.sqrt(weight / weight.sum())
        for lo, hi in zip(first, np.r_[first[1:], len(direct)]):
            i, group = k[lo], direct[lo:hi]
            out["ent3"][i] = z["ent"][group[:3]].mean()
            out["ngrp"][i] = len(set(refs.origin[ids[group]]))
            out["mix"][i] = z["cos"][group[0]]
            best = group[0]
            hits[i] = dict(
                id=str(refs.id[ids[best]]),
                similarity=float(z["ent"][best]),
                matched=int(z["cnt"][best]),
                explained=float(z["eq"][best]),
                references=int(hi - lo),
            )
            if hi - lo < 2:
                continue
            # A blend of this structure's own spectra stands for any collision
            # energy in between. Unmatched reference peaks still cost.
            group = group[:8]
            place = np.full(len(ids), -1)
            place[group] = np.arange(len(group))
            use = place[r_] >= 0
            system = np.zeros((len(mz) + len(group), len(group)))
            system[near[use], place[r_[use]]] = refs.q[peak[use]]
            system[len(mz) + np.arange(len(group)), np.arange(len(group))] = np.sqrt(
                np.maximum(0, 1 - z["el"][group])
            )
            target = np.r_[root, np.zeros(len(group))]
            blend = system @ nnls(system, target)[0]
            out["mix"][i] = blend @ target / max(np.linalg.norm(blend), 1e-9)
        return out, hits

    def _cuts(self, rows, groups, mz, weight, out):
        """Formula and scissors clues, compared inside one formula and ion form."""
        n = len(rows)
        for k in ("expl", "fppm", "raw", "cs_np"):
            out[k] = np.full(n, np.nan)
        cuts = [None] * n
        keep = weight >= 0.005
        fine_mz, fine = mz[keep], weight[keep]
        _, seen_mz, seen = focus(np.zeros(len(mz), int), mz, weight)
        root = np.sqrt(seen)
        for (formula, form), members in groups.items():
            table = self._formula(formula, form)
            if table is None:
                continue
            _, error = table.explain(seen_mz, self.sign)
            ok = ~np.isnan(error)
            out["expl"][members] = root[ok].sum() / root.sum()
            if ok.any():
                out["fppm"][members] = np.abs(error[ok]).mean()
            found, error = table.explain(fine_mz, self.sign)
            ok = np.flatnonzero(~np.isnan(error))
            ok = np.sort(ok[np.argsort(-fine[ok], kind="stable")[:50]])
            if not len(ok):
                continue
            power = fine[ok].astype("f4")
            score, best = self.scissors.compare(
                [rows[i]["smiles"] for i in members],
                table.ion,
                found[ok],
                power,
                error[ok].astype("f4"),
                self.mode == "NEG",
            )
            out["raw"][members] = score
            out["cs_np"][members] = len(ok)
            for i, table_ in zip(members, best):
                made = table_[:, 0] < 90
                cuts[i] = dict(
                    peaks=int(made.sum()),
                    explained=float(power[made].sum() / weight.sum()),
                    simple=int((table_[:, 0] <= 2.0).sum()),
                )
        return cuts

    def _twins(self, rows, groups, out):
        """Look-alikes of one formula that nobody has measured yet."""
        n = len(rows)
        for k in ("tw_max", "tw_n", "tw_ev", "twr_n", "iso_n", "iso_ref"):
            out[k] = np.zeros(n)
        tested = np.nan_to_num(out["nref"]) > 0
        formulas = {}
        for (formula, _), members in groups.items():
            formulas.setdefault(formula, []).extend(members)
        for members in formulas.values():
            if len(members) < 2:
                continue
            g = np.array(sorted(members))
            bits = _bits(np.stack([rows[i]["bits"] for i in g]))
            size = bits.sum(1)
            _, name = np.unique([rows[i]["substance"] for i in g], return_inverse=True)
            new = ~tested[g]
            known = np.array([rows[i]["evidence"] for i in g], float)
            # Blocks keep memory small for formulas with thousands of isomers.
            for k in range(0, len(g), 1024):
                part = g[k : k + 1024]
                common = bits[k : k + 1024] @ bits.T
                alike = common / (size[k : k + 1024, None] + size - common + 1e-6)
                alike[name[k : k + 1024, None] == name] = 0
                close = alike > CLOSE
                out["tw_max"][part] = (alike * new).max(1)
                out["tw_n"][part] = (close & new).sum(1)
                out["tw_ev"][part] = (close * new * known).max(1)
                out["twr_n"][part] = (close & ~new).sum(1)
            out["iso_n"][g] = len(g) - 1
            out["iso_ref"][g] = (~new).sum() - tested[g]

    def _contest(self, rows, out):
        """Scissors rank and margin against the other candidates of an ion form."""
        n = len(rows)
        raw = out.pop("raw")
        for k in ("cs", "cs_soft", "cs_rk", "cs_gap", "cs_k"):
            out[k] = np.full(n, np.nan)
        form = np.array([r["index"] for r in rows])
        for f in set(form):
            members = np.flatnonzero((form == f) & ~np.isnan(raw))
            if not len(members):
                continue
            best = {}
            for i in members:
                name = rows[i]["substance"]
                best[name] = max(best.get(name, -np.inf), raw[i])
            names = list(best)
            score = np.array([best[k] for k in names])
            top = score.max()
            soft = np.exp(score - top)
            rank = np.array([(score > s).sum() + ((score == s).sum() + 1) / 2 for s in score])
            second = score[rank > 1].max() if (rank > 1).any() else np.nan
            gap = np.where(
                score == top, np.nan_to_num(score - second, nan=0.0), score - top
            )
            place = {k: j for j, k in enumerate(names)}
            j = np.array([place[rows[i]["substance"]] for i in members])
            out["cs"][members] = score[j]
            out["cs_soft"][members] = (soft / soft.sum())[j]
            out["cs_rk"][members] = rank[j]
            out["cs_gap"][members] = gap[j]
            out["cs_k"][members] = len(names)

    def rank(self, mz, peaks, candidates, skip=None):
        """Judge one ion.

        A candidate has `conn`, `smiles`, `formula`, `adduct`, `ppm`, `evidence`
        and the switches `hmdb`, `lmsd` and `chebi`. Returns None when the ion
        has no usable fragments or no candidate with a structure.
        """
        spectrum = self.spectrum(peaks, mz)
        rows, places = [], []
        for i, c in enumerate(candidates):
            if not c["smiles"] or c["adduct"] not in FORMS[self.mode]:
                continue
            name, bits = _substance(c["smiles"])
            rows.append(
                dict(
                    c,
                    index=FORMS[self.mode].index(c["adduct"]),
                    substance=c["formula"] + "|" + name,
                    bits=bits,
                )
            )
            places.append(i)
        if spectrum is None or not rows:
            return None
        clean_mz, power = spectrum
        _, seen_mz, seen = focus(np.zeros(len(clean_mz), int), clean_mz, power)
        if self.refs is not None and len(self.refs.id):
            surprise = self.refs.surprise(seen_mz)
        else:
            surprise = np.zeros(len(seen_mz))
        groups = {}
        for i, row in enumerate(rows):
            groups.setdefault((row["formula"], row["adduct"]), []).append(i)
        out, hits = self._library(rows, seen_mz, seen, surprise, skip)
        cuts = self._cuts(rows, groups, clean_mz, power, out)
        self._twins(rows, groups, out)
        self._contest(rows, out)
        p = seen / seen.sum()
        n = len(rows)
        whole = dict(
            S=-(p * np.log(p)).sum(),
            npk=len(seen),
            top=p.max(),
            info=(surprise * np.sqrt(p)).sum(),
            mz=mz,
        )
        out.update({k: np.full(n, float(v)) for k, v in whole.items()})
        out["ppm_"] = np.abs([r["ppm"] for r in rows])
        out["form"] = np.array(
            [r["index"] + 10 * (self.mode == "NEG") for r in rows], float
        )
        out["evid"] = np.array([r["evidence"] for r in rows], float)
        for k in ("hmdb", "lmsd", "chebi"):
            out[k] = np.array([r[k] for r in rows], float)
        clues = np.stack([out[k] for k in self.columns[:FIRST]], 1)
        # Reference tables were trained in single precision.
        clues = clues.astype("f4").astype("f8")
        chance = np.clip(self.one(clues), 1e-9, 1 - 1e-9)
        # Two drawings of one substance are one answer. Keep the better one.
        order = np.argsort(-chance, kind="stable")
        leaders, answer = {}, np.empty(n, int)
        for i in order:
            answer[i] = leaders.setdefault(rows[i]["substance"], i)
        lead = np.array(list(leaders.values()))
        odds = chance / (1 - chance + 1e-9)
        total = odds[lead].sum()
        share = odds / (1 + total)
        confidence = self._confidence(clues, chance, odds, lead, total, out)
        posterior = share[answer]
        best = lead[0]
        # The second stage revises the leader. Rivals and "none of these" keep
        # their proportions in what is left, so everything still adds up to one.
        left = (1 - confidence) / max(1 - share[best], 1e-9)
        posterior = np.where(answer == best, confidence, posterior * left)
        return dict(
            confidence=float(confidence),
            leader=places[best],
            none=float(left / (1 + total)),
            order=[places[i] for i in np.lexsort((-chance, -posterior))],
            posterior={places[i]: float(posterior[i]) for i in range(n)},
            same=[places[i] for i in range(n) if answer[i] == best],
            hits={places[i]: hits[i] for i in range(n) if hits[i]},
            cuts={places[i]: cuts[i] for i in range(n) if cuts[i]},
            scissors={
                places[i]: float(out["cs_soft"][i])
                for i in range(n)
                if not np.isnan(out["cs_soft"][i])
            },
            twins=int(out["tw_n"][best]),
            peaks=len(seen),
        )

    def _confidence(self, clues, chance, odds, lead, total, out):
        """Second stage: how good is this winner compared with its rivals?"""
        a = lead[0]
        b = lead[1] if len(lead) > 1 else None
        extra = dict(
            p=chance[a],
            p2=0.0 if b is None else chance[b],
            post=odds[a] / (1 + total),
            odds=np.log(odds[a] + 1e-9),
            marg=np.log((odds[a] + 1e-6) / ((0 if b is None else odds[b]) + 1e-3)),
            rest=np.log1p(total - odds[a]),
            n=len(lead),
            has=(np.nan_to_num(out["nref"][lead]) > 0).sum(),
        )
        for name in ("ent", "cos", "mix", "sur"):
            j = self.columns.index(name)
            other = 0.0 if b is None else np.nan_to_num(clues[b, j])
            extra["gap_" + name] = clues[a, j] - other
        x = np.r_[clues[a], [extra[k] for k in self.columns[FIRST:]]]
        return self.two(x[None])[0]


# --- Auto-match workflow ---------------------------------------------------------------
# The judge already weighed the fragments. The remaining checks use independent
# measurements, so a contradiction still blocks a pin.
VETO = ("formula", "isotope", "adduct", "quality", "retention")
GOOD, AVERAGE = 0.85, 0.50


def _candidates(ranked):
    """One entry per connectivity and ion form, with every database it came from."""
    entries, members = {}, {}
    for i, row in enumerate(ranked):
        record = row["_record"]
        token = row["ref"][:14], row["adduct"]
        entry = entries.setdefault(
            token,
            dict(
                conn=token[0],
                smiles="",
                formula=record["formula"],
                adduct=row["adduct"],
                ppm=row["ppm"],
                evidence=0,
                hmdb=False,
                lmsd=False,
                chebi=False,
            ),
        )
        entry["smiles"] = entry["smiles"] or record.get("smiles") or ""
        levels = (record.get("occurrence") or "").split("|")
        entry["evidence"] = max(entry["evidence"], *(EVIDENCE.get(x, 0) for x in levels))
        entry["hmdb"] |= "HMDB" in row["sources"]
        entry["lmsd"] |= "LIPID MAPS" in row["sources"]
        entry["chebi"] |= "ChEBI" in row["sources"]
        members.setdefault(token, []).append(i)
    return list(entries.values()), list(members.values())


def lookahead(stream, judge, scans, progress, total, size=64):
    """Read a few ions ahead and cut all of their new structures in one batch."""
    waiting, done = [], 0

    def ready():
        nonlocal done

        def tick():
            progress(100 * done / max(total, 1), "Cutting candidate structures")

        tick()
        # Stereoisomers fall into the same pieces. Cut one drawing of each.
        needed = {}
        for feature, family in waiting:
            if feature["key"] in scans:
                for rec, form, *_ in family:
                    if rec.get("smiles"):
                        token = feature["key"], rec["key"][:14], form
                        needed.setdefault(token, rec["smiles"])
        judge.scissors.warm(needed.values(), tick)
        for item in waiting:
            if done % max(1, total // 200) == 0:
                progress(
                    100 * done / max(total, 1), f"Judging {done + 1:,} of {total:,} ions"
                )
            done += 1
            yield item
        waiting.clear()

    for item in stream:
        waiting.append(item)
        if len(waiting) == size:
            yield from ready()
    yield from ready()


def order(judge, feature, ranked, scan):
    """Replace points by odds and sort. Points remain in every row for the audit."""
    result, cause = None, "scan"
    # A scan with another precursor, charge or form never reaches this function.
    known = ranked[0]["evidence"].get("ms2", {}).get("reason")
    if feature.get("fragment") or known == "incompatibleQuery":
        cause = "refused"
    if scan:
        entries, members = _candidates(ranked)
        cause = "structure"
        if judge.spectrum(scan["peaks"], ranked[0]["mz"]) is None:
            cause = "fragments"
        elif scan.get("adduct") and all(
            e["adduct"] != scan["adduct"] for e in entries
        ):
            cause = "form"
        if scan.get("adduct"):
            # The scan already states its ion form. Other forms cannot win.
            keep = [i for i, e in enumerate(entries) if e["adduct"] == scan["adduct"]]
            entries = [entries[i] for i in keep]
            members = [members[i] for i in keep]
        result = judge.rank(ranked[0]["mz"], scan["peaks"], entries)
    for row in ranked:
        row["points"], row["score"] = row["score"], 0.0
        row["odds"] = dict(chance=0.0)
        if not result:
            row["odds"]["missing"] = cause
    if result:
        confidence = result["confidence"]
        same = {i for place in result["same"] for i in members[place]}
        for place, chance in result["posterior"].items():
            for i in members[place]:
                row = ranked[i]
                # The leader's score is its calibrated confidence. A rival can
                # never look better than the leader.
                value = confidence if i in same else min(chance, confidence)
                row["score"] = math.floor(1000 * value + 1e-9) / 10
                row["odds"] = dict(
                    chance=round(chance, 4),
                    leader=i in same,
                    reference=result["hits"].get(place),
                    cuts=result["cuts"].get(place),
                    scissors=result["scissors"].get(place),
                )
        for i in same:
            ranked[i]["odds"].update(
                # Never round up to a limit that was not reached.
                confidence=math.floor(1e4 * confidence + 1e-9) / 1e4,
                none=round(result["none"], 4),
                twins=result["twins"],
                peaks=result["peaks"],
            )
    ranked.sort(
        key=lambda r: (
            not r["odds"].get("leader", False),
            -r["odds"]["chance"],
            -r["points"],
            abs(r["ppm"]),
            r["ref"],
            r["adduct"],
        )
    )
    if result:
        # Sorted first: capped chances would tie, and points would decide.
        limit = ranked[0]["odds"]["confidence"]
        for row in ranked:
            odds, check = row["odds"], row["evidence"].get("ms2", {})
            odds["chance"] = min(odds["chance"], limit)
            hit, reason = odds.get("reference"), check.get("reason")
            if hit and reason in ("missingReference", "incompatibleReference"):
                first = "The point check found no reference for this exact key."
                if reason == "incompatibleReference":
                    first = check["detail"]
                count = hit["references"]
                spectra = "spectrum" if count == 1 else "spectra"
                row["evidence"]["ms2"] = dict(
                    check,
                    detail=f"{first} The odds compared {count:,} reference {spectra} of this connectivity.",
                )
    return result


MISSING = dict(
    scan="Link measured fragments. The odds need an MS² spectrum",
    refused="The linked spectrum was not used. Its precursor, charge or ion form does not fit this ion, or it has no usable fragment",
    fragments="The linked spectrum has no usable fragment below the precursor",
    form="No candidate has the ion form stated by the linked spectrum",
    structure="No candidate has a structure that can be read",
)


def _percent(value):
    """Round down. A value below a limit must never read as equal to it."""
    return f"{math.floor(1000 * value + 1e-9) / 10:g}%"


def _supported(odds):
    """At least one fragment must speak for the structure itself."""
    hit, cuts = odds.get("reference"), odds.get("cuts")
    return bool(hit and hit["matched"] or cuts and cuts["peaks"])


def decide(feature, ranked, opts):
    """Pin only a leader whose confidence passes, without independent conflicts."""
    from . import pin_policy

    lead = ranked[0]
    odds, evidence = lead["odds"], lead["evidence"]
    confidence = odds.get("confidence")
    blocked = []
    if feature.get("status") in {"Exclude", "Hold"}:
        blocked.append("Feature held or excluded")
    if lead["isotopeChild"]:
        blocked.append("Possible isotope of another ion")
    failed = [k for k in VETO if evidence[k]["status"] == "conflict"]
    if failed:
        blocked.append("Conflict in " + ", ".join(failed))
    elif evidence["formula"]["status"] != "support":
        blocked.append("Formula needs review")
    if opts["requireQC"] and any(
        evidence["quality"].get(k) is None for k in ("qcRsd", "blankRatio")
    ):
        blocked.append("Both blank and QC checks required")
    if confidence is None:
        blocked.append(MISSING[odds.get("missing", "scan")])
    elif confidence < opts["minConfidence"]:
        limit = 100 * opts["minConfidence"]
        shown = math.floor(1000 * confidence + 1e-9) / 10
        blocked.append(f"Confidence {shown:.1f}% below {limit:g}%")
    elif not _supported(odds):
        blocked.append("No fragment supports this structure")
    siblings = [r for r in ranked if r["odds"].get("leader")]
    ambiguous = len({r["ref"] for r in siblings}) > 1
    path = "" if blocked else f"Open-world odds {_percent(confidence)}"
    lead["evidencePath"] = path
    if ambiguous and not blocked and opts["pinPolicy"] != "strong":
        pin_policy.planar(ranked, siblings)
    reasons = list(blocked)
    if ambiguous:
        reasons.insert(
            0,
            "Unresolved tautomers count as one substance"
            if len({r["ref"][:14] for r in siblings}) > 1
            else "Unresolved structures share connectivity",
        )
    other = next((r for r in ranked if not r["odds"].get("leader")), None)
    gap = None if other is None else round(lead["score"] - other["score"], 1)
    smiles = lead.get("_record", {}).get("smiles") or ""
    drawn = (
        "Stereochemistry comes from the database entry. "
        if any(mark in smiles for mark in "@/\\")
        else ""
    )
    for i, row in enumerate(ranked):
        first = i == 0
        eligible = first and not reasons
        basis = []
        hit, cuts = row["odds"].get("reference"), row["odds"].get("cuts")
        if hit and hit["matched"]:
            shared = f"{hit['matched']} peak{'s' * (hit['matched'] != 1)}"
            basis.append(f"Reference MS² ({hit['similarity']:.2f}, {shared})")
        if cuts and cuts["peaks"]:
            basis.append("Virtual scissors")
        value = confidence if row["odds"].get("leader") else None
        fine = value is not None and not blocked
        row.update(
            rank=i + 1,
            count=len(ranked),
            gap=gap,
            eligible=eligible,
            preview=False,
            reason=(
                "Lower ranked alternative"
                if not first
                else ". ".join(reasons)
                if reasons
                else f"{path}. Putative annotation. {drawn}Review before reporting."
            ),
            annotationBasis=" + ".join(basis) or "Precursor candidate",
            confidence="Good"
            if eligible
            else "Average"
            if value is not None
            and value >= AVERAGE
            and not failed
            and not row["isotopeChild"]
            else "Poor",
            band="Strong" if eligible else "Review" if fine or value else "Tentative",
        )


def summarize(report, judge):
    """Expected counts for the run, from the stated confidences alone."""
    leaders = [r for r in report["rows"] if r["rank"] == 1]
    stated = [r["odds"]["confidence"] for r in leaders if "confidence" in r["odds"]]
    pinned = [
        r["odds"]["confidence"]
        for r in leaders
        if r["eligible"] or r.get("pinLabel", {}).get("kind") == "shared"
    ]
    refs = judge.refs
    report["openWorld"] = dict(
        version=VERSION,
        judged=len(stated),
        noSpectrum=sum(r["odds"].get("missing") == "scan" for r in leaders),
        notJudged=len(leaders) - len(stated),
        accepted=len(pinned),
        expectedCorrect=round(float(sum(pinned)), 1),
        referenceSpectra=0 if refs is None else int(len(refs.id)),
        studySpectra=0 if refs is None else int((refs.origin == "study").sum()),
        referenceStructures=0 if refs is None else len(refs.structure),
        threshold=report["settings"]["minConfidence"],
    )


TRAINING = (
    "The true structure was listed in 36% of the training lists, had been removed in 35% "
    "and was missing from the databases in the rest. The calibration is an average over laboratories. "
    "In cross-validation with whole laboratories left out, the share of correct leaders ranged from 10 points below "
    "to 5 points above the stated confidence for laboratories with at least 100 accepted leaders. "
    "In a separate test on 4,476 public spectra, accepted leaders stated 91.4% and 90.3% were correct with the GNPS library. "
    "With the extended library they stated 93.1% and 90.2% were correct. "
    "Compounds measured by a single laboratory were correct much less often than stated."
)


def methods(report, ions):
    """The exact rule in plain words, with the settings used in this run."""
    s, info = report["settings"], report["openWorld"]
    paths = sum(r["eligible"] for r in report["rows"])
    names = [
        label
        for key, label in (("gnps", "GNPS"), ("extended", "extended GNPS2"))
        if key in report["sources"]
    ] + ["experimental study"] * bool(info["studySpectra"])
    source = " and ".join(names) or "available"
    text = (
        f"METIR Auto-match {report['version']} ({LABEL} {VERSION}) ranked {report['mode']} structure and adduct candidates within ±{ions.ppm:g} ppm. "
        f"Measured fragments were compared with all {source} reference spectra of each candidate in the same ion form and with up to 24 in other ion forms. Each candidate was also fragmented in silico by removing one or two heavy atoms, "
        "and a neural network trained on public spectra scored the agreement. Gradient-boosted trees combined both with database occurrence and with the number of untested look-alikes. "
        "A second set of trees estimated the confidence that the leader is correct, from its evidence and its lead over the rivals. The other candidates and the option that none is correct shared the remainder. "
        f"Good denoted a putative annotation with a confidence ≥ {100 * s['minConfidence']:g}%, a single structure key, a plausible formula, at least one fragment in support and no conflict in isotope, adduct, quality or retention evidence. "
        f"Confidence was calibrated on public reference spectra. {TRAINING} "
        "It refers to connectivity and is not a false discovery rate measured in this study."
    )
    details = [
        f"{info['referenceSpectra']:,} reference spectra of {info['referenceStructures']:,} connectivities were available for this polarity.",
        "Fragments were matched within 0.01 Da or 15 ppm. Fragment formulas allowed 10 ppm or 2 mDa. Structures above 64 heavy atoms were not cut.",
        "Tautomers that differ only in hydrogens on heteroatoms counted as one substance. Stereoisomers were not resolved.",
        f"The accepted leaders state {info['expectedCorrect']:g} correct connectivities or tautomers among {info['accepted']}. This expectation assumes spectra similar to the public ones and a similar share of ions whose structure is in the databases. If fewer are listed, more accepted leaders are wrong.",
        "MIST, MS2Query, METLIN and HMDB spectra did not contribute. METIR's point score, which includes SIRIUS and retention support, only chose which stereoisomer or tautomer is listed first. A retention conflict blocked a pin.",
    ]
    if report["sources"]:
        names = ", ".join(
            f"{k.upper()} ({v.get('count', v.get('structures', 0)):,})"
            for k, v in report["sources"].items()
        )
        details.append(f"Active local indexes and record counts include {names}.")
    return dict(
        text=text,
        details=details,
        coverage=f"{info['judged']} of {report['scanned']} screened features had fragments and a candidate. {paths} qualified as Good.",
        paths={LABEL: paths} if paths else {},
    )
