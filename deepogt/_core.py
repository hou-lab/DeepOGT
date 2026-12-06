"""Feature computation for the shipped predictors.

The models consume an ordered list of descriptor codes.  A descriptor is a
small integer tuple that selects one statistic; the code -> statistic table
travels inside the sealed model blob, so this module only implements the
generic estimators (proteome composition, k-mer frequency, rRNA/tRNA GC,
reference-label transfer, ribosomal composition).
"""

from __future__ import annotations

import json
import re
import struct
from collections import Counter

import numpy as np

AA = "ACDEFGHIKLMNPQRSTVWY"
AA_IDX = {a: i for i, a in enumerate(AA)}
KD = {
    "A": 1.8, "R": -4.5, "N": -3.5, "D": -3.5, "C": 2.5, "Q": -3.5, "E": -3.5,
    "G": -0.4, "H": -3.2, "I": 4.5, "L": 3.8, "K": -3.9, "M": 1.9, "F": 2.8,
    "P": -1.6, "S": -0.8, "T": -0.7, "W": -0.9, "Y": -1.3, "V": 4.2,
}
CHARGED = set("EKDRH")
POLAR = set("QNST")
STOP = "*"

KIND_DP = 0
KIND_LEN_Q05 = 1
KIND_IVYWREL = 2
KIND_CHARGED = 3
KIND_CHARGED_OVER_POLAR = 4
KIND_GRAVY = 5
KIND_SER_THR = 6
KIND_KMER = 7
KIND_RNA_GC2 = 8
KIND_TRNA_GC = 9
KIND_RRNA16S_GC = 10
KIND_RRNA23S_GC = 11
KIND_TRNA_SCORE = 12
KIND_F_FREQ = 13
KIND_F_PA = 14
KIND_RIBO_AA = 15

_COMPLEMENT = str.maketrans("ACGT", "TGCA")
_BASE = {"A": 0, "C": 1, "G": 2, "T": 3}


class FeatureError(RuntimeError):
    pass


def encode_kmer(word: str) -> int:
    code = 0
    for ch in word.upper():
        code = code * 4 + _BASE[ch]
    return code


def decode_kmer(code: int, k: int) -> str:
    chars = []
    for _ in range(k):
        chars.append("ACGT"[code & 3])
        code >>= 2
    return "".join(reversed(chars))


def read_fasta(path):
    """Return (id, sequence) pairs; the id is the first whitespace token."""
    records = []
    name, chunks = None, []
    with open(path, "r", errors="replace") as handle:
        for line in handle:
            line = line.rstrip("\n\r")
            if line.startswith(">"):
                if name is not None:
                    records.append((name, "".join(chunks)))
                head = line[1:].strip()
                name, chunks = (head.split()[0] if head else ""), []
            elif name is not None:
                chunks.append(line.strip())
    if name is not None:
        records.append((name, "".join(chunks)))
    if not records:
        raise FeatureError("no sequences found in %s" % path)
    return records


def _clean(seq: str) -> str:
    s = seq.upper().replace("-", "").replace(".", "")
    return "".join(ch for ch in s if ch.isalpha() and ch != "X")


class Proteome:
    __slots__ = ("aa", "dp", "lens", "total", "tot_dp")

    def __init__(self, seqs):
        seqs = [s for s in seqs if len(s) >= 30]
        if not seqs:
            raise FeatureError("no protein longer than 30 residues")
        aa = Counter()
        dp = Counter()
        lens = []
        for raw in seqs:
            lens.append(len(raw))
            s = "".join(ch for ch in _clean(raw).rstrip(STOP) if ch in AA)
            if not s:
                continue
            aa.update(s)
            dp.update(a + b for a, b in zip(s, s[1:]))
        total = sum(aa.values())
        if not total:
            raise FeatureError("empty proteome after filtering")
        self.aa = aa
        self.dp = dp
        self.lens = np.asarray(lens, dtype=np.float64)
        self.total = float(total)
        self.tot_dp = float(sum(dp.values()) or 1)

    def value(self, kind, a=0, b=0):
        if kind == KIND_DP:
            return self.dp.get(AA[a] + AA[b], 0) / self.tot_dp
        if kind == KIND_LEN_Q05:
            return float(np.percentile(self.lens, 5))
        if kind == KIND_IVYWREL:
            return sum(self.aa.get(c, 0) for c in "IVYWREL") / self.total
        if kind == KIND_CHARGED:
            return sum(self.aa.get(c, 0) for c in CHARGED) / self.total
        if kind == KIND_CHARGED_OVER_POLAR:
            polar = sum(self.aa.get(c, 0) for c in POLAR) / self.total
            charged = sum(self.aa.get(c, 0) for c in CHARGED) / self.total
            return charged / polar if polar else 0.0
        if kind == KIND_GRAVY:
            return sum(self.aa.get(c, 0) * KD[c] for c in AA) / self.total
        if kind == KIND_SER_THR:
            return (self.aa.get("S", 0) + self.aa.get("T", 0)) / self.total
        raise FeatureError("unknown proteome descriptor %r" % (kind,))


