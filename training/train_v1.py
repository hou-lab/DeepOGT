"""Train and evaluate the reference-free DeepOGT v1.0.0 models.

The script consumes the frozen project feature matrices and labels, removes all
reference-annotation features, evaluates five frozen splits, and writes open
JSON/gzip model resources plus aggregate metrics. Raw labels and test predictions
are intentionally not copied into the release tree.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV

AA = "ACDEFGHIKLMNPQRSTVWY"
AA_IDX = {a: i for i, a in enumerate(AA)}
BASE = {"A": 0, "C": 1, "G": 2, "T": 3}
SCHEMA_VERSION = 4
SPLITS = ("random", "genus_holdout", "family_holdout", "phylum_holdout", "ani_holdout")
LGBM_PARAMS = dict(
    n_estimators=600,
    learning_rate=0.05,
    num_leaves=31,
    colsample_bytree=0.5,
    subsample=0.8,
    subsample_freq=1,
    min_child_samples=10,
    reg_lambda=1.0,
    random_state=42,
    n_jobs=32,
    verbosity=-1,
    force_col_wise=True,
)


def encode_kmer(word: str) -> int:
    code = 0
    for ch in word.upper():
        code = code * 4 + BASE[ch]
    return code


def descriptor(name: str) -> list[int]:
    simple = {
        "B_len_q05": 1,
        "B_IVYWREL": 2,
        "B_charged": 3,
        "B_charged_over_polar": 4,
        "B_gravy": 5,
        "B_Ser_Thr": 6,
        "D2_rna_gc": 8,
        "D_trna_gc": 9,
        "D_rrna_16S_gc": 10,
        "D_rrna_23S_gc": 11,
        "D_trna_mean_score": 12,
    }
    if name in simple:
        return [simple[name], 0, 0]
    if name.startswith("B_dp_"):
        return [0, AA_IDX[name[5]], AA_IDX[name[6]]]
    if name.startswith("A_kmer6_"):
        return [7, encode_kmer(name[8:])]
    raise ValueError("unsupported v1 feature: %s" % name)


def extreme_weights(y: np.ndarray) -> np.ndarray:
    return 1.0 + 3.0 * (y <= 20) + 3.0 * (y >= 60)


def thermal_class(value: float) -> str:
    if value <= 15:
        return "psychrophile"
    if value <= 45:
        return "mesophile"
    if value < 80:
        return "thermophile"
    return "hyperthermophile"


def metrics(pred: np.ndarray, true: np.ndarray) -> dict:
    error = pred - true
    return {
        "rmse": float(np.sqrt(np.mean(error ** 2))),
        "mae": float(np.mean(np.abs(error))),
        "r2": float(1 - np.sum(error ** 2) / np.sum((true - true.mean()) ** 2)),
        "bias": float(np.mean(error)),
        "n": int(len(true)),
    }


def bootstrap_ci(pred: np.ndarray, true: np.ndarray, seed: int = 42, rounds: int = 1000) -> dict:
    rng = np.random.default_rng(seed)
    values = np.empty(rounds, dtype=np.float64)
    for i in range(rounds):
        idx = rng.integers(0, len(true), len(true))
        values[i] = np.sqrt(np.mean((pred[idx] - true[idx]) ** 2))
    return {"rmse_95ci": [float(np.quantile(values, 0.025)), float(np.quantile(values, 0.975))]}


def fit_fusion(train_idx: np.ndarray, y: np.ndarray, plm: np.ndarray, tab: np.ndarray,
               params: dict) -> tuple:
    folds = np.array_split(train_idx, 4)
    ridge_col = np.full(len(y), np.nan, dtype=np.float64)
    for k in range(4):
        fit = np.concatenate([folds[j] for j in range(4) if j != k])
        ridge = RidgeCV(alphas=np.logspace(-2, 4, 25)).fit(plm[fit], y[fit])
        ridge_col[folds[k]] = ridge.predict(plm[folds[k]])
    final_ridge = RidgeCV(alphas=np.logspace(-2, 4, 25)).fit(plm[train_idx], y[train_idx])
    design = np.hstack([plm[train_idx], tab[train_idx], ridge_col[train_idx].reshape(-1, 1)])
    model = lgb.LGBMRegressor(**params).fit(design, y[train_idx], sample_weight=extreme_weights(y[train_idx]))
    return model, final_ridge


def load_layout() -> dict:
    path = Path(__file__).with_name("feature_layout.json")
    return json.loads(path.read_text(encoding="utf-8"))


def load_data(workdir: Path, layout: dict) -> dict:
    labels = pd.read_csv(workdir / "v6/data/labels.tsv", sep="\t", dtype={"assembly": str})
    y = labels["ogt"].to_numpy(dtype=np.float64)
    plm = np.load(workdir / "v6/data/features/plm512.npy").astype(np.float64)
    modes = {}
    for mode, filename in (("cpu", "X63.npz"), ("gpu", "X40.npz")):
        matrix = np.load(workdir / "compact_ref_work" / filename, allow_pickle=False)
        full_features = layout[mode]["features"]
        keep = [i for i, name in enumerate(full_features) if not name.startswith("F_")]
        features = [full_features[i] for i in keep]
        if matrix["X"].shape[1] != len(full_features):
            raise ValueError("feature layout does not match %s" % filename)
        modes[mode] = {"features": features, "X": matrix["X"][:, keep]}
    return labels, y, plm, modes


def train(workdir: Path, output_dir: Path, metrics_path: Path, threads: int) -> dict:
    layout = load_layout()
    labels, y, plm, modes = load_data(workdir, layout)
    params = dict(LGBM_PARAMS, n_jobs=threads, random_state=42)
    result = {
        "version": "v1.0.0",
        "feature_set": "reference_free",
        "temperature_cutpoints_c": {"psychrophile_max": 15, "mesophile_max": 45, "hyperthermophile_min": 80},
        "splits": {},
        "genus_test_per_class": {},
        "genus_test_bootstrap": {},
    }
    final_payloads = {}
    for split in SPLITS:
        frame = pd.read_csv(workdir / "v6/data/splits" / (split + ".tsv"), sep="\t", dtype={"assembly": str})
        if not frame["assembly"].equals(labels["assembly"]):
            frame = frame.set_index("assembly").loc[labels["assembly"]].reset_index()
        split_values = frame["split"].to_numpy()
        train_idx = np.where(split_values != "test")[0]
        test_idx = np.where(split_values == "test")[0]
        result["splits"][split] = {}
        for mode, data in modes.items():
            tab = data["X"]
            if mode == "cpu":
                model = lgb.LGBMRegressor(**params).fit(
                    tab[train_idx], y[train_idx], sample_weight=extreme_weights(y[train_idx])
                )
                pred = model.predict(tab[test_idx], num_threads=threads)
                ridge = None
            else:
                model, ridge = fit_fusion(train_idx, y, plm, tab, params)
                pred = model.predict(
                    np.hstack([plm[test_idx], tab[test_idx], ridge.predict(plm[test_idx]).reshape(-1, 1)]),
                    num_threads=threads,
                )
            result["splits"][split][mode] = metrics(pred, y[test_idx])
            if split == "genus_holdout":
                final_payloads[mode] = (model, ridge, data["features"], train_idx, test_idx, pred)
                classes = np.asarray([thermal_class(v) for v in y[test_idx]])
                per_class = {}
                for name in ("psychrophile", "mesophile", "thermophile", "hyperthermophile"):
                    mask = classes == name
                    if mask.any():
                        per_class[name] = metrics(pred[mask], y[test_idx][mask])
                        per_class[name].update(bootstrap_ci(pred[mask], y[test_idx][mask]))
                result["genus_test_per_class"][mode] = per_class
                result["genus_test_bootstrap"][mode] = bootstrap_ci(pred, y[test_idx])

    output_dir.mkdir(parents=True, exist_ok=True)
    labels_hash = hashlib.sha256((workdir / "v6/data/labels.tsv").read_bytes()).hexdigest()
    for mode, (model, ridge, features, train_idx, test_idx, _) in final_payloads.items():
        payload = {
            "schema": SCHEMA_VERSION,
            "mode": mode,
            "features": features,
            "descriptors": [descriptor(name) for name in features],
            "model": model.booster_.model_to_string(),
            "ridge": None if ridge is None else {
                "coef": [float(v) for v in ridge.coef_],
                "intercept": float(ridge.intercept_),
            },
            "meta": {
                "n_train": int(len(train_idx)),
                "n_test": int(len(test_idx)),
                "split": "genus_holdout",
                "ogt_min": float(y.min()),
                "ogt_max": float(y.max()),
                "feature_set": "reference_free",
                "training_data_sha256": labels_hash,
                "seed": 42,
            },
        }
        target = output_dir / ("model_%s.json.gz" % mode)
        with gzip.open(target, "wt", encoding="utf-8") as handle:
            json.dump(payload, handle, separators=(",", ":"), allow_nan=False)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("resources"))
    parser.add_argument("--metrics", type=Path, default=Path("training/v1_metrics.json"))
    parser.add_argument("--threads", type=int, default=32)
    args = parser.parse_args()
    result = train(args.workdir, args.output_dir, args.metrics, args.threads)
    print(json.dumps(result["splits"]["genus_holdout"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
