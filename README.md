# DeepOGT v1.0.0

DeepOGT predicts the **optimal growth temperature (OGT, °C)** of a prokaryotic
genome directly from a FASTA assembly. It performs gene prediction, RNA
detection, genome composition statistics and model scoring without manual
annotation.

This is the first official V1 release. v1.0.0 removes the compressed reference
protein database and reference annotation labels used by earlier builds. The
model uses only features computable from the input genome, so the release no
longer contains reference data with unresolved redistribution terms.

- Input: one FASTA, a gzip FASTA, or a directory of assemblies.
- Output: a continuous OGT estimate plus quality fields for each assembly.
- CPU and single-GPU NVIDIA inference.
- Offline prediction after installation.
- Auditable Python source, training script and open model resources.

---

## 1. What changed in V1

| Change | Description |
| --- | --- |
| Reference database removed | No `db/ref.dmnd`, DIAMOND reference database or reference labels; Barrnap still uses the DIAMOND executable |
| Core source shipped | `_annotate.py`, `_core.py`, `_model.py`, `_pipeline.py` are included |
| Open model format | gzip JSON models replace sealed binary packages |
| Input fixes | sidecar filtering, gzip magic detection and recursive/non-recursive parity |
| Resume fix | software version, model and resource hashes are part of the cache signature |
| Installer fix | installation works without a pre-generated `bin/deepogt`; launcher is verified after generation |
| GPU self-check | `info --gpu` validates projection and GPU scoring |
| Release gate | CPU E2E runs by default; package manifests and signing tools are included |

---

## 2. Accuracy and scope

The primary evaluation uses a frozen genus-level hold-out: 10,204 training
assemblies and 2,548 test assemblies, with no shared genus. V1 does not use
reference annotation features.

| Predictor | RMSE (°C) | MAE (°C) | R² | RMSE 95% CI |
| --- | ---: | ---: | ---: | ---: |
| CPU | 4.067 | 2.721 | 0.809 | 3.872–4.254 |
| GPU | 3.357 | 2.300 | 0.870 | 3.193–3.513 |

RMSE (°C) on the other frozen splits:

| Split | CPU | GPU |
| --- | ---: | ---: |
| random | 4.012 | 3.366 |
| genus_holdout | 4.067 | 3.357 |
| family_holdout | 4.315 | 3.414 |
| phylum_holdout | 4.989 | 4.635 |
| ani_holdout | 3.833 | 3.265 |

Temperature cutpoints follow the project convention: Psychrophile ≤15 °C;
Mesophile (15, 45] °C; Thermophile (45, 80) °C; Hyperthermophile ≥80 °C.
Genus-level test results by class:

| Class | n | CPU RMSE | GPU RMSE |
| --- | ---: | ---: | ---: |
| Psychrophile | 27 | 11.413 | 9.472 |
| Mesophile | 2,393 | 3.601 | 3.085 |
| Thermophile | 108 | 7.471 | 4.841 |
| Hyperthermophile | 20 | 8.864 | 7.013 |

**Scope and limitations:**

- The output is a point estimate; no confidence interval, predictive
  distribution or abstention mechanism is provided.
- Cold and hyperthermophilic subsets are small and have much larger errors.
- Phylum-level hold-out performance drops markedly; cross-lineage use requires
  caution.
- Fragmented assemblies, MAGs, very small genomes and unusual strains carry
  higher uncertainty.
- This software is for research use, not clinical, food-safety or industrial
  control decisions.

---

## 3. Requirements

| Item | Requirement |
| --- | --- |
| OS | Linux x86_64 |
| RAM | At least 2 GB per worker; 4 GB recommended |
| Disk | About 15 GB for CPU, 25 GB for GPU |
| Install tools | Miniforge/Conda, Bash, `sha256sum`, `tar`, `gzip`, `gpg` for signature verification |
| Network | Conda/PyPI or a complete cache during installation; prediction runs offline |
| GPU | NVIDIA, ≥12 GB VRAM recommended, CUDA 12.4-compatible driver |
| Python | Installer creates a private Python 3.12.16 environment |

Windows, macOS, ARM64 and a Conda-free single binary are not supported.

---

## 4. Download and install

### 4.1 Verify the release

```bash
ASSET=deepogt-v1.0.0.tar.gz
sha256sum -c "$ASSET.sha256"
gpg --show-keys --fingerprint RELEASE_KEY.asc
gpg --import RELEASE_KEY.asc
gpg --verify "$ASSET.sha256.asc" "$ASSET.sha256"
```

