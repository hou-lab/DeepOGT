"""End-to-end scoring of assemblies without external reference databases.

One call takes a FASTA assembly and returns the predicted temperature. All tool
products stay inside a temporary directory that is removed before the call
returns. The v1 models use only features computable from the input assembly.
"""
from __future__ import annotations

import csv
import gzip
import os
import shutil
import tempfile
import time
import traceback
from pathlib import Path

from . import _annotate, _core, _model

MAX_THREADS = 40
ESM_DIR = "models/esm2_t33_650M_UR50D"
FASTA_SUFFIXES = (".fna", ".fa", ".fasta", ".fas")
SIDECAR_SUFFIXES = ("_cds_from_genomic.fna", "_rna.fna", "_protein.faa",
                    "_translated_cds.faa", "_rna_from_genomic.fna")


class PipelineError(RuntimeError):
    pass


def _home() -> Path:
    return _model.home_dir()


def gpu_available() -> bool:
    try:
        import torch
    except ImportError:
        return False
    try:
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def resolve_mode(mode: str = "auto") -> str:
    have = _model.available_modes()
    if mode in ("gpu", "cpu"):
        if mode not in have:
            raise PipelineError("predictor %r is not installed" % mode)
        return mode
    if "gpu" in have and gpu_available():
        return "gpu"
    if "cpu" in have:
        return "cpu"
    if "gpu" in have:
        return "gpu"
    raise PipelineError("no predictor is installed")


def _slug(path: Path) -> str:
    name = path.name
    for suffix in (".gz", ".fasta", ".fa", ".fna", ".fas", ".ffn", ".fasta.txt"):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
    return name or "assembly"


def _is_assembly(path: Path) -> bool:
    name = path.name.lower()
    if name.endswith(".gz"):
        name = name[:-3]
    if not name.endswith(FASTA_SUFFIXES):
        return False
    return not name.endswith(SIDECAR_SUFFIXES)


def _prepare_input(path: Path, workdir: Path) -> Path:
    """Stage the assembly, detecting gzip by content rather than suffix."""
    target = workdir / _annotate.GENOME
    with path.open("rb") as handle:
        compressed = handle.read(2) == b"\x1f\x8b"
    if compressed:
        with gzip.open(path, "rb") as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
    else:
        os.symlink(str(path.resolve()), str(target))
    return target


def predict_assembly(assembly: str | Path, mode: str = "auto", threads: int = 8,
                     device: str = "auto", batch_size: int = 4,
                     keep_statistics: bool = True) -> dict:
    """Score one assembly and return ``{"id", "ogt", ...}``."""
    path = Path(assembly).expanduser()
    if not path.is_file():
        raise PipelineError("input file not found: %s" % path)
    threads = max(1, min(int(threads), MAX_THREADS))
    _annotate.apply_thread_environment(threads)
    home = _home()
    resolved = resolve_mode(mode)
    predictor = _model.get_predictor(resolved, num_threads=threads)
    workdir = Path(tempfile.mkdtemp(prefix=".deepogt-work-", dir=None))
    log_path = workdir / "pipeline.log"
    started = time.time()
    try:
        genome_path = _prepare_input(path, workdir)
        products = _annotate.call_genes(genome_path, str(workdir), str(log_path))
        proteins = [seq for _, seq in _core.read_fasta(products["proteins"])]
        proteome = _core.Proteome(proteins)
        kmers = [d[1] for d in predictor.descriptors if d[0] == _core.KIND_KMER]
        genome_ctx = _core.Genome(genome_path, kmers)
        rna_ctx = _core.Rna(products["rrna_fa"], products["trna_fa"],
                            products["trna_out"], products["rrna_gff"])
        row = _core.build_vector(predictor.descriptors, proteome, genome_ctx, rna_ctx)
        plm = None
        if predictor.uses_embedding:
            plm = _embed(home, products["proteins"], device=device, batch_size=batch_size,
                         threads=threads)
        value = predictor.score(row, plm)
        out = {"id": _slug(path), "ogt": float(value), "mode": resolved,
               "seconds": round(time.time() - started, 2)}
        if keep_statistics:
            stats = products["stats"]
            out["n_contigs"] = int(stats["n_contigs"])
            out["total_bp"] = int(stats["total_bp"])
            out["n_proteins"] = len(proteins)
            out["warnings"] = _warnings(stats, len(proteins))
        return out
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


_EMBEDDER = {}


def _embedder(home: Path, device: str, batch_size: int):
    from .embedding import EsmEmbedder
    key = (str(home), str(device), int(batch_size))
    if key not in _EMBEDDER:
        model_dir = home / ESM_DIR
        if not model_dir.is_dir():
            raise PipelineError("the bundled protein language model folder is missing")
        _EMBEDDER[key] = EsmEmbedder(model_dir, device=device, batch_size=batch_size)
    return _EMBEDDER[key]


def _embed(home: Path, proteins_path: str, device: str, batch_size: int, threads: int):
    from .embedding import Projector, read_sequences
    seqs = read_sequences(proteins_path)
    hidden = _embedder(home, device, batch_size).embed(seqs)
    projector = Projector(home / "resources" / "plm_encoder.npz")
    return projector.species_vector(hidden)


def _warnings(stats, n_proteins):
    out = []
    if stats["total_bp"] < 1_000_000:
        out.append("assembly is small (%.2f Mbp); a MAG or partial genome lowers reliability"
                   % (stats["total_bp"] / 1e6))
    if stats["n_contigs"] > 2000:
        out.append("highly fragmented assembly (%d contigs)" % stats["n_contigs"])
    if stats["n50"] and stats["n50"] < 5000:
        out.append("short N50 (%d bp)" % stats["n50"])
    if n_proteins < 800:
        out.append("only %d proteins; predictions are noisy below ~1,000" % n_proteins)
    return out


def predict_many(paths, mode: str = "auto", threads: int = 8, device: str = "auto",
                 batch_size: int = 4, progress=None) -> list:
    """Score several assemblies sequentially (the ESM-2 step owns the GPU)."""
    results = []
    for i, path in enumerate(paths, 1):
        try:
            row = predict_assembly(path, mode=mode, threads=threads, device=device,
                                   batch_size=batch_size)
        except Exception as exc:  # keep going on a single bad assembly
            row = {"id": _slug(Path(path)), "ogt": None, "error": str(exc)}
            if os.environ.get("DEEPOGT_DEBUG"):
                traceback.print_exc()
        results.append(row)
        if progress is not None:
            progress(i, len(paths), row)
    return results


def _csv_cell(value) -> str:
    text = "" if value is None else str(value)
    if text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def write_csv(rows, path) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = ["assembly", "ogt", "n_contigs", "total_bp", "n_proteins", "warnings"]
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\r\n")
        writer.writeheader()
        for row in sorted(rows, key=lambda item: item.get("assembly", item.get("id"))):
            writer.writerow({"assembly": _csv_cell(row.get("assembly", row.get("id"))),
                             "ogt": "%.4f" % float(row["ogt"]),
                             "n_contigs": row.get("n_contigs", ""),
                             "total_bp": row.get("total_bp", ""),
                             "n_proteins": row.get("n_proteins", ""),
                             "warnings": _csv_cell("; ".join(row.get("warnings", [])))})
    return target


def collect_assemblies(target, recursive: bool = False) -> list:
    target = Path(target).expanduser()
    if target.is_file():
        return [target]
    if not target.is_dir():
        raise PipelineError("input path not found: %s" % target)
    candidates = target.rglob("*") if recursive else target.iterdir()
    return sorted(p for p in candidates if p.is_file() and _is_assembly(p))
