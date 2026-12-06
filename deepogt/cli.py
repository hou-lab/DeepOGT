"""Command line interface for deepogt."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .fasta import inspect_assembly

REQUIRED_TOOLS = ("prodigal", "barrnap", "tRNAscan-SE", "diamond")
TOOL_PROBES = {"prodigal": ["-v"], "barrnap": ["--version"],
               "tRNAscan-SE": ["-h"], "diamond": ["--version"]}
CODE_RESOURCES = ("bin/deepogt", "install.sh", "deepogt/__init__.py", "deepogt/__main__.py",
                  "deepogt/cli.py", "deepogt/fasta.py", "deepogt/embedding.py",
                  "deepogt/_annotate.py", "deepogt/_core.py", "deepogt/_model.py",
                  "deepogt/_pipeline.py")
COMMON_RESOURCES = ()
GPU_RESOURCES = ("resources/plm_encoder.npz",) + tuple(
    "models/esm2_t33_650M_UR50D/" + name
    for name in ("model.safetensors", "config.json", "vocab.txt", "tokenizer_config.json",
                 "special_tokens_map.json")
)
FASTA_SUFFIXES = {".fna", ".fa", ".fasta", ".fas"}
_HASH_CACHE = {}
_DIGEST_CACHE = None


def _digest_cache_path():
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "deepogt" / "sha256.json"


def _load_digest_cache():
    global _DIGEST_CACHE
    if _DIGEST_CACHE is None:
        try:
            _DIGEST_CACHE = json.loads(_digest_cache_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _DIGEST_CACHE = {}
    return _DIGEST_CACHE


def _file_digest(path, force=False):
    path = Path(path)
    stat = path.stat()
    key = "%s:%d:%d" % (path.resolve(), stat.st_size, stat.st_mtime_ns)
    cache = _load_digest_cache()
    if not force and key in cache:
        _HASH_CACHE[key] = cache[key]
    if key not in _HASH_CACHE:
        _HASH_CACHE[key] = file_sha256(path)
        try:
            _digest_cache_path().parent.mkdir(parents=True, exist_ok=True)
            temporary = _digest_cache_path().with_suffix(".tmp")
            temporary.write_text(json.dumps(_HASH_CACHE), encoding="utf-8")
            os.replace(temporary, _digest_cache_path())
        except OSError:
            pass
    return _HASH_CACHE[key]


def _fmt_temp(value):
    return "%.2f" % value


def _quiet():
    return os.environ.get("DEEPOGT_QUIET") == "1"


def _warn(message):
    print("warning: " + message, file=sys.stderr, flush=True)


def _resolve_threads(value):
    from ._pipeline import MAX_THREADS
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = 8
    resolved = max(1, min(n, MAX_THREADS))
    if resolved != n:
        _warn("threads must be 1-%d; using %d instead of %s" % (MAX_THREADS, resolved, value))
    return resolved


def _batch_size(value):
    n = int(value)
    if n < 1:
        _warn("batch size must be positive; using 1 instead of %s" % value)
    return max(1, n)


def _resolve_mode(value):
    if value not in ("auto", "cpu", "gpu"):
        raise ValueError("unknown predictor mode: %s" % value)
    return value


def _slug(path):
    from . import _pipeline
    return _pipeline._slug(Path(path))


def _assembly_id(path, id_from="filename"):
    path = Path(path)
    if id_from == "accession":
        match = re.search(r"(?:GCF|GCA|GCM)_\d+\.\d+", path.name)
        if match:
            return match.group(0)
    return _slug(path)


def _collect_assemblies(target, recursive=False):
    from . import _pipeline
    target = Path(target).expanduser()
    if not target.exists():
        raise ValueError("input does not exist or is not a file/directory: %s" % target)
    paths = _pipeline.collect_assemblies(target, recursive=recursive)
    if not paths:
        raise ValueError("no FASTA assemblies found in %s" % target)
    return paths


def _csv_cell(value):
    from . import _pipeline
    return _pipeline._csv_cell(value)


def _write_csv(rows, path):
    from . import _pipeline
    return _pipeline.write_csv(rows, path)


def file_sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _manifest(home):
    checksums = {}
    with (Path(home) / "resources/SHA256SUMS").open(encoding="utf-8") as stream:
        for line in stream:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            digest, name = line.split(maxsplit=1)
            checksums[name] = digest
    code_manifest = Path(home) / "resources/CODE_SHA256SUMS"
    if code_manifest.exists():
        for line in code_manifest.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                digest, name = line.split(maxsplit=1)
                checksums[name] = digest
    return checksums


def _resource_errors(home, required, force=False):
    checksums = _manifest(home)
    for name in required:
        if name not in checksums:
            yield "%s is absent from the checksum manifest" % name
            continue
        try:
            actual = _file_digest(Path(home) / name, force=force)
        except OSError as exc:
            yield str(exc)
            continue
        if actual != checksums[name]:
            yield "%s failed SHA-256 verification" % name


def _resource_digests(home, required):
    checksums = _manifest(home)
    result = {}
    for name in required:
        path = Path(home) / name
        result[name] = {"sha256": _file_digest(path),
                        "manifest_sha256": checksums.get(name),
                        "verification": "sha256"}
    return result


def _probe_tools():
    result, ok = {}, True
    for tool, args in TOOL_PROBES.items():
        executable = shutil.which(tool)
        if not executable:
            result[tool] = {"path": None, "ready": False, "error": "not found"}
            ok = False
            continue
        try:
            proc = subprocess.run([executable, *args], capture_output=True, text=True, timeout=15)
            output = (proc.stdout or proc.stderr).strip().splitlines()
            ready = proc.returncode == 0 and bool(output) and "Can't locate" not in output[0]
            result[tool] = {"path": executable, "ready": ready,
                            "version": output[0] if output else "",
                            "returncode": proc.returncode}
        except (OSError, subprocess.TimeoutExpired) as exc:
            result[tool] = {"path": executable, "ready": False, "error": str(exc)}
        ok = ok and result[tool]["ready"]
    return result, ok


def _preflight_output(target, report_path):
    for label, path in (("output", target), ("run report", report_path)):
        if path is None:
            continue
        if path.exists() and path.is_dir():
            raise ValueError("%s must be a file, not a directory: %s" % (label, path))
        parent = path.parent
        try:
            parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=parent):
                pass
        except OSError as exc:
            raise ValueError("%s directory is not writable: %s (%s)" % (label, parent, exc)) from exc


def _write_report(path, report):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".deepogt-report-", dir=path.parent) as directory:
        temporary = Path(directory) / "run.json"
        temporary.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        os.replace(temporary, path)


def _quality_failures(record):
    n_proteins = record.get("n_proteins")
    if n_proteins is not None and n_proteins < 100:
        return "only %s predicted proteins; low-quality assembly requires --allow-low-quality" % n_proteins
    return None


def _predict(input_path, output, threads, mode, batch_size, quiet=False, strict=False,
             run_report=None, recursive=False, id_from="filename", resume=False,
             allow_low_quality=False, verify_resources=False):
    from . import _model, _pipeline
    started = time.monotonic()
    started_at = datetime.now(timezone.utc).isoformat()
    mode = _resolve_mode(mode)
    paths = _collect_assemblies(input_path, recursive=recursive)
    expected = {}
    for path in paths:
        assembly = _assembly_id(path, id_from)
        if assembly in expected:
            raise ValueError("duplicate assembly ID %s: %s and %s" % (assembly, expected[assembly], path))
        expected[assembly] = path
    tools, tools_ok = _probe_tools()
    if not tools_ok:
        broken = [name for name, value in tools.items() if not value.get("ready")]
        detail = "; ".join("%s: %s" % (name, tools[name].get("error") or tools[name].get("version") or "not ready")
                           for name in broken)
        raise RuntimeError("required program(s) are not ready: %s (run ./install.sh)" % detail)
    if mode == "gpu" and not _pipeline.gpu_available():
        raise RuntimeError("GPU prediction requires an available CUDA device")
    mode = _resolve_mode(_pipeline.resolve_mode(mode))
    target = Path(output).expanduser() if output else Path("ogt_predictions.csv")
    report_path = Path(run_report).expanduser() if run_report else None
    input_names = {Path(path).resolve() for path in paths}
    if target.resolve() in input_names:
        raise RuntimeError("output must be a file distinct from input assemblies: %s" % target)
    if report_path and (report_path.resolve() in input_names | {target.resolve()}):
        raise RuntimeError("run report must be a separate file: %s" % report_path)
    _preflight_output(target, report_path)
    home = Path(_model.home_dir())
    resources = CODE_RESOURCES + ("resources/model_%s.json.gz" % mode,) + COMMON_RESOURCES + (GPU_RESOURCES if mode == "gpu" else ())
    resource_errors = list(_resource_errors(home, resources, force=verify_resources))
    if resource_errors:
        raise RuntimeError("; ".join(resource_errors))
    resource_digests = _resource_digests(home, resources)

    previous = {}
    if resume and report_path and report_path.exists():
        try:
            old = json.loads(report_path.read_text(encoding="utf-8"))
            old_output = Path(old.get("output", ""))
            signature_matches = (old.get("software_version") == __version__ and
                                 old.get("resource_sha256") == resource_digests)
            if (signature_matches and old.get("output_sha256") and old_output.exists() and
                    file_sha256(old_output) == old["output_sha256"]):
                previous = {r["assembly"]: r for r in old.get("assemblies", []) if "ogt" in r}
        except (OSError, ValueError, KeyError, TypeError):
            previous = {}

    records, ready = {}, []
    for assembly, path in expected.items():
        record = records[assembly] = {"assembly": assembly, "input": str(path)}
        try:
            record["fasta"] = inspect_assembly(path)
            record["input_sha256"] = record["fasta"]["sha256"]
        except (OSError, EOFError, ValueError, zlib.error) as exc:
            record["error"] = str(exc)
            continue
        old = previous.get(assembly)
        if (old and old.get("input_sha256") == record["input_sha256"] and
                old.get("mode") == mode):
            record.update({k: v for k, v in old.items() if k not in ("input", "error")})
            quality_error = None if allow_low_quality else _quality_failures(record)
            if quality_error:
                record["error"] = quality_error
                record.pop("ogt", None)
            else:
                record["resumed"] = True
        else:
            ready.append(path)

    def progress(i, n, row):
        if not quiet and row.get("ogt") is not None:
            print("[%d/%d] %s  OGT %s C  (%.1fs)" % (i, n, row["id"], _fmt_temp(row["ogt"]),
                                                     row.get("seconds", 0.0)), flush=True)

    batches = [[path] for path in ready] if id_from == "accession" else ([ready] if ready else [])
    for batch in batches:
        rows = _pipeline.predict_many(batch, mode=mode, threads=threads, batch_size=batch_size,
                                      progress=None if quiet else progress)
        rows_by_id = {row["id"]: row for row in rows}
        for path in batch:
            assembly = _assembly_id(path, id_from)
            row = rows_by_id.get(_slug(path), {"ogt": None, "error": "predictor returned no result"})
            record = records[assembly]
            for key in ("ogt", "n_contigs", "total_bp", "n_proteins", "warnings", "seconds", "mode"):
                if key in row:
                    record[key] = row[key]
            record.setdefault("mode", mode)
            if row.get("ogt") is None or not math.isfinite(row["ogt"]):
                message = row.get("error") or "predictor returned no finite temperature"
                if record.get("n_proteins") == 0:
                    message = "no proteins predicted from this assembly"
                record["error"] = message
                record.pop("ogt", None)
            elif not allow_low_quality:
                quality_error = _quality_failures(record)
                if quality_error:
                    record["error"] = quality_error
                    record.pop("ogt", None)
            if record.get("warnings"):
                for message in record["warnings"]:
                    _warn("%s: %s" % (assembly, message))

    valid, failed = [], []
    for record in records.values():
        if "ogt" in record:
            valid.append(record)
        else:
            record.setdefault("error", "predictor did not return a result")
            failed.append(record)
            print("[%d/%d] %s  failed: %s" % (len(valid) + len(failed), len(paths),
                                               record["assembly"], record["error"]), file=sys.stderr, flush=True)
    write_output = bool(valid) and not (strict and failed)
    output_written = False
    with ExitStack() as staged:
        if write_output:
            target.parent.mkdir(parents=True, exist_ok=True)
            directory = staged.enter_context(tempfile.TemporaryDirectory(prefix=".deepogt-output-", dir=target.parent))
            csv_file = Path(directory) / "predictions.csv"
            _write_csv(valid, csv_file)
            os.replace(csv_file, target)
            output_written = True
        if report_path:
            report = {"schema_version": 2, "software_version": __version__, "predictor": mode,
                      "resource_sha256": resource_digests,
                      "threads": threads, "batch_size": batch_size, "strict": strict,
                      "recursive": recursive, "id_from": id_from,
                      "started_at": started_at, "finished_at": datetime.now(timezone.utc).isoformat(),
                      "duration_seconds": time.monotonic() - started,
                      "python": platform.python_version(), "platform": platform.platform(),
                      "succeeded": len(valid), "failed": len(failed), "output": str(target),
                      "output_written": output_written,
                      "output_sha256": file_sha256(target) if output_written else None,
                      "assemblies": list(records.values())}
            try:
                _write_report(report_path, report)
            except OSError as exc:
                _warn("could not write run report: %s" % exc)
    if not write_output:
        print("error: %d/%d assemblies succeeded; output was not written" % (len(valid), len(paths)),
              file=sys.stderr)
        return 1
    if not quiet:
        print("\nfinished: %d/%d assemblies, %.1fs, results -> %s" %
              (len(valid), len(paths), time.monotonic() - started, target))
    return 0


def _wizard():
    from . import _pipeline
    print("deepogt %s - optimal growth temperature from genome assemblies" % __version__)
    try:
        source = input("Input FASTA file or directory [./]: ").strip() or "./"
        input_path = Path(source).expanduser()
        if not input_path.exists():
            print("error: %s does not exist" % input_path, file=sys.stderr)
            return 2
        default_out = "ogt_predictions.csv"
        out = input("Output CSV [%s]: " % default_out).strip() or default_out
        threads = _resolve_threads(input("CPU threads [8] (max 40): ").strip() or "8")
        mode = "cpu"
        if _pipeline.gpu_available() and input("Use the GPU predictor? [Y/n]: ").strip().lower() not in ("n", "no"):
            mode = "gpu"
        return _predict(input_path, out, threads, mode, batch_size=4, quiet=_quiet())
    except EOFError:
        print("cancelled", file=sys.stderr)
        return 130


def _check_environment(gpu=False):
    from . import _model, _pipeline
    report = {"tools": {}, "resources": {}, "ready": False}
    tools, tools_ok = _probe_tools()
    report["tools"] = tools
    home = Path(_model.home_dir())
    report["data_directory"] = str(home)
    mode = "gpu" if gpu else "cpu"
    required = CODE_RESOURCES + COMMON_RESOURCES + ("resources/model_%s.json.gz" % mode,) + (GPU_RESOURCES if gpu else ())
    errors = list(_resource_errors(home, required, force=True))
    report["resource_errors"] = errors
    ok = tools_ok and not errors
    predictor = None
    try:
        predictor = _model.get_predictor(mode)
        report["predictor"] = mode
    except Exception as exc:
        ok = False
        report["resource_errors"].append("predictor: %s" % exc)
    if gpu:
        try:
            import numpy as np
            from .embedding import EsmEmbedder, Projector
            embedder = EsmEmbedder(home / "models/esm2_t33_650M_UR50D", device="cuda")
            vector = embedder.embed(["ACDEFGHIKLMNPQRSTVWY"])
            report["esm_test_width"] = int(vector.shape[1])
            report["gpu_test_width"] = report["esm_test_width"]
            projector = Projector(home / "resources" / "plm_encoder.npz")
            plm_vector = projector.species_vector(vector)
            if plm_vector.shape != (512,):
                raise ValueError("projected protein-language-model vector has width %d" % plm_vector.shape[0])
            if predictor is None:
                raise RuntimeError("GPU predictor did not load")
            report["gpu_test_score"] = float(predictor.score(np.zeros(predictor.width), plm=plm_vector))
            ok = ok and _pipeline.gpu_available()
        except Exception as exc:
            ok = False
            report["resource_errors"].append("GPU self-test: %s" % exc)
    report["ready"] = bool(ok)
    return report


def _info(gpu=False, as_json=False):
    try:
        report = _check_environment(gpu)
    except Exception as exc:
        report = {"ready": False, "error": str(exc), "tools": {}, "resources": {}}
    if as_json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print("deepogt %s" % __version__)
        for tool, value in report.get("tools", {}).items():
            print("  %-16s %s %s" % (tool, value.get("path") or "not found",
                                      value.get("version") or value.get("error") or ""))
        for error in report.get("resource_errors", []):
            print("  resource        %s" % error)
        print("\nstatus: %s" % ("ready" if report["ready"] else "incomplete"))
    return 0 if report["ready"] else 1


def build_parser():
    parser = argparse.ArgumentParser(prog="deepogt", allow_abbrev=False,
                                     description="Predict optimal growth temperature (OGT) from genome assemblies.")
    parser.add_argument("--version", action="version", version="deepogt %s" % __version__)
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("predict", allow_abbrev=False)
    p.add_argument("-i", "--input", required=True)
    p.add_argument("-o", "--output", default=None, help="default: ogt_predictions.csv")
    p.add_argument("--threads", type=int, default=8, help="CPU threads (default 8, max 40)")
    p.add_argument("--batch-size", type=int, default=4)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--cpu", action="store_true")
    modes.add_argument("--gpu", action="store_true")
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--run-report", metavar="JSON")
    p.add_argument("--recursive", action="store_true", help="scan subdirectories")
    p.add_argument("--id-from", choices=("filename", "accession"), default="filename")
    p.add_argument("--resume", action="store_true", help="skip unchanged successful inputs using --run-report")
    p.add_argument("--allow-low-quality", action="store_true")
    p.add_argument("--verify-resources", action="store_true", help="rehash all resources instead of using stat-keyed cache")
    info = sub.add_parser("info", allow_abbrev=False)
    info.add_argument("--gpu", action="store_true")
    info.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "info":
            return _info(args.gpu, args.json)
        if args.command == "predict":
            if args.resume and not args.run_report:
                parser.error("--resume requires --run-report")
            try:
                return _predict(args.input, args.output, _resolve_threads(args.threads),
                                "gpu" if args.gpu else "cpu" if args.cpu else "auto",
                                _batch_size(args.batch_size), quiet=args.quiet or _quiet(), strict=args.strict,
                                run_report=args.run_report, recursive=args.recursive, id_from=args.id_from,
                                resume=args.resume, allow_low_quality=args.allow_low_quality,
                                verify_resources=args.verify_resources)
            except (Exception, KeyboardInterrupt) as exc:
                report_target = Path(args.run_report).expanduser() if args.run_report else None
                output_target = Path(args.output or "ogt_predictions.csv").expanduser()
                if (report_target and not report_target.exists() and
                        report_target.resolve() != output_target.resolve()):
                    report = {"schema_version": 2, "software_version": __version__,
                              "predictor": "gpu" if args.gpu else "cpu" if args.cpu else "auto",
                              "started_at": datetime.now(timezone.utc).isoformat(),
                              "output_written": False, "output_sha256": None,
                              "error": "cancelled" if isinstance(exc, KeyboardInterrupt) else str(exc),
                              "assemblies": []}
                    try:
                        _write_report(Path(args.run_report).expanduser(), report)
                    except OSError as report_error:
                        _warn("could not write run report: %s" % report_error)
                raise
        if not sys.stdin.isatty():
            parser.print_help()
            return 2
        return _wizard()
    except KeyboardInterrupt:
        print("cancelled", file=sys.stderr)
        return 130
    except ValueError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        if os.environ.get("DEEPOGT_DEBUG"):
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
