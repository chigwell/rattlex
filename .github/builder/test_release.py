"""Offline tests for manual release selection, retries and publication order."""
import contextlib
import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release as r
import stage_macos

SHA = "a" * 40
DRAFT = dict(id=1, tag_name="v0.0.1", target_commitish=SHA, draft=True, prerelease=False,
             author={"login": "github-actions[bot]"}, body="<!-- rattlex-build:42 -->\n\nNotes")


def tag(name):
    return {"name": name, "commit": {"sha": "b" * 40}}


class Selection(unittest.TestCase):
    @patch.dict(os.environ, GITHUB_REPOSITORY=r.REPO, GITHUB_REPOSITORY_ID="1503341447",
                GITHUB_REF="refs/heads/main", GITHUB_EVENT_NAME="workflow_dispatch")
    def test_only_release_can_request_a_build(self):
        os.environ["GITHUB_WORKFLOW_REF"] = f"{r.REPO}/.github/workflows/release.yml@refs/heads/main"
        self.assertTrue(r.is_release_request())
        os.environ["GITHUB_WORKFLOW_REF"] = f"{r.REPO}/.github/workflows/compiler.yml@refs/heads/main"
        self.assertFalse(r.is_release_request())
        os.environ["GITHUB_EVENT_NAME"] = "schedule"
        self.assertFalse(r.is_release_request())
        os.environ["GITHUB_REPOSITORY_ID"] = "1"
        with self.assertRaises(RuntimeError):
            r.is_release_request()

    def test_versions(self):
        for tags, expected in [
            ([], "v0.0.0"), (["v0.0.0"], "v0.0.1"), (["v0.0.98"], "v0.0.99"),
            (["v0.0.99"], "v0.1.0"), (["v0.10.3", "v0.9.99", "v1.0.0-rc"], "v0.10.4")
        ]:
            self.assertEqual(r.next_tag(list(map(tag, tags)), SHA), expected)
        self.assertIsNone(r.next_tag([tag("v0.0.0")], "b" * 40))

    def test_schedule_never_allocates(self):
        self.assertIsNone(r.select_request([], False))
        self.assertIsNone(r.select_request([dict(DRAFT, body="Other draft")], False))
        self.assertIsNone(r.select_request([dict(DRAFT, tag_name="v0.0.0", draft=False)], False))

    def test_duplicate_dispatch_keeps_original_commit(self):
        with patch.dict(os.environ, GITHUB_SHA="c" * 40):
            self.assertEqual(r.select_request([DRAFT], True), DRAFT)
        with self.assertRaises(RuntimeError):
            r.select_request([DRAFT, DRAFT], True)

    @contextlib.contextmanager
    def draft_dispatch(self):
        with patch.dict(os.environ, GITHUB_SHA=SHA, GITHUB_RUN_ID="42"), \
                patch.object(r, "listing", return_value=[tag("v0.0.0")]), \
                patch.object(r, "api", side_effect=[{"body": "Notes"}, DRAFT]) as api:
            yield api

    def test_only_manual_dispatch_reuses_paused_empty_draft(self):
        paused = dict(DRAFT, body="<!-- rattlex-paused:17 -->\n", assets=[], target_commitish="b" * 40)
        with self.draft_dispatch() as api:
            self.assertIsNone(r.select_request([paused], False))
            api.assert_not_called()
            for unsafe in (dict(paused, assets=[{}]), dict(paused, author={"login": "owner"}),
                           dict(paused, draft=False), dict(paused, prerelease=True),
                           dict(paused, body="Unrelated draft")):
                with self.assertRaises(RuntimeError):
                    r.select_request([unsafe], True)
            with self.assertRaisesRegex(RuntimeError, "already reserved"):
                r.select_request([paused, dict(paused, id=2)], True)
            api.assert_not_called()
            self.assertEqual(r.select_request([paused], True), DRAFT)
            api.assert_called_with("releases/1", "PATCH", draft=True, name="v0.0.1",
                                   target_commitish=SHA, tag_name="v0.0.1", body=DRAFT["body"])

    def test_dispatch_prepares_a_draft(self):
        with self.draft_dispatch() as api:
            self.assertEqual(r.select_request([], True), DRAFT)
            api.assert_called_with("releases", "POST", draft=True, name="v0.0.1",
                                   target_commitish=SHA, tag_name="v0.0.1", body=DRAFT["body"])

    def test_automatic_build_marks_draft_pending(self):
        with self.draft_dispatch() as api, patch.dict(os.environ, BUILD_MACOS="true", MACOS_SHA256=""):
            r.select_request([], True)
            self.assertEqual(r.REQUEST.match(api.call_args.kwargs["body"]).groups(), ("42", "pending"))
            os.environ["MACOS_SHA256"] = "a" * 64
            with self.assertRaisesRegex(RuntimeError, "either"):
                r.select_request([], True)

    def test_mac_request_pins_digest_before_starting(self):
        with self.draft_dispatch() as api, patch.dict(os.environ, MACOS_SHA256="bad"):
            with self.assertRaisesRegex(RuntimeError, "Invalid macOS"):
                r.select_request([], True)
            api.assert_not_called()
            os.environ["MACOS_SHA256"] = "c" * 64
            r.select_request([], True)
            body = api.call_args.kwargs["body"]
            self.assertEqual(r.REQUEST.match(body).groups(), ("42", "c" * 64))
            self.assertIn("macOS ARM64", body)


