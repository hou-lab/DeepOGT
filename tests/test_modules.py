"""Tests for readable modules and core-module compatibility guards."""
import gzip
import hashlib
import tempfile
import unittest
from pathlib import Path

import numpy as np

from deepogt import _pipeline, embedding, fasta


class ReadableModuleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_streaming_digest_matches_file(self):
        path = self.root / "digest.fa"
        path.write_text(">x\n" + "ACGT" * 250 + "\n")
        result = fasta.inspect_assembly(path)
        self.assertEqual(result["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_low_complexity_sequence_is_rejected(self):
        path = self.root / "poly.fa"
        path.write_text(">x\n" + "A" * 5000 + "\n")
        with self.assertRaisesRegex(ValueError, "low-complexity"):
            fasta.inspect_assembly(path)

    def test_fasta_errors_include_path(self):
        path = self.root / "bad.fa"
        path.write_text("ACGT\n")
        with self.assertRaisesRegex(ValueError, "bad.fa"):
            fasta.inspect_assembly(path)

    def test_gzip_magic_without_suffix(self):
        path = self.root / "compressed.data"
        with gzip.open(path, "wt") as handle:
            handle.write(">x\n" + "ACGT" * 250 + "\n")
        self.assertEqual(fasta.inspect_assembly(path)["called"], 1000)

    def test_gzip_suffix_accepts_iupac(self):
        path = self.root / "valid.fna.gz"
        with gzip.open(path, "wt") as handle:
            handle.write(">x\n" + "ACGT" * 250 + "RYN\n")
        self.assertEqual(fasta.inspect_assembly(path)["unambiguous_bases"], 1000)
        with gzip.open(path, "wt") as handle:
            handle.write(">x\n" + "ACGT" * 249 + "RYN\n")
        with self.assertRaises(ValueError):
            fasta.inspect_assembly(path)

    def test_empty_protein_sequences_are_rejected(self):
        path = self.root / "proteins.faa"
        path.write_text(">empty\n>valid\nACDE\n")
        with self.assertRaises(embedding.EmbeddingError):
            embedding.read_sequences(path)

    def test_invalid_windows_are_rejected(self):
        with self.assertRaises(ValueError):
            embedding.split_windows("ACDE", max_residues=10, overlap=10)

    def test_projector_validates_shapes(self):
        path = self.root / "projector.npz"
        np.savez(path, channel_mean=np.zeros(4), channel_std=np.ones(4),
                 components=np.eye(4), pca_mean=np.zeros(4),
                 qcenter=np.zeros(4), qhalf=np.ones(4))
        with self.assertRaises(embedding.EmbeddingError):
            embedding.Projector(path).project(np.zeros((2, 3)))


if __name__ == "__main__":
    unittest.main()
