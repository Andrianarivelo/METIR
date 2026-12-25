"""Virtual scissors: does this structure break into the fragments that were measured?

Every candidate is cut on the computer by removing one or two atoms. Each
connected piece that remains is a possible fragment. A small network trained on
public spectra then judges how believable each cut is, from the bond types, the
hydrogens that moved and the chemical groups on both sides.

Only numpy and scipy run here. A score compares isomers of one formula. It is
not a probability and never identifies a structure by itself.
"""

from collections import OrderedDict
import re

import numpy as np
from rdkit import Chem, rdBase
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.special import erf

# --- Fragment formulas -------------------------------------------------------
ELEMENTS = "C H N O P S F Cl Br I Si B Se Na K".split()
MASS = np.array(
    [
        12.0,
        1.00782503207,
        14.0030740048,
        15.99491461956,
        30.97376163,
        31.972071,
        18.99840322,
        34.96885268,
        78.9183371,
        126.904473,
        27.9769265325,
        11.0093054,
        79.9165213,
        22.9897692809,
        38.96370668,
    ]
)
ELECTRON = 0.00054857990946
# 2 x double bond equivalents = 2 + sum(VALENCE * count)
VALENCE = np.array([2, -1, 1, 0, 1, 0, -1, -1, -1, -1, 2, 1, 0, -1, -1], float)
RARITY = np.array([0, 0, 0, 0, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.6, 0.6, 0.6, 0.8, 0.8])
HEAVY = np.array([i for i in range(len(ELEMENTS)) if i != 1])
INDEX = {e: i for i, e in enumerate(ELEMENTS)}
TOKEN = re.compile(r"([A-Z][a-z]?)(\d*)")
IONS = {
    "[M+H]+": dict(H=1),
    "[M+Na]+": dict(Na=1),
    "[M+NH4]+": dict(N=1, H=4),
    "[M+K]+": dict(K=1),
    "[2M+H]+": dict(H=1),
    "[M-H]-": dict(H=-1),
    "[M+Cl]-": dict(Cl=1),
    "[M+HCOO]-": dict(C=1, H=1, O=2),
    "[M+CH3COO]-": dict(C=2, H=3, O=2),
    "[2M-H]-": dict(H=-1),
}
MAX_GRID = 400_000


def ion_formula(formula, adduct):
    """Element counts of the measured ion, or None outside the supported elements."""
    if adduct not in IONS or not re.fullmatch(r"([A-Z][a-z]?\d*)+", formula or ""):
        return None
    counts = np.zeros(len(ELEMENTS), int)
    for element, number in TOKEN.findall(formula):
        if element not in INDEX:
            return None
        counts[INDEX[element]] += int(number or 1)
    if adduct.startswith("[2M"):
        counts *= 2
    for element, number in IONS[adduct].items():
        counts[INDEX[element]] += number
    return None if (counts < 0).any() else counts


class Formulas:
    """All heavy-atom sub-compositions of one ion, sorted by mass."""

    def __init__(self, ion):
        self.ion = ion
        dims = [int(ion[i]) + 1 for i in HEAVY]
        # A few giant lipids exceed the grid. Cap their widest element after
        # carbon instead of using unbounded memory.
        while np.prod(dims, dtype=float) > MAX_GRID and max(dims[1:]) > 1:
            j = int(np.argmax(dims[1:])) + 1
            dims[j] = max(1, dims[j] - 1)
        grid = np.indices(dims, dtype=np.int16).reshape(len(HEAVY), -1).T
        mass = grid @ MASS[HEAVY]
        order = np.argsort(mass, kind="stable")
        self.grid, self.mass = grid[order], mass[order]
        self.dbe = 2 + self.grid @ VALENCE[HEAVY]
        self.rarity = self.grid @ RARITY[HEAVY]
        self.hydrogens = int(ion[1])

    def explain(self, mz, sign, ppm=10.0, floor=0.002):
        """Best sub-formula per peak: small error, sane valence, common elements."""
        found = np.zeros((len(mz), len(ELEMENTS)), np.uint8)
        error = np.full(len(mz), np.nan)
        hydrogen = MASS[1]
        for k, x in enumerate(np.asarray(mz) + sign * ELECTRON):
            tol = max(floor, ppm * 1e-6 * x)
            hi = np.searchsorted(self.mass, x + tol)
            lo = np.searchsorted(self.mass, x - self.hydrogens * hydrogen - tol)
            rest = x - self.mass[lo:hi]
            h = np.rint(rest / hydrogen)
            off = rest - h * hydrogen
            dbe = self.dbe[lo:hi] - h
            ok = np.flatnonzero(
                (np.abs(off) <= tol) & (h >= 0) & (h <= self.hydrogens) & (dbe >= -1)
            )
            if not len(ok):
                continue
            cost = (
                (off[ok] / tol) ** 2 * 2
                + self.rarity[lo:hi][ok]
                + 0.5 * (dbe[ok].astype(int) % 2 == 0)
            )
            j = ok[int(np.argmin(cost))]
            found[k, HEAVY] = self.grid[lo + j]
            found[k, 1] = h[j]
            error[k] = off[j] / x * 1e6
        return found, error


