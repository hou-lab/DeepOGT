# Model and data provenance

DeepOGT v1.0.0 is the first reference-free release. The deployed CPU and GPU
models use protein composition, k-mer, rRNA/tRNA and protein-language-model
features only. The old DIAMOND reference database, reference annotation labels
and sealed model packages are not part of the release and are retained only in
`legacy_unlicensed/` for internal audit.

## Training data

- Frozen label table: 12,752 assemblies with OGT, taxonomy and confidence fields.
- Primary split: `genus_holdout`, 10,204 train / 2,548 test, no shared genus.
- Additional frozen splits: `random`, `family_holdout`, `phylum_holdout`,
  `ani_holdout`.
- Raw labels and per-assembly test predictions are not redistributed.
- Training script: `training/train_v1.py`.
- Frozen feature layout: `training/feature_layout.json`.
- Aggregate metrics, per-class results and bootstrap intervals:
  `training/v1_metrics.json`.

The training corpus is derived from the project’s frozen OGT data. Upstream
source terms apply to the original data; the release does not redistribute those
raw records.

## Model resources

- `resources/model_cpu.json.gz`: 35 descriptors, LightGBM, no PLM ridge block.
- `resources/model_gpu.json.gz`: 12 descriptors plus 512-dimensional ESM-2
  projection and ridge calibration.
- `resources/plm_encoder.npz`: frozen ESM-2 projection and quantization params.
- `models/esm2_t33_650M_UR50D/`: MIT-licensed ESM-2 snapshot.

Model files are gzip JSON and can be inspected without a key. Integrity is
provided by SHA-256 manifests and the signed release checksum, not by
obfuscation.

## Release evidence

- `training/v1_metrics.json`: five splits, cutpoints, class metrics, bootstrap CIs.
- `tests/test_pipeline.py`: CPU/GPU golden predictions for three bundled examples.
- `resources/SHA256SUMS` and `resources/CODE_SHA256SUMS`: runtime integrity.
- `dist/deepogt-v1.0.0.tar.gz.sha256` and `.asc`: release integrity.

The release does not claim that the model is suitable outside the scope and
limitations documented in `README.md`.