class Publication(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(contextlib.chdir(directory))
        self.outputs = Path("outputs")
        self.enterContext(patch.dict(os.environ, GITHUB_OUTPUT=str(self.outputs)))
        self.enterContext(patch.object(r, "listing", return_value=[tag("v0.0.0")]))
        self.enterContext(patch.object(r, "report"))
        self.enterContext(patch.object(r, "api", side_effect=self.github))
        self.enterContext(patch.object(r, "upload", side_effect=self.upload))
        self.ssh = self.enterContext(patch.object(r, "builder", side_effect=self.host))
        self.assets = {}
        self.published = False
        self.commit = SHA
        self.draft = DRAFT
        self.expected_assets = {r.ARCHIVE, r.CHECKSUM}

    def github(self, path, method="GET", **fields):
        if path.startswith("compare/"):
            return {"status": "ahead"}
        if path.startswith("git/ref/"):
            return {"object": {"sha": SHA}}
        self.assertEqual(path, "releases/1")
        if method == "PATCH":
            self.assertFalse(fields["draft"])
            self.assertEqual(fields["tag_name"], DRAFT["tag_name"])
            self.assertEqual(fields["target_commitish"], SHA)
            self.assertEqual(fields["body"], "Notes")
            self.assertEqual(set(self.assets), self.expected_assets)
            self.published = True
        return dict(self.draft, assets=list(self.assets.values()), draft=not self.published,
                    published_at="2026-12-01T12:00:00Z" if self.published else None)

    def upload(self, release_id, path):
        self.assertEqual(release_id, DRAFT["id"])
        self.assertNotIn(path.name, self.assets)
        self.assets[path.name] = dict(name=path.name, state="uploaded",
                                      digest="sha256:" + r.digest(path))

    def host(self, command, output=None):
        if output is None:
            return "ready"
        with tarfile.open(mode="w:gz", fileobj=output) as package:
            for name, content in [("rattlex", b"fixture"), ("COMMIT", (self.commit + "\n").encode())]:
                member = tarfile.TarInfo(name)
                member.mode = 0o755
                member.size = len(content)
                package.addfile(member, io.BytesIO(content))

    def assert_publication_blocked(self, message):
        with self.assertRaisesRegex(RuntimeError, message):
            r.collect(self.draft, False)
        self.assertFalse(self.published)

    def test_schedule_publishes_only_after_verification(self):
        r.collect(DRAFT, False)
        self.assertEqual(self.ssh.call_args_list[0].args, (f"status v0.0.1 {SHA}",))
        self.assertTrue(self.published)
        self.assertEqual(self.outputs.read_text(), "published=v0.0.1\n")
        self.assertIn(r.digest(Path(r.ARCHIVE)), Path(r.CHECKSUM).read_text())

    def test_launch_does_not_publish(self):
        self.ssh.side_effect = None
        self.ssh.return_value = "building"
        r.collect(DRAFT, True)
        self.ssh.assert_called_once_with(f"start v0.0.1 {SHA} 42")
        self.assertFalse(self.assets or self.published)
        self.assertEqual(self.outputs.read_text(), "building=v0.0.1\n")

    def test_wait_for_automatic_mac_when_linux_is_ready(self):
        draft = dict(DRAFT, body="<!-- rattlex-build:42 macos-arm64:pending -->\n\nNotes")
        with patch.dict(os.environ, GITHUB_RUN_ID="42"):
            r.collect(draft, True)
        self.assertEqual(self.outputs.read_text(), "macos_draft=1\nbuilding=v0.0.1\n")
        self.outputs.unlink()
        r.collect(draft, False)
        self.assertEqual(self.outputs.read_text(), "building=v0.0.1\n")
        self.assertFalse(self.published or self.assets)

    def test_automatic_mac_upload(self):
        self.draft = dict(DRAFT, body="<!-- rattlex-build:42 macos-arm64:pending -->\n\nNotes")
        archive = Path(r.MAC_ARCHIVE)
        archive.write_bytes(b"checked")
        digest = r.digest(archive)
        updated = dict(self.draft, body=self.draft["body"].replace("pending", digest))
        with patch.object(stage_macos, "api", side_effect=[self.draft, updated]) as api:
            stage_macos.stage("1", "42", SHA)
            self.assertEqual(api.call_args.kwargs["body"], self.draft["body"].replace("pending", digest))
            self.assertEqual(self.assets[r.MAC_ARCHIVE]["digest"], "sha256:" + digest)
        with patch.object(stage_macos, "api", return_value=self.draft):
            for run, sha in [("41", SHA), ("42", "c" * 40)]:
                with self.assertRaisesRegex(RuntimeError, "Wrong draft"):
                    stage_macos.stage("1", run, sha)
            archive.write_bytes(b"changed")
            with self.assertRaisesRegex(RuntimeError, "Conflicting asset"):
                stage_macos.stage("1", "42", SHA)

    def test_dual_release_requires_checked_mac_archive(self):
        mac = "c" * 64
        self.draft = dict(DRAFT, body=f"<!-- rattlex-build:42 macos-arm64:{mac} -->\r\n\r\nNotes")
        self.expected_assets.update((r.MAC_ARCHIVE, r.MAC_CHECKSUM))
        self.assert_publication_blocked("Attach")
        self.assets[r.MAC_ARCHIVE] = dict(name=r.MAC_ARCHIVE, state="uploaded", digest="wrong")
        self.assert_publication_blocked("Conflicting asset")
        self.assertEqual(set(self.assets), {r.MAC_ARCHIVE})
        self.assets[r.MAC_ARCHIVE]["digest"] = "sha256:" + mac
        r.collect(self.draft, False)
        self.assertTrue(self.published)
        self.assertEqual(Path(r.MAC_CHECKSUM).read_text(), f"{mac}  {r.MAC_ARCHIVE}\n")
        self.assertEqual(Path(r.CHECKSUM).read_text(), f"{r.digest(Path(r.ARCHIVE))}  {r.ARCHIVE}\n")

    def test_unrequested_mac_asset_blocks_publication(self):
        self.assets[r.MAC_ARCHIVE] = dict(name=r.MAC_ARCHIVE, state="uploaded", digest="wrong")
        self.assert_publication_blocked("Unexpected macOS")

    def test_draft_changed_before_upload(self):
        self.draft = dict(DRAFT, body="Edited notes")
        with self.assertRaisesRegex(RuntimeError, "Release changed during upload"):
            r.collect(DRAFT, False)
        self.assertFalse(self.assets or self.published)

    def test_draft_changed_during_upload(self):
        def edit_after_upload(release_id, path):
            self.upload(release_id, path)
            self.draft = dict(DRAFT, body="Edited notes")

        with patch.object(r, "upload", side_effect=edit_after_upload):
            self.assert_publication_blocked("Release changed during upload")
        self.assertEqual(set(self.assets), self.expected_assets)

    def test_wrong_tag_commit_does_not_trigger_docker(self):
        def moved_tag(path, *args, **kwargs):
            if path.startswith("git/ref/"):
                return {"object": {"sha": "b" * 40}}
            return self.github(path, *args, **kwargs)

        with patch.object(r, "api", side_effect=moved_tag), self.assertRaisesRegex(
                RuntimeError, "Unexpected tag commit"):
            r.collect(DRAFT, False)
        self.assertFalse(self.outputs.exists())

    def test_ignore_published_releases(self):
        with self.assertRaisesRegex(RuntimeError, "Expected a release workflow draft"):
            r.collect(dict(DRAFT, draft=False, tag_name="v0.0.0"), False)
        self.ssh.assert_not_called()

    def test_wrong_commit(self):
        self.commit = "d" * 40
        with self.assertRaisesRegex(RuntimeError, "Wrong build commit"):
            r.collect(DRAFT, False)
        self.assertFalse(self.assets or self.published)

    def test_refuse_overwrite(self):
        self.assets[r.ARCHIVE] = dict(name=r.ARCHIVE, digest="wrong")
        self.assert_publication_blocked("Conflicting asset")


if __name__ == "__main__":
    unittest.main()
