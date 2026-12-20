"""Offline image handoff tests. Run with the library Python and Pillow."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "core/image/gen_image.py"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class ImageHandoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="lemo image ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "参考.png"
        self.source.write_bytes(PNG)
        self.target = self.root / "film" / "hero.png"

    def invoke(self, *args, code=0, data=b""):
        result = subprocess.run([sys.executable, SCRIPT, *args], input=data, capture_output=True,
                                env={**os.environ, "PATH": str(self.root)}, cwd=self.root, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr.decode("utf-8"))
        return result.stdout.decode("utf-8").strip()

    def test_prepare_without_cli(self):
        self.invoke("--check", code=4)
        args = ["换帽子", "--prepare", "--target", self.target, "--aspect", "3:2"]
        self.assertNotIn("referenced_image_paths", json.loads(self.invoke(*args))["request"])
        self.invoke(*args, "--edit", code=4)
        obj = json.loads(self.invoke(*args, "--edit", "--ref", self.source))
        self.assertEqual(obj["target"], str(self.target))
        self.assertEqual(obj["request"]["referenced_image_paths"], [str(self.source)])
        self.assertIn("3:2", obj["request"]["prompt"])
        self.assertIn("换帽子", obj["request"]["prompt"])
        self.assertFalse(self.target.exists())

    def test_accept_local_or_data_url(self):
        args = ["--target", self.target, "--aspect", "1:1"]
        self.invoke("--accept", self.source, *args)
        self.assertEqual(self.target.read_bytes(), PNG)
        self.invoke("--accept", self.target, *args)
        self.invoke("--accept", self.source, *args, code=4)
        self.target.unlink()
        self.invoke("--accept", "-", *args, data=b"data:image/png;base64," + base64.b64encode(PNG))
        self.assertEqual(self.target.read_bytes(), PNG)

    def test_invalid_result_is_never_published(self):
        args = ["--accept", "-", "--target", self.target]
        self.invoke(*args, data=b"invalid", code=2)
        self.invoke(*args, "--ref", self.source, data=PNG, code=2)
        self.invoke(*args, "--aspect", "16:9", data=PNG, code=3)
        self.invoke(*args, "--aspect", "-1:-1", data=PNG, code=4)
        self.assertFalse(self.target.exists())

    def test_cli_launcher_on_path(self):
        if os.name == "nt":
            (self.root / "codex.cmd").write_text("@echo codex-test\n@exit /b 0\n")
        else:
            launcher = self.root / "codex"
            launcher.write_text("#!/bin/sh\necho codex-test\n")
            launcher.chmod(0o755)
        self.assertIn("codex-test", self.invoke("--check"))


if __name__ == "__main__":
    unittest.main()
