"""Installer, launcher and release-contract regression tests."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from deepogt import cli

ROOT = Path(__file__).resolve().parents[1]


class InstallTests(unittest.TestCase):
    def run_install(self, *args, env=None):
        return subprocess.run(["bash", str(ROOT / "install.sh"), *args],
                              capture_output=True, text=True, env=env, timeout=30)

    def test_installer_syntax(self):
        proc = subprocess.run(["bash", "-n", str(ROOT / "install.sh")], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_launcher_disables_bytecode_and_network_and_sets_threads(self):
        text = (ROOT / "bin/deepogt").read_text()
        self.assertIn("PYTHONDONTWRITEBYTECODE=1", text)
        self.assertIn("HF_HUB_OFFLINE=1", text)
        self.assertIn("OPENBLAS_NUM_THREADS", text)
        self.assertIn("--threads", text)
        self.assertIn("${CUDA_VISIBLE_DEVICES:-0}", text)
        self.assertIn('exec "$ROOT/env/bin/python" -B', text)

    def test_no_register_does_not_edit_home(self):
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home)
            proc = self.run_install("--help", env=env)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(list(Path(home).iterdir()), [])

    def test_unregister_removes_only_owned_links(self):
        with tempfile.TemporaryDirectory() as home:
            bindir = Path(home) / ".local/bin"
            bindir.mkdir(parents=True)
            link = bindir / "deepogt"
            link.symlink_to(ROOT / "bin/deepogt")
            bashrc = Path(home) / ".bashrc"
            bashrc.write_text("# user\n# DeepOGT command path\nexport PATH=x\n# end DeepOGT\n")
            proc = self.run_install("--unregister", env=dict(os.environ, HOME=home))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(link.exists())
            self.assertEqual(bashrc.read_text(), "# user\n")

    def test_unregister_works_without_environment_and_preserves_legacy_user_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "install"
            root.mkdir()
            script = root / "install.sh"
            script.write_bytes((ROOT / "install.sh").read_bytes())
            home = Path(directory) / "home"
            bindir = home / ".local/bin"
            bindir.mkdir(parents=True)
            (bindir / "deepogt").symlink_to(root / "bin/deepogt")
            bashrc = home / ".bashrc"
            bashrc.write_text("alias ll=ls\n# DeepOGT command path\nexport PATH=x\nalias keep=yes\n")
            proc = subprocess.run(["bash", str(script), "--unregister"],
                                  capture_output=True, text=True, env=dict(os.environ, HOME=str(home)))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse((bindir / "deepogt").exists())
            self.assertIn("alias keep=yes", bashrc.read_text())

    def test_no_absolute_conda_shebangs(self):
        offenders = []
        for path in (ROOT / "env/bin").iterdir():
            if path.is_file():
                with path.open("rb") as handle:
                    first = handle.readline(200)
                if first.startswith(b"#!") and str(ROOT / "env").encode() in first:
                    offenders.append(path.name)
        self.assertEqual(offenders, [])

    def stage_verify_tree(self, root):
        names = set(cli.CODE_RESOURCES)
        for manifest in ("SHA256SUMS", "CODE_SHA256SUMS"):
            for line in (ROOT / "resources" / manifest).read_text().splitlines():
                if line.strip():
                    names.add(line.split(maxsplit=1)[1])
        for name in names:
            if name == "bin/deepogt":
                continue
            source = ROOT / name
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(source)
        (root / "install.sh").unlink()
        (root / "install.sh").write_bytes((ROOT / "install.sh").read_bytes())
        (root / "resources/SHA256SUMS").write_bytes((ROOT / "resources/SHA256SUMS").read_bytes())
        (root / "resources/CODE_SHA256SUMS").write_bytes((ROOT / "resources/CODE_SHA256SUMS").read_bytes())

    def test_verify_only_allows_missing_generated_launcher(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.stage_verify_tree(root)
            proc = subprocess.run(["bash", str(root / "install.sh"), "--verify-only"],
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_verify_only_rejects_corrupt_code(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.stage_verify_tree(root)
            (root / "deepogt/fasta.py").unlink()
            (root / "deepogt/fasta.py").write_text("corrupt\n")
            proc = subprocess.run(["bash", str(root / "install.sh"), "--verify-only"],
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 1, proc.stderr)
            self.assertIn("verification failed", proc.stderr)


if __name__ == "__main__":
    unittest.main()