Compare the full fingerprint with the one provided by the release maintainer
through a trusted channel. Continue after confirming the fingerprint, signature
and SHA-256.

### 4.2 CPU installation

```bash
tar -xzf "$ASSET"
cd deepogt-v1.0.0
./install.sh --no-register
./bin/deepogt info
```

### 4.3 GPU installation

```bash
./install.sh --gpu --no-register
CUDA_VISIBLE_DEVICES=0 ./bin/deepogt info --gpu
```

On a shared server, replace `0` with an idle GPU.

### 4.4 Register the command

```bash
./install.sh --register-only
deepogt info
```

Unregister:

```bash
./install.sh --unregister
```

Non-interactive installation does not register by default. Registration modifies
`~/.local/bin` and shell startup files and keeps timestamped backups.

### 4.5 Verify without installing

```bash
./install.sh --verify-only
```

This validates resource and code manifests without creating an environment or
editing shell files.

---

## 5. Quick start

```bash
# Interactive wizard
./bin/deepogt

# Single genome
./bin/deepogt predict -i genome.fasta -o result.csv

# Directory batch
./bin/deepogt predict -i assemblies/ -o results.csv --threads 16

# Strict mode plus provenance report
./bin/deepogt predict --cpu --strict \
  -i assemblies/ -o predictions.csv --run-report run.json

# NCBI Datasets layout
./bin/deepogt predict -i ncbi_dataset/data/ -o results.csv \
  --recursive --id-from accession --strict --run-report run.json
```

The directory scanner excludes `*_cds_from_genomic.fna`, `*_rna.fna`,
`*_protein.faa` and their `.gz` versions.

---

## 6. Input requirements

Supported suffixes: `.fna`, `.fa`, `.fasta`, `.fas` and their `.gz` versions.

- FASTA headers start with `>` and must not be empty.
- Accepted IUPAC DNA characters: `A/C/G/T/R/Y/S/W/K/M/B/D/H/V/N`.
- At least 1,000 unambiguous A/C/G/T bases per assembly.
- At least three base types; no single base may exceed 95% of called bases.
- Fewer than 100 predicted proteins is rejected unless `--allow-low-quality` is set.
- gzip is detected by file content, not only by the `.gz` suffix.

---

## 7. Output

The CLI writes six CSV columns with UTF-8 and CRLF line endings:

```csv
assembly,ogt,n_contigs,total_bp,n_proteins,warnings
GCF_014646555.1,87.2291,26,2424395,2669,
GCF_018860385.1,24.2559,22,3421657,3173,
GCF_945882885.1,20.4650,121,2675276,2668,
```

| Column | Meaning |
| --- | --- |
| `assembly` | Sample ID |
| `ogt` | Predicted OGT, °C, four decimals |
| `n_contigs` | Number of contigs |
| `total_bp` | Total assembly bases |
| `n_proteins` | Predicted proteins |
| `warnings` | Semicolon-separated quality warnings |

CSV output is sorted by `assembly` and written atomically. A total failure or a
strict-mode failure preserves the existing CSV.

`--run-report run.json` records the software version, predictor, threads, batch
size, strict/recursive/ID settings, model and resource SHA-256 values, platform,
Python version, timings, per-input hashes, quality fields, errors and the output
CSV digest.

---

## 8. Options

| Option | Default | Description |
| --- | --- | --- |
| `-i, --input` | required | FASTA file or directory |
| `-o, --output` | `ogt_predictions.csv` | Output CSV |
| `--threads N` | 8 | CPU threads, 1–40; also limits LightGBM |
| `--cpu` / `--gpu` | auto | Mutually exclusive; auto selects GPU when CUDA is available |
| `--batch-size N` | 4 | ESM batch size |
| `-q, --quiet` | off | Hide progress; warnings/errors remain |
| `--strict` | off | Write nothing if any input fails |
| `--run-report JSON` | none | Save a provenance report |
| `--recursive` | off | Scan subdirectories |
| `--id-from filename\|accession` | `filename` | Sample ID strategy |
| `--resume` | off | Skip unchanged successes; requires `--run-report` |
| `--allow-low-quality` | off | Permit fewer than 100 predicted proteins |
| `--verify-resources` | off | Force full resource hashing |
| `--version` | — | Print the version |

`--resume` reuses a result only when software version, model/resource hashes,
input SHA-256 and predictor all match.

