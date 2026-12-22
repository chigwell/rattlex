"""Offline checks for release selection and the Docker build context."""
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import prepare_image as image


SHA = "a" * 40
TAG = "v0.0.1"


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.context = self.root / "context"

    def package(self, extra=None, commit=SHA, checksum=None):
        archive = self.root / image.ARCHIVE
        with tarfile.open(archive, "w:gz") as package:
            for name, data in [("rattlex", b"fixture"), ("COMMIT", (commit + "\n").encode()),
                               ("LICENSE", b"license"), ("NOTICE", b"notice"),
                               ("licenses/deps/NOTICE", b"dependency")]:
                member = tarfile.TarInfo(name)
                member.mode = 0o755 if name == "rattlex" else 0o644
                member.size = len(data)
                package.addfile(member, io.BytesIO(data))
            licenses = tarfile.TarInfo("licenses")
            licenses.type = tarfile.DIRTYPE
            package.addfile(licenses)
            if extra:
                package.addfile(extra)
        sums = self.root / image.CHECKSUM
        sums.write_text(checksum or f"{image.digest(archive)}  {image.ARCHIVE}\n")
        return [dict(name=p.name, state="uploaded", digest="sha256:" + image.digest(p))
                for p in (archive, sums)]

    def test_compiler_and_licenses_only(self):
        assets = self.package()
        assets.append(dict(name="rattlex-macos-arm64.tar.gz", state="uploaded", digest="sha256:unused"))
        image.unpack(self.root, self.context, SHA, assets)
        self.assertEqual({p.name for p in self.context.iterdir()},
                         {"rattlex", "COMMIT", "LICENSE", "NOTICE", "licenses"})
        self.assertEqual((self.context / "licenses/deps/NOTICE").read_bytes(), b"dependency")

    def test_template_and_unpublished_releases_are_rejected(self):
        with patch.object(image, "api") as api:
            for invalid in ["latest", "v0.0.1\n", "../main", "v0.0.1-rc1"]:
                with self.assertRaises(RuntimeError):
                    image.prepare(invalid, self.context)
            api.assert_not_called()
            for draft in [True, False]:
                api.return_value = dict(tag_name=TAG, draft=draft, prerelease=not draft)
                with self.assertRaisesRegex(RuntimeError, "published stable"):
                    image.prepare(TAG, self.context)

    @patch.object(image.subprocess, "run")
    def test_mismatched_release_ref(self, download):
        release = dict(tag_name=TAG, draft=False, prerelease=False, published_at="today",
                       target_commitish="b" * 40)
        with patch.object(image, "api", side_effect=[release, {"object": {"sha": SHA, "type": "commit"}}]):
            with self.assertRaisesRegex(RuntimeError, "commits differ"):
                image.prepare(TAG, self.context)
        download.assert_not_called()

    def assert_unpack_rejected(self, assets):
        with self.assertRaises(RuntimeError):
            image.unpack(self.root, self.context, SHA, assets)
        self.assertFalse(self.context.exists())

    def test_wrong_commit(self):
        self.assert_unpack_rejected(self.package(commit="c" * 40))

    def test_wrong_checksum(self):
        self.assert_unpack_rejected(self.package(checksum="bad"))

    def test_wrong_archive_digest(self):
        assets = self.package()
        assets[0]["digest"] = "wrong"
        self.assert_unpack_rejected(assets)

    def test_unsafe_or_duplicate_members_never_extracted(self):
        link = tarfile.TarInfo("licenses/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        for member in [link, tarfile.TarInfo("licenses/../../escape"),
                       tarfile.TarInfo("LICENSE"), tarfile.TarInfo("Dockerfile")]:
            self.assert_unpack_rejected(self.package(member))


if __name__ == "__main__":
    unittest.main()