# --- Molecule graphs ----------------------------------------------------------
MAX_ATOMS = 64
KIND = {"C": 0, "N": 1, "O": 2, "S": 3, "P": 4, "F": 5, "Cl": 6, "Br": 6, "Se": 3}
# The 15 formula elements folded onto the eight atom classes above. Alkali
# metals stay on the charge and never belong to a piece.
FOLD = {0: 0, 2: 1, 3: 2, 5: 3, 12: 3, 4: 4, 6: 5, 7: 6, 8: 6, 9: 7, 10: 7, 11: 7}
# Cost of cutting C-C, C-N, C-O, other, ring single, aromatic, multiple, acyl
BONDS = np.array([1.0, 0.8, 0.8, 0.7, 1.0, 2.0, 2.5, 0.6])
ONE = np.uint64(1)
EASY = 12
CUTS = 6


def _mix(x):
    x = np.asarray(x, np.uint64).copy()
    x ^= x >> np.uint64(33)
    x *= np.uint64(0xFF51AFD7ED558CCD)
    x ^= x >> np.uint64(33)
    x *= np.uint64(0xC4CEB9FE1A85EC53)
    x ^= x >> np.uint64(33)
    return x


class Graph:
    """Heavy-atom graph in one canonical atom order, with hashed surroundings."""

    __slots__ = "size kind hydrogens a b bond ring env cut pieces".split()

    def __init__(self, mol):
        atoms = list(mol.GetAtoms())
        symbols = [x.GetSymbol() for x in atoms]
        self.size = len(atoms)
        self.kind = np.array([KIND.get(s, 7) for s in symbols])
        self.hydrogens = np.array([x.GetTotalNumHs() for x in atoms])
        invariant = np.array(
            [
                x.GetAtomicNum() * 4096
                + min(x.GetDegree(), 7) * 512
                + min(x.GetTotalNumHs(), 7) * 64
                + (x.GetFormalCharge() + 2) % 8 * 8
                + x.GetIsAromatic() * 4
                + x.IsInRing() * 2
                for x in atoms
            ],
            np.uint64,
        )
        double = Chem.BondType.DOUBLE
        acyl = {
            x.GetIdx()
            for x in atoms
            if x.GetSymbol() == "C"
            and any(
                y.GetBondType() == double
                and y.GetOtherAtom(x).GetSymbol() in ("O", "S")
                for y in x.GetBonds()
            )
        }
        bonds = []
        for bond in mol.GetBonds():
            i, j = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
            pair = {symbols[i], symbols[j]}
            if bond.GetIsAromatic():
                kind = 5
            elif bond.GetBondType() != Chem.BondType.SINGLE:
                kind = 6
            elif bond.IsInRing():
                kind = 4
            elif pair in ({"C", "N"}, {"C", "O"}):
                kind = 7 if i in acyl or j in acyl else 1 if "N" in pair else 2
            else:
                kind = 0 if pair == {"C"} else 3
            bonds.append((i, j, kind))
        table = np.array(bonds or np.zeros((0, 3)), int).reshape(-1, 3)
        self.a, self.b, self.bond = table.T
        # Atoms of one fused, bridged or spiro ring system share a number.
        self.ring = np.full(self.size, -1)
        for x in atoms:
            if x.IsInRing() and self.ring[x.GetIdx()] < 0:
                stack = [x]
                while stack:
                    y = stack.pop()
                    if self.ring[y.GetIdx()] >= 0:
                        continue
                    self.ring[y.GetIdx()] = x.GetIdx()
                    stack.extend(
                        z.GetOtherAtom(y) for z in y.GetBonds() if z.IsInRing()
                    )
        # RDKit skips dative and other unusual bonds when it looks for rings.
        # Treat such a molecule as one ring system, which is always exact.
        cycles = len(bonds) - self.size + len(Chem.GetMolFrags(mol))
        if cycles != mol.GetRingInfo().NumRings():
            self.ring[:] = 0
        with np.errstate(over="ignore"):
            near = [_mix(invariant + ONE)]
            for _ in range(2):
                near.append(self._spread(near[-1]))
            self.env = np.stack(
                [
                    1 + (near[0] & np.uint64(1023)),
                    1 + (near[1] & np.uint64(16383)),
                    1 + (near[2] & np.uint64(16383)),
                ],
                1,
            ).astype(np.int64)
            label = near[1][self.a] + near[1][self.b]
            label += self.bond.astype(np.uint64) * np.uint64(7919)
            word = 1 + (_mix(label) & np.uint64(16383)).astype(np.int64)
        # Directed bonds by atom, then neighbor: a reproducible reading order.
        start, stop = np.r_[self.a, self.b], np.r_[self.b, self.a]
        order = np.lexsort((stop, start))
        self.cut = (
            start[order],
            stop[order],
            np.r_[word, word][order],
            np.r_[self.bond, self.bond][order],
        )
        self.pieces = None

    def _spread(self, state):
        total = np.zeros(self.size, np.uint64)
        kind = self.bond.astype(np.uint64) + ONE
        np.add.at(total, self.a, _mix(state[self.b] * np.uint64(31) + kind))
        np.add.at(total, self.b, _mix(state[self.a] * np.uint64(31) + kind))
        return _mix(state * np.uint64(1000003) + total)


