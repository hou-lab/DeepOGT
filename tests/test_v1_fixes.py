"""Failing regressions for the DeepOGT v1.0.0 release fixes."""
import contextlib
import gzip
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deepogt import __version__, _model, _pipeline, cli


class InputCollectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.content = ">c\n" + "ACGT" * 250 + "\n"

    def write(self, name, compressed=False):
        path = self.root / name
        if compressed:
            with gzip.open(path, "wt") as handle:
                handle.write(self.content)
        else:
            path.write_text(self.content)
        return path

    def test_nonrecursive_directory_excludes_annotation_sidecars(self):
        genome = self.write("GCF_000001.1_genomic.fna")
        self.write("GCF_000001.1_cds_from_genomic.fna")
        self.write("GCF_000001.1_rna.fna")
        self.assertEqual(cli._collect_assemblies(self.root, recursive=False), [genome])

    def test_recursive_directory_excludes_compressed_sidecars(self):
        genome = self.write("GCF_000001.1_genomic.fna.gz", compressed=True)
        self.write("GCF_000001.1_cds_from_genomic.fna.gz", compressed=True)
        self.write("GCF_000001.1_rna.fna.gz", compressed=True)
        self.assertEqual(cli._collect_assemblies(self.root, recursive=True), [genome])

    def test_prepare_input_detects_gzip_by_magic_without_suffix(self):
        source = self.write("compressed.data", compressed=True)
        work = self.root / "work"
        work.mkdir()
        target = _pipeline._prepare_input(source, work)
        self.assertEqual(target.read_bytes(), self.content.encode())

    def test_prepare_input_accepts_plain_text_with_gz_suffix(self):
        source = self.write("plain.fna.gz")
        work = self.root / "work"
        work.mkdir()
        target = _pipeline._prepare_input(source, work)
        self.assertEqual(target.read_bytes(), self.content.encode())


class ResumeVersionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fasta = self.root / "sample.fasta"
        self.fasta.write_text(">c\n" + "ACGT" * 250 + "\n")
        self.output = self.root / "result.csv"
        self.report = self.root / "run.json"
        self.row = {"id": "sample", "ogt": 20.0, "n_proteins": 2000,
                    "n_contigs": 1, "total_bp": 1000, "warnings": []}
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(cli, "_probe_tools", return_value=({}, True)))

    def old_report(self, software_version, resources):
        cli._write_csv([{"assembly": "sample", "ogt": 20.0}], self.output)
        payload = {
            "software_version": software_version,
            "resource_sha256": resources,
            "output": str(self.output),
            "output_sha256": cli.file_sha256(self.output),
            "assemblies": [{"assembly": "sample", "input_sha256": cli.file_sha256(self.fasta),
                            "mode": "cpu", "ogt": 20.0, "n_proteins": 2000,
                            "n_contigs": 1, "total_bp": 1000, "warnings": []}],
        }
        self.report.write_text(json.dumps(payload))

    def run_resume(self):
        with patch.object(_pipeline, "predict_many", return_value=[self.row]) as predict:
            rc = cli.main(["predict", "-i", str(self.fasta), "-o", str(self.output),
                           "--cpu", "-q", "--resume", "--run-report", str(self.report)])
        return rc, predict

    def test_resume_rejects_changed_software_version(self):
        self.old_report("v0.0.0", {})
        rc, predict = self.run_resume()
        self.assertEqual(rc, 0)
        predict.assert_called_once()

    def test_resume_rejects_changed_resource_hashes(self):
        self.old_report(__version__, {"resources/model_cpu.json.gz": {"sha256": "0" * 64}})
        rc, predict = self.run_resume()
        self.assertEqual(rc, 0)
        predict.assert_called_once()