class Genome:
    """Double-stranded count of the DNA words the model asks for."""

    def __init__(self, fasta_path, kmers=()):
        self.counts = {}
        self.total = 0
        if not kmers:
            return
        seq = ""
        for _, s in read_fasta(fasta_path):
            seq += s.upper()
        seq = "".join(ch for ch in seq if ch in "ACGT")
        k = max(len(decode_kmer(code, 6)) for code in kmers)
        total = max(len(seq) - k + 1, 1)
        self.total = total
        wanted = {}
        for code in kmers:
            word = decode_kmer(code, k)
            rev = word.translate(_COMPLEMENT)[::-1]
            wanted[word] = wanted.get(word, 0) + 1
            wanted[rev] = wanted.get(rev, 0) + 1
        for word in wanted:
            self.counts[word] = sum(1 for _ in re.finditer("(?=%s)" % word, seq))

    def value(self, code):
        word = decode_kmer(code, 6)
        rev = word.translate(_COMPLEMENT)[::-1]
        hits = self.counts.get(word, 0) + self.counts.get(rev, 0)
        return hits / max(self.total, 1)


def _gc(seq: str) -> float:
    s = seq.upper()
    return (s.count("G") + s.count("C")) / len(s) if s else 0.0


def _records(path):
    try:
        return [seq for _, seq in read_fasta(path)]
    except (FeatureError, FileNotFoundError):
        return []


def _rrna_types(gff_path):
    labels = []
    if not gff_path:
        return labels
    try:
        text = open(gff_path, "r", errors="replace").read()
    except FileNotFoundError:
        return labels
    type_re = re.compile(r"(5S|16S|23S)", re.IGNORECASE)
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        m = type_re.search(line)
        labels.append(m.group(1).upper() if m else "")
    return labels


class Rna:
    def __init__(self, rrna_fa, trna_fa, trna_out=None, rrna_gff=None):
        self.rrna = _records(rrna_fa) if rrna_fa else []
        self.trna = _records(trna_fa) if trna_fa else []
        labels = _rrna_types(rrna_gff)
        self.labels = (labels + [""] * len(self.rrna))[: len(self.rrna)]
        self.score = 0.0
        if trna_out:
            try:
                lines = open(trna_out, "r", errors="replace").read().splitlines()
            except FileNotFoundError:
                lines = []
            vals = []
            for line in lines:
                parts = line.split()
                if len(parts) >= 9:
                    try:
                        vals.append(float(parts[8]))
                    except ValueError:
                        pass
            self.score = float(np.mean(vals)) if vals else 0.0

    def value(self, kind):
        if kind == KIND_RNA_GC2:
            top = sorted(self.rrna, key=len, reverse=True)[:6]
            top_t = self.trna[:60]
            nr = sum(len(s) for s in top)
            nt = sum(len(s) for s in top_t)
            if nr + nt:
                return (sum(_gc(s) * len(s) for s in top)
                        + sum(_gc(s) * len(s) for s in top_t)) / (nr + nt)
            return 0.0
        if kind == KIND_TRNA_GC:
            return float(np.mean([_gc(s) for s in self.trna])) if self.trna else 0.0
        if kind == KIND_RRNA16S_GC:
            vals = [_gc(s) for s, tag in zip(self.rrna, self.labels) if tag == "16S"]
            return float(np.mean(vals)) if vals else 0.0
        if kind == KIND_RRNA23S_GC:
            vals = [_gc(s) for s, tag in zip(self.rrna, self.labels) if tag == "23S"]
            return float(np.mean(vals)) if vals else 0.0
        if kind == KIND_TRNA_SCORE:
            return self.score
        raise FeatureError("unknown rna descriptor %r" % (kind,))


