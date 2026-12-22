"""Offline Linux release reuse checks against real Git and tar objects."""
from contextlib import chdir
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import reuse


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def commit(changes):
    for name, value in changes.items():
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
    git("add", "--", *changes)
    git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "fixture")
    return git("rev-parse", "HEAD")


class ReuseTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(root))
        git("init", "-q")
        self.sha = commit({"rattlex/bootstrap.sh": "build", "antt/Cargo.lock": "versions"})
        commit({"NOTICE": "updated", ".github/workflows/docker.yml": "docker",
                "rattlex/README.md": "docs", "macos/arm64/file": "arm"})
        self.output = root / "result"
        state = root / "state"
        self.enterContext(patch.object(reuse, "STATE", state))
        self.archive = state / self.sha / reuse.ARCHIVE
        self.archive.parent.mkdir(parents=True)
        self.release = dict(tag_name="v0.0.3", target_commitish=self.sha, published_at="today",
                            draft=False, prerelease=False, author={"login": "github-actions[bot]"})
        self.ref = dict(type="commit", sha=self.sha)
        endpoints = {"releases/latest": self.release, "git/ref/tags/v0.0.3": {"object": self.ref}}
        self.enterContext(patch.object(reuse, "api", side_effect=endpoints.__getitem__))
        self.package()

    def package(self, sha=None, extra=None):
        with tarfile.open(self.archive, "w:gz") as archive:
            for name, data in [("COMMIT", ((sha or self.sha) + "\n").encode()),
                               ("rattlex", b"compiler"), ("NOTICE", b"old")]:
                member = tarfile.TarInfo(name)
                member.size = len(data)
                member.mode = 0o755 if name == "rattlex" else 0o644
                archive.addfile(member, io.BytesIO(data))
            if extra:
                archive.addfile(tarfile.TarInfo(extra))
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        checksum = hashlib.sha256(f"{digest}  {reuse.ARCHIVE}\n".encode()).hexdigest()
        self.release["assets"] = [
            dict(name=name, state="uploaded", digest="sha256:" + value)
            for name, value in [(reuse.ARCHIVE, digest), ("SHA256SUMS", checksum)]
        ]

    def test_reuses_only_the_binary(self):
        reuse.reuse(self.output)
        self.assertEqual(self.output.read_bytes(), b"compiler")
        self.assertTrue(self.output.stat().st_mode & 0o111)
        self.assertEqual(Path("NOTICE").read_text(), "updated")

    def rejected(self, message):
        with self.assertRaisesRegex(ValueError, message):
            reuse.reuse(self.output)
        self.assertFalse(self.output.exists())

    def test_source_lock_and_recipe_changes_force_bootstrap(self):
        for path in ("rattlex/compiler/source", "antt/Cargo.lock", "antt/crates/src/input.md", "x86-model/model",
                     ".github/builder/rattle-build", "new-input"):
            with self.subTest(path=path):
                commit({path: "changed"})
                self.rejected("inputs changed")
                git("checkout", "-q", "--detach", "HEAD^")

    def test_release_and_tag_must_agree(self):
        self.release["draft"] = True
        self.rejected("stable workflow")
        self.release["draft"] = False
        self.ref["sha"] = "a" * 40
        self.rejected("tag disagree")

    def test_cache_and_checksums_must_match_published_digests(self):
        self.archive.write_bytes(b"tampered")
        self.rejected("Unverified rattlex")
        self.package()
        self.release["assets"][1]["digest"] = "wrong"
        self.rejected("Unverified SHA256SUMS")

    def test_invalid_archive(self):
        self.package(sha="b" * 40)
        self.rejected("Wrong cached commit")
        self.package(extra="rattlex")
        self.rejected("Unexpected package contents")
