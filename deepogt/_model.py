"""Open, auditable model loading and scoring for DeepOGT.

Each predictor is stored as gzip-compressed JSON containing an ordered descriptor
table, a LightGBM model and optional ridge calibration for the protein-language
model block. No sealed payloads or embedded keys are used.
"""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path

import numpy as np

MODES = ("gpu", "cpu")
SCHEMA_VERSION = 4


class ModelError(RuntimeError):
    pass


def home_dir() -> Path:
    env = os.environ.get("DEEPOGT_HOME")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent.parent
    if (here / "resources").is_dir():
        return here
    raise ModelError("cannot locate the deepogt data directory; set DEEPOGT_HOME")


def resource_path(name: str) -> Path:
    return home_dir() / "resources" / name


def model_resource_name(mode: str) -> str:
    if mode not in MODES:
        raise ModelError("unknown predictor %r" % (mode,))
    return "model_%s.json.gz" % mode


class Predictor:
    def __init__(self, mode: str, num_threads: int = 8):
        if mode not in MODES:
            raise ModelError("unknown predictor %r" % (mode,))
        self.mode = mode
        self.num_threads = max(1, min(int(num_threads), 40))
        path = resource_path(model_resource_name(mode))
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                payload = json.load(handle)
        except FileNotFoundError as exc:
            raise ModelError("predictor resource is missing: %s" % path) from exc
        except (OSError, ValueError) as exc:
            raise ModelError("predictor resource is unreadable: %s" % exc) from exc
        if int(payload.get("schema", 0)) != SCHEMA_VERSION:
            raise ModelError("unsupported model resource schema; reinstall deepogt")
        self.descriptors = [tuple(int(v) for v in d) for d in payload["descriptors"]]
        self.features = list(payload.get("features") or [])
        self.meta = dict(payload.get("meta") or {})
        self._model = self._load_booster(payload["model"])
        ridge = payload.get("ridge")
        self._coef = np.asarray(ridge["coef"], dtype=np.float64) if ridge else None
        self._intercept = float(ridge["intercept"]) if ridge else 0.0
        if self._coef is not None and self._coef.shape != (512,):
            raise ModelError("invalid protein-language-model calibration width")
        self.width = len(self.descriptors)

    @staticmethod
    def _load_booster(text: str):
        try:
            import lightgbm as lgb
        except ImportError as exc:
            raise ModelError("lightgbm is not installed; run the installer first") from exc
        return lgb.Booster(model_str=text)

    @property
    def uses_embedding(self) -> bool:
        return self._coef is not None

    def embedding_column(self, plm) -> float:
        return float(np.asarray(plm, dtype=np.float64) @ self._coef + self._intercept)

    def score(self, row, plm=None) -> float:
        row = np.asarray(row, dtype=np.float64).reshape(1, -1)
        if row.shape[1] != self.width:
            raise ModelError("feature width mismatch")
        if self._coef is not None:
            if plm is None:
                raise ModelError("this predictor needs a proteome embedding")
            block = np.hstack([np.asarray(plm, dtype=np.float64).reshape(1, -1),
                               row, np.asarray([[self.embedding_column(plm)]])])
        else:
            block = row
        value = float(self._model.predict(block, num_threads=self.num_threads)[0])
        lo = self.meta.get("ogt_min")
        hi = self.meta.get("ogt_max")
        if lo is not None and hi is not None:
            value = min(max(value, float(lo)), float(hi))
        return value


_CACHE = {}


def get_predictor(mode: str, num_threads: int = 8) -> Predictor:
    path = resource_path(model_resource_name(mode))
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size, int(num_threads))
    if key not in _CACHE:
        _CACHE[key] = Predictor(mode, num_threads=num_threads)
    return _CACHE[key]


def available_modes() -> tuple:
    out = []
    for mode in MODES:
        try:
            if resource_path(model_resource_name(mode)).is_file():
                out.append(mode)
        except ModelError:
            continue
    return tuple(out)
