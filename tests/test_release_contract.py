"""Release-contract checks for DeepOGT v1.0.0."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReleaseContractTests(unittest.TestCase):
    def test_no_unlicensed_or_compiled_runtime_assets(self):
        self.assertFalse((ROOT / "db/ref.dmnd").exists())
        self.assertFalse((ROOT / "resources/reference_labels.pkg").exists())
        self.assertFalse((ROOT / "resources/model_cpu.pkg").exists())
        self.assertFalse((ROOT / "resources/model_gpu.pkg").exists())
        self.assertEqual(list((ROOT / "deepogt").glob("*.so")), [])

    def test_version_is_consistent(self):
        init = (ROOT / "deepogt/__init__.py").read_text()
        citation = (ROOT / "CITATION.cff").read_text()
        self.assertIn('__version__ = "v1.0.0"', init)
        self.assertIn("version: 1.0.0", citation)
        self.assertNotIn("example.invalid", citation)

    def test_release_builder_check_passes(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools/build_release.py"), "--check"],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_readme_documents_six_column_output(self):
        text = (ROOT / "RELEASE_README.zh-CN.md").read_text()
        self.assertIn("assembly,ogt,n_contigs,total_bp,n_proteins,warnings", text)

    def test_release_file_set_includes_manifests(self):
        from tools.build_release import release_files
        names = {str(path.relative_to(ROOT)) for path in release_files()}
        self.assertIn("resources/SHA256SUMS", names)
        self.assertIn("resources/CODE_SHA256SUMS", names)

    def test_barrnap_runtime_dependency_is_installed(self):
        from deepogt import cli
        environment = (ROOT / "environment.yml").read_text()
        lock = (ROOT / "conda-linux-64.lock").read_text()
        self.assertIn("diamond=2.2.9", environment)
        self.assertIn("diamond-2.2.9", lock)
        self.assertIn("diamond", cli.REQUIRED_TOOLS)


if __name__ == "__main__":
    unittest.main()