def graph(smiles):
    """None when a structure cannot be read or is too large to cut."""
    with rdBase.BlockLogs():
        mol = Chem.MolFromSmiles(smiles or "")
        if mol is None or not 0 < mol.GetNumAtoms() <= MAX_ATOMS:
            return None
        # Ties follow atom order. A database's own way of writing a structure
        # must never influence the result.
        mol = Chem.MolFromSmiles(Chem.MolToSmiles(mol, isomericSmiles=False))
    return Graph(mol) if mol is not None else None


# --- Cutting --------------------------------------------------------------------
class _Split:
    """Connected pieces of many molecules, each without one or two atoms."""

    def __init__(self, sizes, bonds, starts, mol, first, second):
        a, b, kind = bonds
        count = sizes[mol]
        self.offset = np.r_[0, np.cumsum(count)]
        total = int(self.offset[-1])
        owner = np.repeat(np.arange(len(mol)), count)
        atom = np.arange(total) - self.offset[owner]
        gone = (atom == first[owner]) | (atom == second[owner])
        edges = np.diff(starts)[mol]
        shift = np.r_[0, np.cumsum(edges)]
        self.case = np.repeat(np.arange(len(mol)), edges)
        e = np.arange(shift[-1]) - shift[self.case] + starts[mol[self.case]]
        self.a, self.b, self.kind = a[e], b[e], kind[e]
        one, two = first[self.case], second[self.case]
        self.cut_a = (self.a == one) | (self.a == two)
        self.cut_b = (self.b == one) | (self.b == two)
        whole = ~(self.cut_a | self.cut_b)
        base = self.offset[self.case[whole]]
        link = coo_matrix(
            (
                np.ones(len(base), np.int8),
                (base + self.a[whole], base + self.b[whole]),
            ),
            shape=(total, total),
        )
        label = connected_components(link, directed=False)[1]
        live = np.flatnonzero(~gone)
        names, inverse = np.unique(label[live], return_inverse=True)
        self.mask = np.zeros(len(names), np.uint64)
        bits = np.left_shift(ONE, atom[live].astype(np.uint64))
        np.bitwise_or.at(self.mask, inverse, bits)
        self.owner = np.zeros(len(names), int)
        self.owner[inverse] = owner[live]
        # One atom of every piece, to look the piece up in another split.
        self.sample = np.zeros(len(names), int)
        self.sample[inverse[::-1]] = atom[live[::-1]]
        self.piece = np.full(total, -1)
        self.piece[live] = inverse

    def tally(self, pieces, kinds):
        size = len(self.mask)
        counts = np.bincount(pieces * 8 + kinds, minlength=size * 8).reshape(size, 8)
        return counts @ BONDS, counts


