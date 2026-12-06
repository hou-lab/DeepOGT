# DeepOGT v1.1.0 optimization record

Date: 2026-12-01. Baseline commit: `374b54eb` (complete tree, including `env/`,
models, database and compiled modules).

## Scope and preserved items

The user explicitly preserved three areas:

1. Reference-corpus overlap, the 4.18 °C metric and evaluation limitations are **not moved or rewritten**; the existing Accuracy sections remain intact.
2. Core source/build-chain disclosure is **not changed**; no `.so` was rebuilt, decompiled or modified.
3. Architecture and technology selection are **unchanged**: the existing compiled pipeline, LightGBM, ESM-2 and CPU/GPU split remain in place.

Fixes are confined to the CLI, input validation, launcher/installer, tests,
documentation and release metadata. Two external matters cannot be truthfully
completed in code: owner-approved authors/DOI/repository and upstream reference-data
redistribution terms. They are explicitly marked pending rather than fabricated.

## Problem, location, impact and resolution

| Problem | Location | Impact | Resolution / verification |
| --- | --- | --- | --- |
| Report failure discarded a successful CSV | `deepogt/cli.py`, `_predict` | Loss of completed predictions | CSV is atomically committed before optional report; report failure warns and returns success. `test_unwritable_report_preserves_successful_csv`. |
| Output/report permissions checked too late | `deepogt/cli.py`, `_preflight_output` | Hours of computation followed by failure | Both parents are probed before prediction; regression tests assert the predictor is not called. |
| Early failures produced no report | `deepogt/cli.py`, `main` | Missing audit trail | Failure JSON is emitted for early errors, but never overwrites an input or existing report. Two regression tests cover both cases. |
| Quality warnings were dropped | `deepogt/cli.py`, result assembly | Fragmented/MAG/small inputs appeared reliable | Warnings, counts and sizes are printed and stored in CSV/JSON even in quiet mode. `test_quality_fields_are_preserved_in_csv_and_report`. |
| Non-genome input could receive a temperature | `deepogt/fasta.py`; `_quality_failures` | Misleading point estimates | Reject low complexity (<3 bases or >95% one base); <100 predicted proteins requires `--allow-low-quality`. Real poly-A and 1-protein regressions pass. |
| Zero-protein input reported a DIAMOND failure | `deepogt/cli.py` | Wrong troubleshooting diagnosis | Translate zero-protein failures to “no proteins predicted”. |
| Output filename/ID mismatch on edge suffixes | `deepogt/cli.py`, `_slug`, `_assembly_id` | Completed results discarded | CLI and compiled pipeline share `_slug`; accession mode uses a separate explicit mapping. |
| No recursive/NCBI Datasets support | `deepogt/cli.py`, `_collect_assemblies` | Latest 1,648-genome layout returned zero inputs | `--recursive` plus `--id-from accession`; protein/CDS/RNA sidecar files are excluded to prevent duplicate IDs. Mock end-to-end resume test passes. |
| No resume/checkpoint | `deepogt/cli.py`, `_predict` | Long batches restarted from zero | `--resume --run-report` verifies previous output and per-input SHA-256; unchanged successes with matching predictor and quality policy are skipped. |
| CSV had no quality fields and was formula-injectable | `deepogt/cli.py`, `_write_csv` | Poor QC and spreadsheet risk | Six-column deterministic CSV, 4 decimals, formula-leading cells escaped. |
| Parameter ranges silently clamped | `deepogt/cli.py`, `_resolve_threads`, `_batch_size` | Hidden resource choices | Emit warnings for adjusted values; unknown mode raises `ValueError`. |
| Unknown compiled mode selected GPU | `deepogt/__init__.py` | Surprising behavior for API callers | Validated wrapper rejects unknown modes before compiled dispatch. |
| Wizard default filename differed from docs | `deepogt/cli.py`, `_wizard` | Confusing output location | Both use `ogt_predictions.csv`; non-TTY invocation prints help and exits 2. |
| Buffered stdout/stderr interleaving | `deepogt/cli.py` | Misordered logs | Progress/errors use stderr flushing; launcher output remains machine-readable. |
| `info` accepted broken tools | `deepogt/cli.py`, `_probe_tools` | False `ready` status | Execute version/help probes for all four tools; broken-tool regression passes. |
| GPU self-check did not instantiate ESM | `deepogt/cli.py`, `_check_environment` | Runtime-only model incompatibility | `info --gpu` loads ESM and embeds a dummy peptide; real GPU check passes. |
| Prediction did not verify all resources | `deepogt/cli.py`, `_resource_errors` | Silent reference/model substitution | Verify selected model, DB, labels, ESM and code before prediction. Digests use a stat-keyed local cache to avoid repeated 2.6 GB GPU hashing; `--verify-resources` forces full rehashing and `info` always rehashes. |
| Code and binaries absent from checksum manifest | `resources/CODE_SHA256SUMS` | Executable tampering undetectable | 12 code/binary digests checked by `info`, `predict` and installer. |
| BLAS threads ignored `--threads` | `bin/deepogt`, `install.sh` | Oversubscription in multi-worker runs | Set OMP/OpenBLAS/MKL/NumExpr/VecLib before Python imports; launcher regression covers all variables. |
| No memory guidance; optimistic performance docs | `README.md`, `README.zh-CN.md` | OOM and scheduling surprises | Document observed 0.8 GB/worker, 80 s/genome, 165 s/three genomes, disk/memory requirements. |
| No E2E test gating under pytest | `tests/test_pipeline.py` | Unexpected 4-minute/GPU tests | Converted to `unittest` with environment-based skip decorators. |
| Bare asserts could be optimized away | `tests/test_pipeline.py` | False-positive tests | Replaced with `unittest` assertions. |
| Standard discovery omitted smoke/E2E | `tests/run_all.sh` | Incomplete regression coverage | Unified runner executes syntax, smoke and discovery, with opt-in E2E. |
| Readable modules lacked direct tests | `tests/test_modules.py` | FASTA/embedding regressions unprotected | Added complexity, gzip magic, IUPAC, empty proteins, window and projector tests. |
| Smoke test accepted fewer examples and inherited wrong PATH | `tests/test_smoke.py` | Weak/invalid smoke coverage | Exactly three examples; inherit environment and disable bytecode writes. |
| Launcher wrote `__pycache__` | `bin/deepogt`, `install.sh` | Read-only installations failed; docs inaccurate | `-B` plus `PYTHONDONTWRITEBYTECODE=1`; caches removed. |
| 55 Conda scripts had absolute shebangs | `env/bin/*` | Moved environment failed | Rewritten to `/usr/bin/env`; installer repairs relocated environments automatically. |
| Installer edited shell files without backup/uninstall | `install.sh`, `add_command_path`, `unregister_command` | Unwanted host changes | Timestamped backups, scoped end markers, `--unregister`, non-interactive no-register default. Unregister works without `env/` and preserves legacy user lines. |
| Resources verified only after environment setup | `install.sh` | Wasted installation before failure | Verify resource and code manifests before Conda setup. |
| Manifest parser rejected comments/blank lines | `deepogt/cli.py`, `_manifest` | Brittle tooling | Both parsers skip comments/blank lines; regression passes. |
| Run report lacked versions/input hashes/command context | `deepogt/cli.py`, report schema 2 | Incomplete reproducibility | Add platform, Python, times, duration, input SHA-256 and quality fields. |
| Missing third-party/data notices | `THIRD_PARTY_NOTICES.md` | Redistribution compliance risk | Added dependency/license inventory and explicit unresolved data terms. |
| Citation metadata was not machine-readable | `CITATION.cff`, `CITATION.md` | Weak citation/deposition support | Added CFF; author/repository remain explicit owner-approved placeholders. |
| Documentation drift and omissions | `README*.md`, `DOCUMENTS.md` | Users followed incorrect behavior | Updated options, defaults, formats, examples, tool behavior and authoritative addendum. Accuracy sections preserved. |
| Build-time `env/build` remained | `env/build` | 659 MB redundant distribution | Removed after successful CPU/GPU E2E; post-removal E2E rerun required. |
| Release/version sprawl | sibling archives outside target | Confusing delivery | Documented v1.1.0 as the maintained target; sibling archives are untouched. |
| Binary build-path disclosure | compiled `.so` | Internal username/path exposure | Cannot alter without rebuilding preserved binaries; documented as a residual limitation. |
| Model “protection” overstated | `DOCUMENTS.md`, `README*.md` | False confidentiality expectation | Documentation now states obfuscation/integrity, not confidentiality. |
| Author/DOI/upstream data terms missing | `CITATION.cff`, `PROVENANCE.md` | Public deposition/compliance blocked | Explicit pending status; requires owner/legal input, not code fabrication. |
| Model accuracy, reference overlap and extreme-temperature error | existing Accuracy sections | Scientific interpretation | Preserved exactly as requested; no model/data change. |

