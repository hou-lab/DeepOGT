# Third-party notices

The top-level MIT license applies to DeepOGT software only. It does not relicense
bundled dependencies or model weights.

The v1.0.0 release **does not include the old reference protein database,
reference annotation labels, evaluation labels or raw OGT training data**.
Redistribution of the complete `env/` directory is not part of the release;
users obtain dependencies from the locked package channels.

| Component | Upstream / license reference | Distribution note |
| --- | --- | --- |
| ESM-2 650M UR50D | https://github.com/facebookresearch/esm — MIT | The [upstream MIT license](models/esm2_t33_650M_UR50D/LICENSE) and official model card are bundled beside the weights. |
| Prodigal | https://github.com/hyattpd/Prodigal — GPL-3.0-or-later | Installed by the lockfile; not included in the source/resource archive. |
| Barrnap | https://github.com/tseemann/barrnap — GPL-3.0-or-later | Installed by the lockfile; requires the DIAMOND executable. |
| DIAMOND | https://github.com/bbuchfink/diamond — GPL-3.0-or-later | Installed by the lockfile because Barrnap requires the binary; no reference database is shipped. |
| tRNAscan-SE | http://eddylab.org/software/tRNAscan-SE/ — GPL-3.0-or-later | Installed by the lockfile. |
| LightGBM | https://github.com/microsoft/LightGBM — MIT | Installed by the lockfile. |
| NumPy, pandas, scikit-learn, SciPy | Respective upstream projects | Exact versions and hashes are in the lockfile. |
| PyTorch, Transformers, Tokenizers | Respective upstream projects | GPU-only, hash-pinned in `requirements-gpu.lock`. |
| Training labels | Project-internal frozen corpus derived from public OGT resources | Not redistributed; only aggregate metrics and training code are released. |

The V1 model does not require a DIAMOND reference database or reference
annotation labels. Barrnap still requires the DIAMOND executable, which is
installed by the lockfile; no reference database is shipped.

For GPU use, also cite Lin et al., *Evolutionary-scale prediction of atomic-level
protein structure with a language model*, Science (2023),
DOI: 10.1126/science.ade2574.
