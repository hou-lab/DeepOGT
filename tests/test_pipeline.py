"""End-to-end tests; enable with DEEPOGT_E2E=1 and DEEPOGT_E2E_GPU=1."""
import csv
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "bin/deepogt"
ENABLED = os.environ.get("DEEPOGT_E2E") == "1"
GPU_ENABLED = ENABLED and os.environ.get("DEEPOGT_E2E_GPU") == "1"
CPU_EXPECTED = {"GCF_014646555.1": 87.2291, "GCF_018860385.1": 24.2559,
                "GCF_945882885.1": 20.4650}


@unittest.skipUnless(ENABLED, "set DEEPOGT_E2E=1 to run end-to-end tests")
class PipelineTests(unittest.TestCase):
    def test_rejects_short_input_and_preserves_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fasta = root / "short.fasta"
            fasta.write_text(">short\n" + "ACGT" * 25 + "\n")
            output = root / "result.csv"
            output.write_text("previous\n")
            report_path = root / "report.json"
            proc = subprocess.run([str(LAUNCHER), "predict", "--cpu", "--strict", "-q",
                                   "-i", str(fasta), "-o", str(output),
                                   "--run-report", str(report_path)], capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertEqual(output.read_text(), "previous\n")
            report = json.loads(report_path.read_text())
            self.assertEqual(report["failed"], 1)
            self.assertFalse(report["output_written"])
            self.assertIn("1000", report["assemblies"][0]["error"])

    def test_predict_example_genomes(self):
        genomes = ROOT / "examples/genomes"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "result.csv"
            env = dict(os.environ, TMPDIR=tmp)
            proc = subprocess.run([str(LAUNCHER), "predict", "-i", str(genomes), "-o", str(out),
                                   "--cpu", "--strict", "--threads", "8", "-q"],
                                  capture_output=True, text=True, timeout=3600, env=env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with out.open() as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), len(CPU_EXPECTED))
            self.assertEqual({row["assembly"] for row in rows}, set(CPU_EXPECTED))
            for row in rows:
                self.assertLess(abs(float(row["ogt"]) - CPU_EXPECTED[row["assembly"]]), 0.02, row)
            self.assertEqual(sorted(Path(tmp).iterdir()), [out])

    @unittest.skipUnless(GPU_ENABLED, "set DEEPOGT_E2E_GPU=1 to run the GPU test")
    def test_gpu_compressed_input(self):
        assembly = "GCF_014646555.1"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = root / "input data"
            inputs.mkdir()
            with (ROOT / "examples/genomes" / (assembly + ".fasta")).open("rb") as source:
                with gzip.open(inputs / (assembly + ".fna.gz"), "wb") as output:
                    shutil.copyfileobj(source, output)
            output = root / "result.csv"
            report_path = root / "report.json"
            proc = subprocess.run([str(LAUNCHER), "predict", "--gpu", "--strict", "--threads", "2",
                                   "-i", str(inputs), "-o", str(output), "--run-report", str(report_path)],
                                  capture_output=True, text=True, timeout=3600, env=dict(os.environ, TMPDIR=tmp))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with output.open() as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["assembly"], assembly)
            self.assertLess(abs(float(rows[0]["ogt"]) - 83.7662), 0.1, rows)
            report = json.loads(report_path.read_text())
            self.assertEqual(report["predictor"], "gpu")
            self.assertEqual(report["failed"], 0)
            self.assertEqual(report["output_sha256"], hashlib.sha256(output.read_bytes()).hexdigest())
            self.assertEqual(set(root.iterdir()), {inputs, output, report_path})


if __name__ == "__main__":
    if not ENABLED:
        print("skipped: set DEEPOGT_E2E=1 to run the end-to-end test")
        sys.exit(0)
    unittest.main(verbosity=2)
