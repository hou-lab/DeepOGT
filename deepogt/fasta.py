"""Basic, streaming checks for nucleotide assemblies."""
import gzip
import hashlib
from pathlib import Path

MIN_CALLED_BASES = 1000
UNAMBIGUOUS = b"ACGT"
IUPAC = b"ACGTRYSWKMBDHVN"


class _DigestReader:
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size=-1):
        data = self.stream.read(size)
        self.digest.update(data)
        return data

    def readline(self, size=-1):
        data = self.stream.readline(size)
        self.digest.update(data)
        return data

    def __iter__(self):
        return self

    def __next__(self):
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    def seek(self, offset):
        return self.stream.seek(offset)

    def tell(self):
        return self.stream.tell()


def inspect_assembly(path):
    """Return counts after checking FASTA structure, alphabet and complexity."""
    path = Path(path)
    with path.open("rb") as probe:
        compressed = probe.read(2) == b"\x1f\x8b"
        probe.seek(0)
        reader = _DigestReader(probe)
        stream = gzip.GzipFile(fileobj=reader, mode="rb") if compressed else reader
        contigs = bases = called = contig_bases = 0
        counts = {base: 0 for base in UNAMBIGUOUS}
        for line_number, line in enumerate(stream, 1):
            line = line.strip()
            if not line:
                continue
            if line.startswith(b">"):
                if not line[1:].strip() or (contigs and not contig_bases):
                    raise ValueError("%s: empty FASTA header or contig at line %d" % (path, line_number))
                contigs += 1
                contig_bases = 0
                continue
            if not contigs:
                raise ValueError("%s: sequence precedes the FASTA header at line %d" % (path, line_number))
            sequence = line.upper()
            if sequence.translate(None, IUPAC):
                raise ValueError("%s: non-IUPAC DNA character at line %d" % (path, line_number))
            bases += len(sequence)
            contig_bases += len(sequence)
            line_called = 0
            for base in UNAMBIGUOUS:
                count = sequence.count(bytes((base,)))
                counts[base] += count
                line_called += count
            called += line_called
    if not contig_bases:
        raise ValueError("%s: FASTA has no sequence or ends with an empty contig" % path)
    if called < MIN_CALLED_BASES:
        raise ValueError("%s: expected at least %d A/C/G/T bases; found %d" %
                         (path, MIN_CALLED_BASES, called))
    present = sum(value > 0 for value in counts.values())
    largest = max(counts.values()) / called
    if present < 3 or largest > 0.95:
        raise ValueError("%s: low-complexity sequence is not suitable for OGT prediction" % path)
    return {"contigs": contigs, "bases": bases, "called": called,
            "unambiguous_bases": called, "sha256": reader.digest.hexdigest()}
