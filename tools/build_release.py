#!/usr/bin/env python3
"""Build and verify the DeepOGT v1.0.0 GitHub Release asset."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "v1.0.0"
TOP = "deepogt-v1.0.0"

REQUIRED = (
    "LICENSE",
    "README.md",
    "README.zh-CN.md",
    "RELEASE_README.zh-CN.md",
    "DELIVERY.md",
    "DOCUMENTS.md",
    "PROVENANCE.md",
    "THIRD_PARTY_NOTICES.md",
    "CITATION.cff",
    "CITATION.md",
    "RELEASE_KEY.asc",
    "RELEASE_KEY_ID",
    "OPTIMIZATION.md",
    "install.sh",
    "environment.yml",
    "conda-linux-64.lock",
    "requirements-gpu.lock",
    "bin/deepogt",
    "deepogt/__init__.py",
    "deepogt/__main__.py",
    "deepogt/cli.py",
    "deepogt/fasta.py",
    "deepogt/embedding.py",
    "deepogt/_annotate.py",
    "deepogt/_core.py",
    "deepogt/_model.py",
    "deepogt/_pipeline.py",
    "resources/SHA256SUMS",
    "resources/CODE_SHA256SUMS",
    "resources/model_cpu.json.gz",
    "resources/model_gpu.json.gz",
    "resources/plm_encoder.npz",
    "models/esm2_t33_650M_UR50D/LICENSE",
    "models/esm2_t33_650M_UR50D/model.safetensors",
    "models/esm2_t33_650M_UR50D/config.json",
    "models/esm2_t33_650M_UR50D/vocab.txt",
    "models/esm2_t33_650M_UR50D/tokenizer_config.json",
    "models/esm2_t33_650M_UR50D/special_tokens_map.json",
    "examples/genomes/GCF_014646555.1.fasta",
    "examples/genomes/GCF_018860385.1.fasta",
    "examples/genomes/GCF_945882885.1.fasta",
    "tests/run_all.sh",
    "tests/test_cli.py",
    "tests/test_install.py",
    "tests/test_modules.py",
    "tests/test_pipeline.py",
    "tests/test_regressions.py",
    "tests/test_smoke.py",
    "tests/test_training.py",
    "tests/test_v1_fixes.py",
    "tests/test_release_contract.py",
    "training/__init__.py",
    "training/train_v1.py",
    "training/feature_layout.json",
    "training/v1_metrics.json",
    "tools/build_release.py",
    "tools/sign_release.sh",
    "tools/README.md",
)

FORBIDDEN = (
    "db/ref.dmnd",
    "resources/reference_labels.pkg",
    "resources/model_cpu.pkg",
    "resources/model_gpu.pkg",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_manifest(path: Path) -> dict[str, str]:
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            digest, name = line.split(maxsplit=1)
            result[name.strip()] = digest
    return result


def release_files() -> list[Path]:
    files = [ROOT / name for name in REQUIRED]
    files.extend(sorted((ROOT / "models/esm2_t33_650M_UR50D").glob("*")))
    files.extend(sorted((ROOT / "resources").glob("*")))
    files.extend(sorted((ROOT / "examples/genomes").glob("*.fasta")))
    files.extend(sorted((ROOT / "tests").glob("*.py")))
    files.extend(sorted((ROOT / "training").glob("*")))
    unique = {}
    for path in files:
        if path.is_file():
            unique[str(path.relative_to(ROOT))] = path
    return [unique[name] for name in sorted(unique)]


def check() -> list[str]:
    errors = []
    init = (ROOT / "deepogt/__init__.py").read_text(encoding="utf-8")
    if '__version__ = "%s"' % VERSION not in init:
        errors.append("version mismatch in deepogt/__init__.py")
    for name in REQUIRED:
        if not (ROOT / name).is_file():
            errors.append("missing required file: %s" % name)
    for name in FORBIDDEN:
        if (ROOT / name).exists():
            errors.append("forbidden legacy asset in release tree: %s" % name)
    if list((ROOT / "deepogt").glob("*.so")):
        errors.append("compiled .so modules must not be in the v1 runtime")
    code_manifest = read_manifest(ROOT / "resources/CODE_SHA256SUMS")
    for name in ("bin/deepogt", "install.sh", "deepogt/cli.py", "deepogt/_model.py",
                 "deepogt/_pipeline.py", "deepogt/_annotate.py", "deepogt/_core.py"):
        if name not in code_manifest:
            errors.append("code manifest missing %s" % name)
        elif sha256(ROOT / name) != code_manifest[name]:
            errors.append("code manifest mismatch: %s" % name)
    resource_manifest = read_manifest(ROOT / "resources/SHA256SUMS")
    for name in ("resources/model_cpu.json.gz", "resources/model_gpu.json.gz",
                 "resources/plm_encoder.npz"):
        if name not in resource_manifest:
            errors.append("resource manifest missing %s" % name)
        elif sha256(ROOT / name) != resource_manifest[name]:
            errors.append("resource manifest mismatch: %s" % name)
    return errors


def build(output: Path) -> Path:
    errors = check()
    if errors:
        raise SystemExit("\n".join(errors))
    output.parent.mkdir(parents=True, exist_ok=True)
    pigz = shutil.which("pigz")
    tar_path = output.with_name(output.stem) if pigz else output
    mode = "w" if pigz else "w:gz"
    kwargs = {} if pigz else {"compresslevel": 6}
    with tarfile.open(tar_path, mode, **kwargs) as archive:
        for path in release_files():
            info = archive.gettarinfo(str(path), arcname=TOP + "/" + str(path.relative_to(ROOT)))
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mtime = 0
            info.mode = 0o755 if path.name in {"install.sh", "run_all.sh", "deepogt"} else 0o644
            with path.open("rb") as handle:
                archive.addfile(info, handle)
    if pigz:
        subprocess.run([pigz, "-6", "-n", "-f", str(tar_path)], check=True)
    if output.stat().st_size >= 2 * 1024 ** 3:
        raise SystemExit("compressed release asset exceeds GitHub's 2 GiB limit")
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / (TOP + ".tar.gz"))
    args = parser.parse_args()
    errors = check()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    if args.check:
        print("release contract: OK")
        return 0
    target = build(args.output)
    digest = sha256(target)
    checksum = target.with_suffix(target.suffix + ".sha256")
    checksum.write_text("%s  %s\n" % (digest, target.name), encoding="utf-8")
    print(json.dumps({"asset": str(target), "bytes": target.stat().st_size,
                      "sha256": digest, "checksum": str(checksum)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
