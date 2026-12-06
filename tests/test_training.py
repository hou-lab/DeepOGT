"""Tests for the reproducible v1 model-training helpers."""
import unittest

from training.train_v1 import descriptor, encode_kmer


class TrainingHelperTests(unittest.TestCase):
    def test_protein_dipeptide_descriptor(self):
        self.assertEqual(descriptor("B_dp_RK"), [0, 14, 8])

    def test_kmer_descriptor(self):
        self.assertEqual(descriptor("A_kmer6_GACTAA"), [7, encode_kmer("GACTAA")])

    def test_rna_descriptor(self):
        self.assertEqual(descriptor("D_trna_gc"), [9, 0, 0])

    def test_reference_features_are_rejected(self):
        with self.assertRaises(ValueError):
            descriptor("F_freq_OG7|MMPL")


if __name__ == "__main__":
    unittest.main()