def cut(graphs):
    """List every piece of each graph as (mask, cost, bond counts), cheapest route."""
    sizes = np.array([g.size for g in graphs])
    starts = np.r_[0, np.cumsum([len(g.a) for g in graphs])]
    bonds = [np.concatenate([getattr(g, k) for g in graphs]) for k in ("a", "b", "bond")]
    mol = np.repeat(np.arange(len(graphs)), sizes)
    base = np.r_[0, np.cumsum(sizes)]
    lone = np.arange(base[-1]) - base[mol]
    one = _Split(sizes, bonds, starts, mol, lone, np.full(len(mol), -1))
    x = np.flatnonzero(one.cut_a | one.cut_b)
    inside = np.where(one.cut_a[x], one.b[x], one.a[x])
    cost1, kinds1 = one.tally(one.piece[one.offset[one.case[x]] + inside], one.kind[x])
    found = [(mol[one.owner], one.mask, cost1, kinds1)]
    i, j = np.triu_indices(int(sizes.max()), 1)
    fits = j < sizes[:, None]
    m, k = np.nonzero(fits)
    i, j = i[k], j[k]
    if len(m):
        ring = np.concatenate([g.ring for g in graphs])
        same = ring[base[m] + i] == ring[base[m] + j]
        same &= ring[base[m] + i] >= 0
        routes = []
        # Two atoms of one ring system can leave several arcs between them.
        q = np.flatnonzero(same)
        if len(q):
            two = _Split(sizes, bonds, starts, m[q], i[q], j[q])
            q = q[two.owner]
            routes.append((m[q], i[q], j[q], two.mask, two.sample))
        # Elsewhere every path between both atoms shares a bridge or an atom.
        # What lies between them is then one connected piece, or nothing.
        q = np.flatnonzero(~same)
        ahead = one.piece[one.offset[base[m[q]] + i[q]] + j[q]]
        back = one.piece[one.offset[base[m[q]] + j[q]] + i[q]]
        between = one.mask[ahead] & one.mask[back]
        ok = between != 0
        routes.append((m[q][ok], i[q][ok], j[q][ok], between[ok], None))
        # Bonds from every atom, padded to the largest degree.
        start = np.concatenate([g.cut[0] + base[x] for x, g in enumerate(graphs)])
        stop = np.concatenate([g.cut[1] for g in graphs])
        bond = np.concatenate([g.cut[3] for g in graphs])
        degree = np.bincount(start, minlength=base[-1])
        place = np.arange(len(start)) - np.repeat(np.cumsum(degree) - degree, degree)
        width = int(degree.max()) if len(degree) else 0
        reach = np.zeros((base[-1], width), np.uint64)
        sort = np.full((base[-1], width), 8)
        reach[start, place] = np.left_shift(ONE, stop.astype(np.uint64))
        sort[start, place] = bond
        weight = np.r_[BONDS, 0.0]
        for m, i, j, mask, sample in routes:
            # A piece is reached by removing either atom first. Keep both
            # routes and choose the cheapest below.
            for before, after in ((i, j), (j, i)):
                atom = base[m] + after
                touch = (reach[atom] & mask[:, None]) != 0
                offset = one.offset[base[m] + before]
                parent = one.piece[offset + after]
                ok = touch.any(1) & (parent >= 0)
                if sample is not None:
                    ok &= one.piece[offset + sample] == parent
                kind = np.where(touch[ok], sort[atom[ok]], 8)
                row = np.repeat(np.arange(len(kind)), width)
                count = np.bincount(row * 9 + kind.ravel(), minlength=9 * len(kind))
                found.append(
                    (
                        m[ok],
                        mask[ok],
                        cost1[parent[ok]] + weight[kind].sum(1),
                        kinds1[parent[ok]] + count.reshape(-1, 9)[:, :8],
                    )
                )
    mol, mask, cost, kinds = (np.concatenate(x) for x in zip(*found))
    kinds = np.minimum(kinds, 15)
    shifts = np.left_shift(ONE, 4 * np.arange(8, dtype=np.uint64))
    code = (kinds.astype(np.uint64) * shifts).sum(1)
    order = np.lexsort((code, np.rint(cost * 1000).astype(np.int64), mask, mol))
    mol, mask = mol[order], mask[order]
    fresh = np.ones(len(mol), bool)
    fresh[1:] = (mol[1:] != mol[:-1]) | (mask[1:] != mask[:-1])
    order, mol, mask = order[fresh], mol[fresh], mask[fresh]
    ends = np.searchsorted(mol, np.arange(len(graphs) + 1))
    return [
        (mask[lo:hi], cost[order[lo:hi]], kinds[order[lo:hi]])
        for lo, hi in zip(ends[:-1], ends[1:])
    ]


