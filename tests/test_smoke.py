"""Smoke tests for the shipped command line interface."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SmokeTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "deepogt", *args], cwd=str(ROOT),
            capture_output=True, text=True,
            env=dict(os.environ, DEEPOGT_HOME=str(ROOT), PYTHONPATH=str(ROOT),
                     PYTHONDONTWRITEBYTECODE="1"),
        )

    def test_help_lists_commands(self):
        proc = self.run_cli("--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("predict", proc.stdout)
        self.assertIn("info", proc.stdout)

    def test_version(self):
        proc = self.run_cli("--version")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "deepogt v1.0.0")

    def test_examples_exist(self):
        genomes = sorted((ROOT / "examples" / "genomes").glob("*.fasta"))
        self.assertEqual(len(genomes), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