_AA_MASK = np.zeros(256, dtype=bool)
for _base in AA:
    _AA_MASK[ord(_base)] = True
_AA_CODE = np.full(256, -1, dtype=np.int16)
for _i, _base in enumerate(AA):
    _AA_CODE[ord(_base)] = _i


class Annotation:
    """Weighted reference-label transfer for one proteome.

    ``ref_weights`` maps a reference hit id to a list of ``(term_code, weight)``
    pairs and ``ref_ribo`` maps the same ids to the ribosomal member fraction.
    Frequency values are normalised by the number of proteins that had at least
    one reference hit (the training-time convention).
    """

    def __init__(self, hits_path, proteins_path, ref_weights, ref_ribo, n_terms):
        self.n_hit = 0
        self.term_counts = [0.0] * int(n_terms)
        self.ribo_counts = np.zeros(20, dtype=np.float64)
        self._load(hits_path, proteins_path, ref_weights, ref_ribo)

    def _load(self, hits_path, proteins_path, ref_weights, ref_ribo):
        ribo_queries = {}
        with open(hits_path, "r", errors="replace") as handle:
            for line in handle:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 2:
                    continue
                query, subject = parts[0], parts[1]
                if query == subject:
                    continue
                weights = ref_weights.get(subject)
                if weights is None:
                    continue
                self.n_hit += 1
                for code, w in weights:
                    self.term_counts[code] += w
                w = ref_ribo.get(subject)
                if w:
                    ribo_queries[query] = w
        if not ribo_queries:
            return
        for name, seq in read_fasta(proteins_path):
            w = ribo_queries.get(name)
            if not w:
                continue
            units = np.frombuffer(seq.upper().encode(), dtype=np.uint8)
            codes = _AA_CODE[units]
            codes = codes[codes >= 0]
            if not codes.size:
                continue
            self.ribo_counts += w * np.bincount(codes, minlength=20).astype(np.float64)

    def value(self, kind, fam=0, term=0, aa=0):
        if kind == KIND_F_FREQ:
            return self.term_counts[int(term)] / max(self.n_hit, 1)
        if kind == KIND_F_PA:
            return 1.0 if self.term_counts[int(term)] > 0 else 0.0
        if kind == KIND_RIBO_AA:
            total = float(self.ribo_counts.sum())
            return float(self.ribo_counts[int(aa)] / total) if total > 0 else 0.0
        raise FeatureError("unknown annotation descriptor %r" % (kind,))


def build_vector(descriptors, proteome, genome, rna, ann=None):
    """Evaluate descriptors in order and return a float64 design row."""
    out = np.empty(len(descriptors), dtype=np.float64)
    for i, desc in enumerate(descriptors):
        kind = desc[0]
        if kind <= KIND_SER_THR:
            out[i] = proteome.value(kind, desc[1], desc[2])
        elif kind == KIND_KMER:
            out[i] = genome.value(desc[1])
        elif KIND_RNA_GC2 <= kind <= KIND_TRNA_SCORE:
            out[i] = rna.value(kind)
        elif kind in (KIND_F_FREQ, KIND_F_PA):
            if ann is None:
                raise FeatureError("reference annotation features are not available in v1 models")
            out[i] = ann.value(kind, desc[1], desc[2])
        elif kind == KIND_RIBO_AA:
            if ann is None:
                raise FeatureError("reference annotation features are not available in v1 models")
            out[i] = ann.value(kind, 0, 0, desc[1])
        else:
            raise FeatureError("unknown descriptor")
    if not np.all(np.isfinite(out)):
        raise FeatureError("non-finite feature value")
    return out