def _bits(masks, size):
    return (masks[:, None] >> np.arange(size, dtype=np.uint64)) & ONE != 0


def prepare(graphs):
    """Attach composition, hydrogens and size to every piece, once per structure."""
    todo = [g for g in graphs if g is not None and g.pieces is None]
    if not todo:
        return
    for g, (mask, cost, kinds) in zip(todo, cut(todo)):
        full = np.uint64((1 << g.size) - 1)
        mask = np.r_[mask, full]
        inside = _bits(mask, g.size)
        weight = np.left_shift(ONE, 7 * g.kind.astype(np.uint64))
        g.pieces = dict(
            mask=mask,
            cost=np.r_[cost, 0.0],
            kinds=np.r_[kinds, np.zeros((1, 8), int)],
            code=(inside * weight).sum(1, dtype=np.uint64),
            hydrogens=inside @ g.hydrogens,
            size=inside.sum(1),
        )


# --- Network ----------------------------------------------------------------------
def _gelu(x):
    return x * 0.5 * (1 + erf(x / np.sqrt(2)))


def _peak_inputs(found, weight, error, ion, negative):
    f, whole = found.astype("f4"), ion.astype("f4")
    loss = whole - f
    dbe = (2 + f @ VALENCE.astype("f4")) / 2
    heavy = f.sum(1) - f[:, 1]
    root = np.sqrt(weight)
    n = len(weight)
    return np.c_[
        root,
        weight,
        np.nan_to_num(np.abs(error)) / 10,
        f[:, :6] / 10,
        loss[:, :6] / 10,
        dbe / 10,
        dbe % 1,
        heavy / 20,
        (loss.sum(1) - loss[:, 1]) / 20,
        heavy / max(whole.sum() - whole[1], 1),
        np.full(n, n / 20),
        np.full(n, float(negative)),
        root / root.sum(),
    ].astype("f4")


def _weight(g):
    """Bytes held by one cached structure, including a share for small objects."""
    if g is None or g.pieces is None:
        return 500
    return 5000 + sum(x.nbytes for x in g.pieces.values())