## Compatibility and regression results

- Baseline: 13 CLI tests, 3 smoke checks, CPU/GPU E2E passing.
- Standard unit discovery: **45 tests, 0 failures, 3 expected E2E skips**.
- Smoke: **3/3 passing**.
- Full frozen-code regression before the final I/O optimization: **40/40 passing**, followed by an independent **3/3 CPU/GPU E2E pass**.
- First optimized CPU/GPU E2E: **3/3 passing in 270.330 s** (baseline CPU + GPU was approximately 288 s before invalid-input checks).
- CPU predictions remain within the original ±0.02 °C golden values; GPU remains within ±0.1 °C.
- Final same-host, same-genome, 8-thread benchmark: **baseline 88.47 s / optimized 87.53 s**, peak RSS 801,268 / 802,060 KB, identical prediction **22.8440 °C**. Earlier orders showed only run-to-run variation. No performance regression was observed. Input SHA-256 is computed during the streaming FASTA pass, and resource hashing uses a stat-keyed cache with a forced-full-rehash option.
- Final full runner: **42 non-E2E tests + 3 CPU/GPU E2E tests passed**; standard discovery reports **45 tests with 3 expected E2E skips**.
- Resource manifest: **10/10 OK**; code manifest: **12/12 OK**.
- `deepogt info --json` reports ready on this host.
- Post-cleanup CPU/GPU E2E passed and is the final release gate.

