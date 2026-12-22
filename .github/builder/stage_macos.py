"""Bind a checked Mac archive to the requesting workflow's pending draft."""
import os
from pathlib import Path
import re

from release import MAC_ARCHIVE, REQUEST, VERSION, api, current_assets, digest, require, upload_missing_assets


def stage(draft_id, run, sha):
    require(re.fullmatch("[1-9][0-9]*", draft_id), "Invalid draft ID.")
    endpoint = f"releases/{draft_id}"
    release = api(endpoint)
    match = REQUEST.match(release["body"] or "")
    tag = release["tag_name"]
    require(match and match.group(1) == run and release["draft"] and not release["prerelease"]
            and release["author"]["login"] == "github-actions[bot]"
            and VERSION.fullmatch(tag) and release["target_commitish"] == sha,
            "Wrong draft, revision or workflow run.")
    checksum = digest(Path(MAC_ARCHIVE))
    require(match.group(2) in ("pending", checksum), "Unexpected Mac request.")
    expected = {MAC_ARCHIVE: "sha256:" + checksum}
    upload_missing_assets(int(draft_id), current_assets(endpoint, release), expected)
    asset = current_assets(endpoint, release)[MAC_ARCHIVE]
    require(asset["digest"] == expected[MAC_ARCHIVE] and asset["state"] == "uploaded",
            "Could not verify the uploaded macOS archive.")
    if match.group(2) == "pending":
        body = release["body"].replace("macos-arm64:pending", f"macos-arm64:{checksum}", 1)
        updated = api(endpoint, "PATCH", draft=True, tag_name=tag, target_commitish=sha, body=body)
        require(updated["draft"] and updated["tag_name"] == tag and updated["target_commitish"] == sha
                and REQUEST.match(updated["body"]).groups() == (run, checksum), "Draft update failed.")


if __name__ == "__main__":
    stage(os.environ["MAC_DRAFT"], os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_SHA"])