class Scissors:
    """Compare same-formula structures against one annotated spectrum."""

    # Pieces of a large ring system need megabytes, those of an acid almost none.
    CACHE = 400_000_000

    def __init__(self, weights):
        """`weights` holds one dictionary of arrays per trained network."""
        self.nets = weights
        self.graphs = OrderedDict()
        self.bytes = 0

    def warm(self, smiles, tick=None, limit=512):
        """Cut many structures together. Much faster than a few per ion.

        `tick` is called between blocks, so a long run can be cancelled.
        """
        new = [s for s in dict.fromkeys(smiles) if s not in self.graphs]
        for i in range(0, len(new), limit):
            if tick:
                tick()
            self._graphs(new[i : i + limit])

    def _graphs(self, smiles):
        out, new = [], []
        for s in smiles:
            if s in self.graphs:
                self.graphs.move_to_end(s)
            else:
                self.graphs[s] = graph(s)
                new.append(self.graphs[s])
            out.append(self.graphs[s])
        prepare(out)
        self.bytes += sum(map(_weight, new))
        while self.bytes > self.CACHE and self.graphs:
            self.bytes -= _weight(self.graphs.popitem(last=False)[1])
        return out

    def compare(self, smiles, ion, found, weight, error, negative):
        """Return a score per structure and the best cut for every peak.

        `found`, `weight` and `error` describe the peaks that have a formula.
        """
        graphs = self._graphs(smiles)
        peaks, many = len(weight), len(graphs)
        folded = np.zeros(peaks, np.uint64)
        for column, kind in FOLD.items():
            folded += found[:, column].astype(np.uint64) << np.uint64(7 * kind)
        usual = -1.0 if negative else 1.0
        # Candidate x peak: cost, bond kinds, hydrogens moved, atoms, options.
        best = np.zeros((many * peaks, 12))
        best[:, 0] = 99
        mask = np.zeros(many * peaks, np.uint64)
        easy = np.zeros((many * EASY, 4))
        easy_mask = np.zeros(many * EASY, np.uint64)
        order = np.argsort(folded, kind="stable")
        ranked = folded[order]
        for c, g in enumerate(graphs):
            if g is None:
                continue
            p = g.pieces
            lo = np.searchsorted(ranked, p["code"])
            count = np.searchsorted(ranked, p["code"], "right") - lo
            piece = np.repeat(np.arange(len(lo)), count)
            step = np.arange(len(piece)) - np.repeat(np.cumsum(count) - count, count)
            peak = order[lo[piece] + step]
            moved = found[peak, 1].astype(int) - p["hydrogens"][piece]
            ok = (moved <= 3) & (moved >= -6)
            piece, peak, moved = piece[ok], peak[ok], moved[ok]
            seen = np.bincount(piece, weight[peak], len(lo))
            if len(piece):
                cost = p["cost"][piece] + 0.5 * np.abs(moved - usual)
                o = np.lexsort((p["mask"][piece], np.rint(cost * 1000), peak))
                o = o[np.r_[True, peak[o][1:] != peak[o][:-1]]]
                row, q = c * peaks + peak[o], piece[o]
                best[row, 0] = cost[o]
                best[row, 1:9] = p["kinds"][q]
                best[row, 9] = moved[o]
                best[row, 10] = p["size"][q]
                best[row, 11] = np.bincount(peak, minlength=peaks)[peak[o]]
                mask[row] = p["mask"][q]
            # The pieces that should appear first, seen or not.
            full = np.uint64((1 << g.size) - 1)
            use = np.flatnonzero((p["size"] >= 3) & (p["mask"] != full))
            if len(use):
                price = np.rint(p["cost"][use] * 1000)
                o = np.lexsort((p["mask"][use], price, p["code"][use]))
                code = p["code"][use][o]
                first = np.flatnonzero(np.r_[True, code[1:] != code[:-1]])
                top = np.maximum.reduceat(seen[use][o], first)
                q = use[o[first]]
                pick = np.lexsort((p["mask"][q], np.rint(p["cost"][q] * 1000)))[:EASY]
                row, q = c * EASY + np.arange(len(pick)), q[pick]
                easy[row] = np.c_[np.ones(len(q)), p["cost"][q], top[pick], p["size"][q]]
                easy_mask[row] = p["mask"][q]
        score = self._judge(
            graphs, best, mask, easy, easy_mask, found, weight, error, ion, negative
        )
        return score, best.reshape(many, peaks, 12)

    def _judge(self, graphs, best, mask, easy, easy_mask, found, weight, error, ion, neg):
        many, peaks = len(graphs), len(weight)
        per_peak = np.tile(_peak_inputs(found, weight, error, ion, neg), (many, 1))
        x = best.astype("f4")
        ok = (x[:, 0] < 90).astype("f4")
        cost = np.minimum(x[:, 0], 12) * ok
        moved = np.zeros((len(x), 10), "f4")
        moved[np.arange(len(x)), (np.clip(x[:, 9], -6, 3) + 6).astype(int)] = ok
        inputs = np.c_[
            ok,
            cost / 5,
            np.exp(-cost / 2) * ok,
            np.exp(-cost) * ok,
            x[:, 1:9] / 2,
            moved,
            x[:, 10] / 20,
            np.log1p(x[:, 11]) / 3,
            per_peak,
        ].astype("f4")
        there, price, seen, size = easy.astype("f4").T
        hints = np.c_[
            there,
            price / 5,
            np.exp(-price / 2) * there,
            (seen > 0) * there,
            np.sqrt(seen),
            size / 20,
            there * peaks / 20,
            there * np.sqrt(weight).sum() / 3,
        ].astype("f4")
        whole = [i for i, g in enumerate(graphs) if g is not None]
        env = np.concatenate([graphs[i].env for i in whole] or [np.zeros((0, 3), int)])
        atoms = np.zeros(many + 1, int)
        atoms[1:] = np.cumsum([g.size if g else 0 for g in graphs])
        lists = [
            (*_members(graphs, atoms, m, k), _words(graphs, m, k))
            for m, k in ((mask, peaks), (easy_mask, EASY))
        ]
        total = np.zeros(many)
        for net in self.nets:
            near = net["e0"][env[:, 0]] + net["e1"][env[:, 1]] + net["e2"][env[:, 2]]
            sums = []
            for member, norm, words in lists:
                sums.append((member @ near) * norm)
                sums.append(net["cut"][words].sum(1))
            h = _gelu(np.c_[inputs, sums[0], sums[1]] @ net["f0w"].T + net["f0b"])
            h = _gelu(h @ net["f1w"].T + net["f1b"])
            r = (h @ net["f2w"].T + net["f2b"])[:, 0]
            t = _gelu(per_peak @ net["w0w"].T + net["w0b"])
            r = r * np.logaddexp(0, (t @ net["w1w"].T + net["w1b"])[:, 0])
            y = _gelu(np.c_[hints, sums[2], sums[3]] @ net["g0w"].T + net["g0b"])
            y = (y @ net["g1w"].T + net["g1b"])[:, 0] * there / 3
            total += r.reshape(many, peaks).sum(1) + y.reshape(many, EASY).sum(1)
        return total / max(len(self.nets), 1)