class OutputAndPreflightTests(unittest.TestCase):
    def test_csv_formula_with_leading_whitespace_is_neutralized(self):
        self.assertEqual(cli._csv_cell("\t=cmd"), "'\t=cmd")
        self.assertEqual(cli._csv_cell("  +cmd"), "'  +cmd")
        self.assertEqual(cli._csv_cell("\r@cmd"), "'\r@cmd")

    def test_predict_rejects_broken_tool_before_prediction(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fasta = root / "sample.fasta"
            fasta.write_text(">c\n" + "ACGT" * 250 + "\n")
            output = root / "result.csv"
            broken = ({"prodigal": {"ready": False, "error": "boom"}}, False)
            with patch.object(cli, "_probe_tools", return_value=broken), \
                 patch.object(_pipeline, "predict_many", return_value=[]) as predict, \
                 contextlib.redirect_stderr(io.StringIO()):
                rc = cli.main(["predict", "-i", str(fasta), "-o", str(output), "--cpu", "-q"])
            self.assertEqual(rc, 1)
            predict.assert_not_called()


class ReferenceFreePipelineTests(unittest.TestCase):
    def test_pipeline_predicts_without_reference_database_or_labels(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fasta = root / "sample.fasta"
            fasta.write_text(">c\n" + "ACGT" * 250 + "\n")
            work = root / "work"
            work.mkdir()
            products = {
                "proteins": str(work / "proteins.faa"),
                "rrna_fa": str(work / "rrna.fna"),
                "trna_fa": str(work / "trna.fna"),
                "trna_out": str(work / "trna.out"),
                "rrna_gff": str(work / "rrna.gff"),
                "stats": {"n_contigs": 1, "total_bp": 1000, "n50": 1000, "max_contig": 1000},
            }
            (work / "proteins.faa").write_text(">p\n" + "M" * 100 + "\n")

            class DummyPredictor:
                descriptors = []
                uses_embedding = False

                def score(self, row, plm=None):
                    return 20.0

            with patch.dict(os.environ, {"DEEPOGT_HOME": str(root)}), \
                 patch.object(_pipeline, "resolve_mode", return_value="cpu"), \
                 patch.object(_model, "get_predictor", return_value=DummyPredictor()), \
                 patch.object(_pipeline._annotate, "call_genes", return_value=products):
                row = _pipeline.predict_assembly(fasta, mode="cpu")
            self.assertEqual(row["ogt"], 20.0)
            self.assertFalse(hasattr(_pipeline._annotate, "transfer_labels"))


class GpuSelfCheckTests(unittest.TestCase):
    def test_gpu_info_checks_projector_and_predictor_score(self):
        import numpy as np

        class DummyEmbedder:
            def __init__(self, *args, **kwargs):
                pass

            def embed(self, sequences):
                return np.zeros((1, 1280), dtype=np.float32)

        class DummyProjector:
            def __init__(self, path):
                pass

            def species_vector(self, vector):
                return np.zeros(512, dtype=np.float32)

        class DummyPredictor:
            width = 1

            def __init__(self):
                self.scored = False

            def score(self, row, plm=None):
                self.scored = True
                return 20.0

        predictor = DummyPredictor()
        tools = {name: {"ready": True, "path": "/mock/tool", "version": "mock", "returncode": 0}
                 for name in cli.REQUIRED_TOOLS}
        with patch.object(cli, "_probe_tools", return_value=(tools, True)), \
             patch.object(cli, "_resource_errors", return_value=[]), \
             patch.object(cli.subprocess, "run"), \
             patch.object(_model, "get_predictor", return_value=predictor), \
             patch.object(_pipeline, "gpu_available", return_value=True), \
             patch("deepogt.embedding.EsmEmbedder", DummyEmbedder), \
             patch("deepogt.embedding.Projector", DummyProjector):
            report = cli._check_environment(gpu=True)
        self.assertTrue(report["ready"], report)
        self.assertTrue(predictor.scored)
        self.assertEqual(report["gpu_test_width"], 1280, report)


if __name__ == "__main__":
    unittest.main()
