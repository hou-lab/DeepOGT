"""Frozen protein-language-model embedding of a proteome.

The predictor that uses this block consumes a fixed 512-dimensional species
vector: ESM-2 650M embeddings of 1,024-residue windows (128 overlap, pooled by
length), projected with a frozen basis and finally averaged over the proteome.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

ALLOWED = set("LAGVSERTIDPKQNFYMHCWXBUZO")
AA_LOW, AA_HIGH = 4, 30
MAX_RESIDUES, OVERLAP = 1024, 128


class EmbeddingError(RuntimeError):
    pass


def read_sequences(path):
    sequences, current, started = [], [], False
    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.startswith(">"):
                if started:
                    sequences.append("".join(current))
                current, started = [], True
            else:
                current.append(line.strip())
    if started:
        sequences.append("".join(current))
    cleaned = ["".join(c for c in s.upper() if c in ALLOWED) for s in sequences]
    if not any(cleaned):
        raise EmbeddingError("no valid protein sequences in the proteome file")
    if any(not sequence for sequence in cleaned):
        raise EmbeddingError("empty or invalid protein sequence in the proteome file")
    return cleaned


def split_windows(seq, max_residues=MAX_RESIDUES, overlap=OVERLAP):
    if not 0 <= overlap < max_residues:
        raise ValueError("window overlap must satisfy 0 <= overlap < max_residues")
    if len(seq) <= max_residues:
        return [(seq, len(seq))]
    step = max_residues - overlap
    out, start = [], 0
    while start < len(seq):
        window = seq[start:start + max_residues]
        out.append((window, len(window)))
        if start + max_residues >= len(seq):
            break
        start += step
    return out


class Projector:
    """Standardization -> projection -> quantization -> proteome mean."""

    def __init__(self, path):
        data = np.load(path)
        self.channel_mean = data["channel_mean"].astype(np.float32)
        self.channel_std = data["channel_std"].astype(np.float32)
        self.components = data["components"].astype(np.float32)
        self.pca_mean = data["pca_mean"].astype(np.float32)
        self.qcenter = data["qcenter"].astype(np.float32)
        self.qhalf = data["qhalf"].astype(np.float32)

    def project(self, embeddings):
        x = np.asarray(embeddings, dtype=np.float32)
        if x.ndim != 2 or x.shape[1] != self.channel_mean.shape[0]:
            raise EmbeddingError("unexpected embedding width")
        z = (x - self.channel_mean) / self.channel_std
        pcs = (z - self.pca_mean) @ self.components.T
        q = np.clip(np.rint((pcs - self.qcenter) / self.qhalf * 127.0), -128, 127)
        return q / 127.0 * self.qhalf + self.qcenter

    def species_vector(self, embeddings):
        projected = self.project(embeddings)
        if projected.shape[0] == 0:
            raise EmbeddingError("cannot average an empty proteome")
        return projected.mean(axis=0).astype(np.float32)


class EsmEmbedder:
    """Thin wrapper around the transformers ESM model."""

    def __init__(self, model_dir, device="auto", batch_size=4):
        try:
            import torch
            from transformers import EsmModel, EsmTokenizer
        except ImportError as exc:
            raise EmbeddingError("torch and transformers are required for GPU mode") from exc
        self._torch = torch
        self.model_dir = Path(model_dir)
        if not self.model_dir.is_dir():
            raise EmbeddingError("the bundled protein language model folder is missing")
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = device
        dtype = torch.float16 if str(device).startswith("cuda") else torch.float32
        self.tokenizer = EsmTokenizer.from_pretrained(str(self.model_dir),
                                                      local_files_only=True)
        self.model = (EsmModel.from_pretrained(str(self.model_dir),
                                               attn_implementation="sdpa",
                                               torch_dtype=dtype,
                                               local_files_only=True)
                      .to(self.device).eval())
        self.batch_size = max(1, int(batch_size))

    def embed(self, sequences):
        torch = self._torch
        items = []
        for i, seq in enumerate(sequences):
            for window, weight in split_windows(seq):
                items.append((i, window, weight))
        lengths = np.asarray([len(w) + 2 for _, w, _ in items])
        hidden = int(self.model.config.hidden_size)
        acc = np.zeros((len(sequences), hidden), dtype=np.float64)
        wsum = np.zeros(len(sequences), dtype=np.float64)
        order = np.argsort(lengths)
        for start in range(0, len(order), self.batch_size):
            batch = order[start:start + self.batch_size]
            enc = self.tokenizer([items[i][1] for i in batch], return_tensors="pt",
                                 padding=True)
            ids = enc["input_ids"].to(self.device)
            mask = enc["attention_mask"].to(self.device)
            with torch.inference_mode():
                states = self.model(input_ids=ids, attention_mask=mask).last_hidden_state
            keep = (ids >= AA_LOW) & (ids <= AA_HIGH)
            pooled = (states.float() * keep.unsqueeze(-1)).sum(1) / keep.sum(1, keepdim=True).clamp(min=1)
            pooled = pooled.detach().cpu().numpy()
            for row, index in enumerate(batch):
                i, _, weight = items[index]
                acc[i] += pooled[row] * weight
                wsum[i] += weight
        return (acc / np.maximum(wsum, 1.0)[:, None]).astype(np.float32)