def _members(graphs, atoms, masks, each):
    """Sparse piece x atom membership for the whole candidate list."""
    rows, columns = [], []
    for i, g in enumerate(graphs):
        if g is not None:
            r, a = np.nonzero(_bits(masks[i * each : (i + 1) * each], g.size))
            rows.append(r + i * each)
            columns.append(a + atoms[i])
    r = np.concatenate(rows or [np.zeros(0, int)])
    a = np.concatenate(columns or [np.zeros(0, int)])
    shape = (len(masks), int(atoms[-1]))
    size = np.bincount(r, minlength=len(masks))
    norm = (1 / np.sqrt(np.maximum(size, 1))).astype("f4")[:, None]
    return csr_matrix((np.ones(len(r), "f4"), (r, a)), shape=shape), norm


def _words(graphs, masks, each):
    """Hashed identity of up to six cut bonds per piece, zero-padded."""
    out = np.zeros((len(masks), CUTS), int)
    for i, g in enumerate(graphs):
        if g is None:
            continue
        inside = _bits(masks[i * each : (i + 1) * each], g.size)
        start, stop, word, _ = g.cut
        crossing = inside[:, start] & ~inside[:, stop]
        place = np.cumsum(crossing, 1) - 1
        r, c = np.nonzero(crossing & (place < CUTS))
        out[i * each + r, place[r, c]] = word[c]
    return out
