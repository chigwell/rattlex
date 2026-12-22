"""Exercise the published Apple Silicon pair and its original build revision."""
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from macos import package
from macos import reuse


class MacReuseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.output = self.root / "bin"
        self.enterContext(patch.object(package, "ROOT", self.root))
        package.git("init", "-q")
        self.original = self.commit("macos/compiler.patch", "patch")
        self.released = self.commit("macos/README.md", "instructions")
        self.commit("rattlex/docs/GUIDE.md", "more docs")
        self.metadata = dict(author={"login": "github-actions[bot]"})
        self.enterContext(patch.object(reuse, "api", return_value={"tag_name": "v0.0.3"}))
        self.enterContext(patch.object(reuse, "resolve_release", return_value=(self.metadata, self.released)))
        self.download = self.enterContext(patch.object(reuse, "download"))
        self.archive()

    def commit(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        package.git("add", "--", name)
        package.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "fixture")
        return package.git("rev-parse", "HEAD").decode().strip()

    def archive(self, revision=None, extra=None):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            for name, data in [("REVISION", ((revision or self.original) + "\n").encode()),
                               ("rattlex", b"compiler"), ("libantt_facade.dylib", b"library"),
                               ("licenses/antt/LICENSE", b"license")]:
                item = tarfile.TarInfo(name)
                item.size = len(data)
                item.mode = 0o755 if name in package.BINARIES else 0o644
                archive.addfile(item, io.BytesIO(data))
            if extra:
                archive.addfile(tarfile.TarInfo(extra))
        data = buffer.getvalue()
        self.download.return_value = data
        digest = hashlib.sha256(data).hexdigest()
        checksum = hashlib.sha256(f"{digest}  {reuse.MAC_ARCHIVE}\n".encode()).hexdigest()
        self.metadata["assets"] = [
            dict(name=name, state="uploaded", digest="sha256:" + value)
            for name, value in [(reuse.MAC_ARCHIVE, digest), (reuse.MAC_CHECKSUM, checksum)]
        ]

    def test_restores_only_pair_and_original_revision(self):
        reuse.restore(self.output)
        self.assertEqual({p.name for p in self.output.iterdir()}, {*package.BINARIES, "REVISION"})
        self.assertEqual((self.output / "REVISION").read_text(), self.original + "\n")
        self.assertEqual((self.output / "libantt_facade.dylib").read_bytes(), b"library")
        self.assertTrue((self.output / "rattlex").stat().st_mode & 0o111)
        with self.assertRaises(SystemExit):
            package.read_pair(self.download.return_value)  # CI archives must omit release notices.

    def test_changed_inputs_skip_download(self):
        self.commit("antt/crates/src/input.md", "included")
        with self.assertRaisesRegex(SystemExit, "input.md changed"):
            reuse.restore(self.output)
        self.download.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_original_revision_must_precede_release(self):
        self.archive(revision=package.git("rev-parse", "HEAD").decode().strip())
        with self.assertRaises(subprocess.CalledProcessError):
            reuse.restore(self.output)
        self.assertFalse(self.output.exists())

    def test_asset_digests(self):
        self.download.return_value += b"tampered"
        with self.assertRaisesRegex(RuntimeError, "Unverified rattlex"):
            reuse.restore(self.output)
        self.archive()
        self.metadata["assets"][1]["digest"] = "wrong"
        with self.assertRaisesRegex(RuntimeError, "Unverified SHA256SUMS"):
            reuse.restore(self.output)
        self.assertFalse(self.output.exists())

    def test_reject_duplicate_and_unexpected_files(self):
        for name in ("REVISION", "licenses/../../outside", "other"):
            self.archive(extra=name)
            with self.assertRaises(SystemExit):
                reuse.restore(self.output)
            self.assertFalse(self.output.exists())
