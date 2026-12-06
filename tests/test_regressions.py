"""Regression tests for the v1.1.0 audit findings."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deepogt import _pipeline, cli


class AuditRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fasta = self.root / "GCF_000001.1_ASM1_genomic.fna"
        self.fasta.write_text(">c\n" + "ACGT" * 250 + "\n")
        self.output = self.root / "result.csv"
        self.row = {"id": self.fasta.stem, "ogt": 20.0,
                    "n_proteins": 2000, "n_contigs": 1, "total_bp": 1000,
                    "warnings": [], "stats": {}}
        self.stderr = io.StringIO()
        self.stdout = io.StringIO()
        self.real_probe_tools = cli._probe_tools
        for manager in (contextlib.redirect_stderr(self.stderr),
                        contextlib.redirect_stdout(self.stdout),
                        patch.object(cli.shutil, "which", return_value="/mock/tool"),
                        patch.object(cli, "_probe_tools", return_value=({}, True))):
            self.enterContext(manager)

    def predict(self, *extra, row=None):
        with patch.object(_pipeline, "predict_many", return_value=[row or self.row]):
            return cli.main(["predict", "-i", str(self.fasta), "-o", str(self.output),
                             "--cpu", "-q", *extra])

    def test_unwritable_report_preserves_successful_csv(self):
        self.output.write_text("old\n")
        with patch.object(cli, "_write_report", side_effect=OSError("disk full")):
            rc = self.predict("--run-report", str(self.root / "run.json"))
        self.assertEqual(rc, 0)
        self.assertIn("20.0000", self.output.read_text())
        self.assertIn("warning: could not write run report", self.stderr.getvalue())

    def test_output_directory_checked_before_prediction(self):
        blocker = self.root / "not-a-directory"
        blocker.write_text("x")
        self.output = blocker / "result.csv"
        with patch.object(_pipeline, "predict_many") as predict:
            rc = self.predict()
        self.assertEqual(rc, 2)
        predict.assert_not_called()
        self.assertIn("output directory", self.stderr.getvalue())

    def test_report_directory_checked_before_prediction(self):
        blocker = self.root / "not-a-directory"
        blocker.write_text("x")
        with patch.object(_pipeline, "predict_many") as predict:
            rc = self.predict("--run-report", str(blocker / "run.json"))
        self.assertEqual(rc, 2)
        predict.assert_not_called()

    def test_quality_fields_are_preserved_in_csv_and_report(self):
        self.row["warnings"] = ["only 1 proteins; predictions are noisy below ~1,000"]
        report = self.root / "run.json"
        self.assertEqual(self.predict("--run-report", str(report)), 0)
        self.assertIn("only 1 proteins", self.stderr.getvalue())
        data = json.loads(report.read_text())
        self.assertEqual(data["assemblies"][0]["n_proteins"], 2000)
        self.assertEqual(data["assemblies"][0]["warnings"], self.row["warnings"])
        self.assertIn("n_proteins", self.output.read_text())

    def test_low_quality_prediction_requires_override(self):
        self.row["n_proteins"] = 1
        self.assertEqual(self.predict(), 1)
        self.assertFalse(self.output.exists())
        self.assertIn("low-quality", self.stderr.getvalue())
        self.assertEqual(self.predict("--allow-low-quality"), 0)

    def test_recursive_ncbi_accession_and_resume(self):
        nested = self.root / "nested" / "GCF_000001.1"
        nested.mkdir(parents=True)
        source = nested / self.fasta.name
        self.fasta.rename(source)
        self.row["id"] = source.stem
        report = self.root / "resume.json"
        args = ["predict", "-i", str(self.root), "-o", str(self.output),
                "--recursive", "--id-from", "accession", "--cpu", "-q",
                "--resume", "--run-report", str(report)]
        with patch.object(_pipeline, "predict_many", return_value=[self.row]) as predict:
            self.assertEqual(cli.main(args), 0)
        self.assertEqual(predict.call_count, 1)
        self.assertIn("GCF_000001.1", self.output.read_text())
        with patch.object(_pipeline, "predict_many") as predict:
            self.assertEqual(cli.main(args), 0)
        predict.assert_not_called()

    def test_out_of_range_threads_are_reported(self):
        self.assertEqual(cli._resolve_threads("100"), 40)
        self.assertIn("threads", self.stderr.getvalue())

    def test_invalid_mode_never_silently_selects_gpu(self):
        with self.assertRaises(ValueError):
            _pipeline.resolve_mode("bogus")

    def test_csv_formula_is_neutralized(self):
        cli._write_csv([{"assembly": "=1+1", "ogt": 20.0}], self.output)
        self.assertIn("'=1+1", self.output.read_text())

    def test_broken_tool_is_not_ready(self):
        process = subprocess.CompletedProcess(["broken"], 127, "", "boom")
        with patch.object(cli.shutil, "which", return_value="/broken"), \
             patch.object(cli.subprocess, "run", return_value=process), \
             patch.object(cli, "_probe_tools", self.real_probe_tools):
            tools, ready = cli._probe_tools()
        self.assertFalse(ready)
        self.assertFalse(tools["prodigal"]["ready"])

    def test_early_failure_still_writes_report(self):
        report = self.root / "early.json"
        with patch.object(cli, "_collect_assemblies", side_effect=ValueError("bad input")):
            rc = cli.main(["predict", "-i", str(self.fasta), "-o", str(self.output),
                           "--run-report", str(report)])
        self.assertEqual(rc, 2)
        data = json.loads(report.read_text())
        self.assertFalse(data["output_written"])
        self.assertEqual(data["error"], "bad input")

    def test_early_failure_never_overwrites_input_or_existing_report(self):
        original = self.fasta.read_bytes()
        with patch.object(cli, "_collect_assemblies", side_effect=ValueError("bad input")):
            rc = cli.main(["predict", "-i", str(self.fasta), "-o", str(self.output),
                           "--run-report", str(self.fasta)])
        self.assertEqual(rc, 2)
        self.assertEqual(self.fasta.read_bytes(), original)
        report = self.root / "existing.json"
        report.write_text('{"assemblies": [1], "output_sha256": "keep"}')
        with patch.object(cli, "_collect_assemblies", side_effect=ValueError("bad input")):
            rc = cli.main(["predict", "-i", str(self.root / "missing"), "-o", str(self.output),
                           "--run-report", str(report)])
        self.assertEqual(rc, 2)
        self.assertIn('"keep"', report.read_text())

    def test_recursive_accession_ignores_annotation_files(self):
        directory = self.root / "GCF_000001.1"
        directory.mkdir()
        genomic = directory / "GCF_000001.1_ASM1_genomic.fna"
        content = self.fasta.read_text()
        genomic.write_text(content)
        self.fasta.unlink()
        (directory / "GCF_000001.1_cds_from_genomic.fna").write_text(content)
        (directory / "GCF_000001.1_rna.fna").write_text(content)
        (directory / "GCF_000001.1_protein.faa").write_text(">p\nACDE\n")
        paths = cli._collect_assemblies(self.root, recursive=True)
        self.assertEqual(paths, [genomic])

    def test_resume_revalidates_quality_and_predictor(self):
        report = self.root / "resume.json"
        record = {"assembly": self.fasta.stem, "input_sha256": cli.file_sha256(self.fasta),
                  "ogt": 20.0, "n_proteins": 1, "mode": "cpu", "warnings": []}
        cli._write_csv([{"assembly": self.fasta.stem, "ogt": 20.0}], self.output)
        report.write_text(json.dumps({"output": str(self.output),
                                      "output_sha256": cli.file_sha256(self.output),
                                      "assemblies": [record]}))
        self.row["n_proteins"] = 1
        self.assertEqual(self.predict("--resume", "--run-report", str(report)), 1)
        self.assertTrue(self.output.exists())

    def test_manifest_comments_and_blank_lines(self):
        home = self.root / "home"
        (home / "resources").mkdir(parents=True)
        (home / "resources/model_cpu.json.gz").write_bytes(b"model")
        (home / "resources/SHA256SUMS").write_text(
            "# comment\n\n" + cli.hashlib.sha256(b"model").hexdigest() + "  resources/model_cpu.json.gz\n")
        self.assertEqual(list(cli._resource_errors(home, ["resources/model_cpu.json.gz"])), [])


if __name__ == "__main__":
    unittest.main()