---

## 9. GPU use

```bash
CUDA_VISIBLE_DEVICES=0 ./bin/deepogt predict --gpu --strict \
  -i assemblies/ -o results.csv
```

- The default device is GPU 0; set `CUDA_VISIBLE_DEVICES` explicitly on shared hosts.
- If VRAM is insufficient, check other jobs and reduce `--batch-size`.
- CPU and GPU predictions differ; fix the predictor when comparing runs.
- GPU mode loads ESM-2 650M and needs about 12 GB VRAM.

---

## 10. Troubleshooting

**`conda`/`mamba` not found**  
Install [Miniforge](https://github.com/conda-forge/miniforge) and rerun `./install.sh`.

**`deepogt` not found after installation**  
With `--no-register`, run `./bin/deepogt`; or run `./install.sh --register-only`
and open a new terminal.

**`gene prediction failed`**  
Check FASTA headers, sequence and IUPAC characters. Valid IUPAC sequence may
still lack valid ORFs.

**Only some rows are written**  
The default keeps successful rows and reports failures on stderr and in
`--run-report`. Use `--strict` to write nothing when any input fails.

**GPU out of memory**  
Check `nvidia-smi`, set `CUDA_VISIBLE_DEVICES` to an idle GPU, and reduce
`--batch-size`.

**Installation stops after moving the directory**  
Move the whole directory. If the private environment no longer starts, delete
`env/` and rerun `./install.sh`.

**Does prediction need network access?**  
No. Installation needs package sources or a cache; prediction uses local code,
models and ESM weights.

**Why is there no reference database?**  
V1 removed reference annotation features, so the DIAMOND reference database and
reference labels are no longer needed and unresolved reference-data
redistribution is avoided. Barrnap still requires the DIAMOND executable, which
is installed by the lockfile; no reference database is shipped.

---

## 11. Known limitations

| Limitation | Description |
| --- | --- |
| Linux x86_64 only | Windows, macOS and ARM are unsupported |
| Point estimates | No confidence interval, distribution or abstention |
| Cold/hyperthermophile errors | About 11.4/8.9 °C RMSE for CPU on the genus test |
| Phylum hold-out drop | About 5.0 °C RMSE for CPU |
| Single GPU | No multi-GPU parallelism |
| Sequential assemblies | Large queues must be sharded manually |
| Training data not shipped | Only models and training code are released |
| Large package | Includes ESM-2 650M weights; about 1.5 GB download |
| CLI only | No GUI or service API |

---

## 12. Verification and reproduction

```bash
# Package integrity only
./install.sh --verify-only

# Default regression plus CPU E2E
DEEPOGT_E2E=1 bash tests/run_all.sh

# GPU E2E
CUDA_VISIBLE_DEVICES=1 DEEPOGT_E2E=1 DEEPOGT_E2E_GPU=1 \
  ./env/bin/python tests/test_pipeline.py PipelineTests.test_gpu_compressed_input -v
```

Training:

```bash
./env/bin/python training/train_v1.py \
  --workdir /path/to/project \
  --output-dir resources \
  --metrics training/v1_metrics.json \
  --threads 32
```

`training/v1_metrics.json` records five frozen splits, temperature cutpoints,
cold/hyperthermophile subsets and bootstrap 95% confidence intervals.

---

## 13. License, citation and data

DeepOGT software is MIT licensed. Third-party dependencies and ESM-2 weights
have their own terms; see `THIRD_PARTY_NOTICES.md`.

The V1 package does **not** contain the old reference protein database,
reference annotation labels, evaluation labels or raw OGT training data. Models
were trained on project-internal frozen data; raw labels are not redistributed.

When citing, record:

- `DeepOGT v1.0.0`
- downloaded archive SHA-256
- CPU/GPU predictor
- key dependency versions

For GPU results, also cite ESM-2:

> Lin et al., *Evolutionary-scale prediction of atomic-level protein structure with a language model*, Science (2023), DOI: 10.1126/science.ade2574.

---

## 14. Release information

- Version: `v1.0.0`
- Release date: 2026-12-02
- Platform: Linux x86_64
- Assets: source/resource archive, `.sha256`, `.sha256.asc`, `RELEASE_KEY.asc`, `RELEASE_KEY_ID`
- Internal manifests: `resources/SHA256SUMS`, `resources/CODE_SHA256SUMS`
- Self-check: `./bin/deepogt info`, `./install.sh --verify-only`
