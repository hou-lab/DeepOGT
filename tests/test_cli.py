"""Regression tests for prediction and installation status."""

import contextlib
import csv
import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deepogt import _model, _pipeline, cli


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.source = self.directory / "example.fasta"
        self.source.write_text(">test\n" + "ACGT" * 250 + "\n")
        self.output = self.directory / "result.csv"
        self.output.write_text("assembly,ogt\nprevious,20.00\n")
        self.arguments = ["predict", "-i", str(self.source), "-o", str(self.output), "-q"]
        self.failed = {"id": "bad", "ogt": None, "error": "empty assembly"}
        self.good = {"id": "example", "ogt": 20.0}
        self.stderr = io.StringIO()
        self.stdout = io.StringIO()
        for mock in (
            contextlib.redirect_stderr(self.stderr),
            contextlib.redirect_stdout(self.stdout),
            patch.object(shutil, "which", return_value="/mock/tool"),
            patch.object(cli, "_probe_tools", return_value=({}, True)),
        ):
            self.enterContext(mock)

    def test_failed_batch_preserves_existing_results_and_reports_errors(self):
        with patch.object(_pipeline, "predict_many", return_value=[dict(self.failed, id="example")]):
            self.assertEqual(cli.main(self.arguments), 1)
        self.assertIn("previous", self.output.read_text())
        self.assertIn("empty assembly", self.stderr.getvalue())

    def test_partial_batch_is_reported_and_strict_mode_preserves_output(self):
        (self.directory / "bad.fasta").write_text(self.source.read_text())
        self.arguments[2] = str(self.directory)
        with patch.object(_pipeline, "predict_many", return_value=[self.good, self.failed]):
            self.assertEqual(cli.main(self.arguments + ["--strict"]), 1)
            self.assertIn("previous", self.output.read_text())
            self.assertEqual(cli.main(self.arguments), 0)
        self.assertIn("example", self.output.read_text())
        self.assertIn("empty assembly", self.stderr.getvalue())
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()),
                         ["bad.fasta", "example.fasta", "result.csv"])

    def test_short_input_is_rejected_before_pipeline_and_recorded(self):
        self.source.write_text(">short\n" + "ACGT" * 25 + "\n")
        report = self.directory / "run.json"
        with patch.object(_pipeline, "predict_many") as predict:
            self.assertEqual(cli.main(self.arguments + ["--cpu", "--strict", "--run-report", str(report)]), 1)
        predict.assert_not_called()
        result = json.loads(report.read_text())
        self.assertEqual(result["predictor"], "cpu")
        self.assertFalse(result["output_written"])
        self.assertIn("1000", result["assemblies"][0]["error"])
        self.assertIn("previous", self.output.read_text())

    def test_batch_matches_pipeline_ids_with_fasta_like_suffixes(self):
        for name in ("sample.fasta.fa", "sample.fna"):
            (self.directory / name).write_text(self.source.read_text())
        self.source.unlink()
        self.arguments[2] = str(self.directory)
        report_path = self.directory / "run.json"
        predictions = [
            {"id": "sample.fasta", "ogt": 87.2291},
            {"id": "sample", "ogt": 24.2559},
        ]

        with patch.object(_pipeline, "predict_many", return_value=predictions):
            result = cli.main(self.arguments + ["--cpu", "--strict", "--run-report", str(report_path)])

        self.assertEqual(result, 0, self.stderr.getvalue())
        report = json.loads(report_path.read_text())
        self.assertEqual(report["succeeded"], 2)
        self.assertEqual(report["failed"], 0)
        with self.output.open(newline="") as stream:
            temperatures = {row["assembly"]: row["ogt"] for row in csv.DictReader(stream)}
        self.assertEqual(temperatures, {"sample": "24.2559", "sample.fasta": "87.2291"})

    def test_report_records_partial_batch_and_csv_digest(self):
        (self.directory / "bad.fasta").write_text(">short\nACGT\n")
        self.arguments[2] = str(self.directory)
        report = self.directory / "run.json"
        with patch.object(_pipeline, "predict_many", return_value=[self.good]):
            self.assertEqual(cli.main(self.arguments + ["--cpu", "--run-report", str(report)]), 0)
        result = json.loads(report.read_text())
        self.assertEqual(result["succeeded"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["output_sha256"], hashlib.sha256(self.output.read_bytes()).hexdigest())

    def test_report_cannot_replace_csv(self):
        with patch.object(_pipeline, "predict_many") as predict:
            self.assertEqual(cli.main(self.arguments + ["--run-report", str(self.output)]), 1)
        predict.assert_not_called()
        self.assertIn("previous", self.output.read_text())

    def test_wizard_reports_total_failure(self):
        with patch.object(_pipeline, "predict_many", return_value=[dict(self.failed, id="example")]), \
             patch.object(_pipeline, "gpu_available", return_value=False), \
             patch.object(cli.sys.stdin, "isatty", return_value=True), \
             patch("builtins.input", side_effect=[str(self.source), str(self.output), "8"]):
            self.assertEqual(cli.main([]), 1)

    def test_interrupted_writer_leaves_previous_csv_intact(self):
        def broken_write(rows, path):
            path.write_text("incomplete")
            raise OSError("simulated write failure")

        with patch.object(_pipeline, "predict_many", return_value=[self.good]), \
             patch.object(cli, "_write_csv", side_effect=broken_write):
            self.assertEqual(cli.main(self.arguments), 1)
        self.assertIn("previous", self.output.read_text())
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()), ["example.fasta", "result.csv"])

    def test_info_fails_without_required_resources(self):
        with patch.dict(os.environ, {"DEEPOGT_HOME": str(self.directory)}):
            self.assertEqual(cli.main(["info"]), 1)

    def test_duplicate_assembly_ids_are_rejected_before_prediction(self):
        (self.directory / "example.fa").touch()
        self.arguments[2] = str(self.directory)
        with patch.object(_pipeline, "predict_many") as predict:
            self.assertEqual(cli.main(self.arguments), 2)
        predict.assert_not_called()
        self.assertIn("duplicate assembly ID", self.stderr.getvalue())
        self.assertIn("previous", self.output.read_text())

    def test_nonfinite_prediction_is_a_failure(self):
        with patch.object(_pipeline, "predict_many", return_value=[dict(self.good, ogt=float("nan"))]):
            self.assertEqual(cli.main(self.arguments + ["--strict"]), 1)
        self.assertIn("previous", self.output.read_text())

    def test_quiet_wizard_does_not_change_predictor_choice(self):
        with patch.dict(os.environ, {"DEEPOGT_QUIET": "1"}), \
             patch.object(_pipeline, "gpu_available", return_value=True), \
             patch.object(cli.sys.stdin, "isatty", return_value=True), \
             patch("builtins.input", side_effect=[str(self.source), str(self.output), "8", "y"]), \
             patch.object(cli, "_predict", return_value=0) as predict:
            self.assertEqual(cli.main([]), 0)
        self.assertEqual(predict.call_args.args[3], "gpu")

    def test_info_rejects_corrupt_model_resource(self):
        resources = self.directory / "resources"
        resources.mkdir()
        (resources / "model_cpu.json.gz").write_bytes(b"corrupt model")
        (resources / "SHA256SUMS").write_text(
            hashlib.sha256(b"valid model").hexdigest() + "  resources/model_cpu.json.gz\n"
        )
        with patch.dict(os.environ, {"DEEPOGT_HOME": str(self.directory)}), \
             patch.object(_model, "get_predictor"):
            self.assertEqual(cli.main(["info"]), 1)
        self.assertIn("model_cpu.json.gz failed SHA-256 verification", self.stdout.getvalue())

    def test_explicit_gpu_fails_before_running_if_cuda_unavailable(self):
        with patch.object(_pipeline, "gpu_available", return_value=False), \
             patch.object(_pipeline, "predict_many") as predict:
            self.assertEqual(cli.main(self.arguments + ["--gpu"]), 1)
        predict.assert_not_called()
        self.assertIn("CUDA", self.stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
