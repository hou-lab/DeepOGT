"""Gene calling and RNA detection for one assembly.

Everything happens inside a caller-provided workspace. The three external
programs (prodigal, barrnap, tRNAscan-SE) are ordinary command line tools; their
file names below are internal to the workspace and never surface to the user.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

GENOME = "assembly.fna"
PROTEINS = "proteins.faa"
CDS = "coding.fna"
GENES = "genes.gff"
RRNA_FA = "rrna.fna"
RRNA_GFF = "rrna.gff"
TRNA_FA = "trna.fna"
TRNA_GFF = "trna.gff"
TRNA_OUT = "trna.out"


class AnnotateError(RuntimeError):
    pass


def _tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise AnnotateError(
            "required program %r is not on PATH; activate the deepogt environment "
            "(see README) or install it with conda" % name)
    return path


def _run(cmd, cwd, log, timeout=3600, stdout_path=None):
    with open(log, "a") as handle:
        handle.write("$ " + " ".join(cmd) + "\n")
        handle.flush()
        if stdout_path is None:
            proc = subprocess.run(cmd, cwd=cwd, stdout=handle, stderr=subprocess.STDOUT,
                                  timeout=timeout, check=False)
        else:
            with open(stdout_path, "w") as stdout_handle:
                proc = subprocess.run(cmd, cwd=cwd, stdout=stdout_handle,
                                      stderr=subprocess.STDOUT, timeout=timeout, check=False)
    return proc.returncode


def genome_stats(fasta_path):
    lengths = []
    total = 0
    current = 0
    with open(fasta_path, "r", errors="replace") as handle:
        for line in handle:
            if line.startswith(">"):
                if current:
                    lengths.append(current)
                current = 0
            else:
                current += len(line.strip())
    if current:
        lengths.append(current)
    if not lengths:
        raise AnnotateError("no sequences found in the assembly file")
    lengths.sort(reverse=True)
    total = sum(lengths)
    cum = 0
    n50 = 0
    for length in lengths:
        cum += length
        if cum >= total / 2:
            n50 = length
            break
    return {"n_contigs": len(lengths), "total_bp": total, "n50": n50,
            "max_contig": lengths[0]}


def call_genes(genome_path, workdir, log_path):
    """Run prodigal, barrnap and tRNAscan-SE and return the product paths."""
    stats = genome_stats(genome_path)
    mode = "single" if (stats["n50"] >= 50000 and stats["n_contigs"] <= 200) else "meta"
    prodigal = _tool("prodigal")
    barrnap = _tool("barrnap")
    trnascan = _tool("tRNAscan-SE")
    rc = _run([prodigal, "-i", GENOME, "-a", PROTEINS, "-d", CDS, "-f", "gff",
               "-o", GENES, "-p", mode, "-q"], workdir, log_path)
    if rc != 0 or not os.path.isfile(os.path.join(workdir, PROTEINS)):
        raise AnnotateError("gene prediction failed for this assembly")
    try:
        rc = _run([barrnap, "--quiet", "--threads", "1", "--outseq", RRNA_FA, GENOME],
                  workdir, log_path, stdout_path=os.path.join(workdir, RRNA_GFF))
    except subprocess.TimeoutExpired as exc:
        raise AnnotateError("rRNA prediction timed out for this assembly") from exc
    if rc != 0:
        raise AnnotateError("rRNA prediction failed for this assembly")
    for stale in (TRNA_FA, TRNA_GFF, TRNA_OUT):
        path = os.path.join(workdir, stale)
        if os.path.exists(path):
            os.remove(path)
    rc = _run([trnascan, "-G", "-q", "-Q", "-o", TRNA_OUT, "-f", TRNA_GFF,
               "-a", TRNA_FA, GENOME], workdir, log_path)
    if rc != 0 and "error" in _tail(log_path).lower():
        raise AnnotateError("tRNA prediction failed for this assembly")
    return {"proteins": os.path.join(workdir, PROTEINS),
            "genome": genome_path,
            "rrna_fa": os.path.join(workdir, RRNA_FA),
            "rrna_gff": os.path.join(workdir, RRNA_GFF),
            "trna_fa": os.path.join(workdir, TRNA_FA),
            "trna_gff": os.path.join(workdir, TRNA_GFF),
            "trna_out": os.path.join(workdir, TRNA_OUT),
            "stats": stats}


def _tail(path, n=40):
    try:
        with open(path, "r", errors="replace") as handle:
            return "".join(handle.readlines()[-n:])
    except OSError:
        return ""


def thread_environment(threads: int) -> dict:
    """Pin the BLAS/OpenMP pools so a run never exceeds the requested budget."""
    n = str(max(1, int(threads)))
    return {"OMP_NUM_THREADS": n, "MKL_NUM_THREADS": n, "OPENBLAS_NUM_THREADS": n,
            "NUMEXPR_NUM_THREADS": n, "VECLIB_MAXIMUM_THREADS": n,
            "PYTHONHASHSEED": "0"}


def apply_thread_environment(threads: int):
    for key, value in thread_environment(threads).items():
        os.environ[key] = value


def cleanup_workspace(workdir):
    shutil.rmtree(workdir, ignore_errors=True)


def warn(message):
    print(message, file=sys.stderr)