## Rollback

```bash
cd /path/to/整合软件/DeepOGT
git reset --hard 374b54eb
git clean -fd
```

The baseline includes the original environment and binaries, so rollback does not
require network access.

---

# V1.0.0 release remediation

Date: 2026-12-02.

| Issue | Resolution | Verification |
| --- | --- | --- |
| Reference data redistribution unresolved | Removed reference database/labels; retrained without 28 `F_*` features | No `db/ref.dmnd`, no `reference_labels.pkg`, no `*.pkg` |
| Release archive stale/incomplete | Rebuilt from explicit allowlist; package contract test | `tools/build_release.py --check` |
| Installer required generated launcher | `--verify-only`; code manifest checked without launcher before env, full manifest after generation | `test_verify_only_*` |
| Resume reused stale predictions | Software version and resource hashes are part of cache signature | `test_resume_rejects_*` |
| Sidecar/gzip input bugs | Shared sidecar filter; gzip by magic | `test_nonrecursive_*`, `test_prepare_input_*` |
| GPU self-check incomplete | Projector and GPU score test | `test_gpu_info_checks_projector_and_predictor_score` |
| Default tests skipped E2E | `run_all.sh` defaults to CPU E2E | full runner |
| Tests used bare asserts | Smoke converted to `unittest` | `test_smoke.py` |
| Core source/build chain missing | Python sources and training script shipped; no `.so` | release contract test |
| Unsigned checksums | GPG-signed `.sha256` plus exported public key | `tools/sign_release.sh` |

V1 genus-holdout metrics: CPU RMSE 4.067 / MAE 2.721 / R² 0.809; GPU RMSE
3.357 / MAE 2.300 / R² 0.870. The old reference-backed metrics are retained only
in the legacy audit record and are not v1.0.0 claims.

