#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Restore a checked Apple Silicon compiler when the build inputs match."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

if __package__:
    from .package import BINARIES, ROOT, read_pair, verify_inputs
else:
    from package import BINARIES, ROOT, read_pair, verify_inputs

sys.path.insert(0, str(ROOT / ".github/builder"))
from prepare_image import resolve_release
from release import MAC_ARCHIVE, MAC_CHECKSUM, REPO, api, require


def download(tag, directory):
    subprocess.run(["gh", "release", "download", tag, "--repo", REPO, "--dir", directory,
                    "--pattern", MAC_ARCHIVE], check=True, timeout=180)
    return (directory / MAC_ARCHIVE).read_bytes()


def restore(output):
    require(not output.exists() and not output.is_symlink(), "Select a new output directory.")
    tag = api("releases/latest")["tag_name"]
    release, sha = resolve_release(tag)
    require(release["author"]["login"] == "github-actions[bot]", "Expected a workflow release.")
    verify_inputs(sha, "HEAD")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        directory = Path(tmp)
        data = download(tag, directory)
        digest = hashlib.sha256(data).hexdigest()
        checksum = hashlib.sha256(f"{digest}  {MAC_ARCHIVE}\n".encode()).hexdigest()
        for name, expected in [(MAC_ARCHIVE, digest), (MAC_CHECKSUM, checksum)]:
            matches = [a for a in release["assets"] if a["name"] == name]
            require(len(matches) == 1 and matches[0]["state"] == "uploaded"
                    and matches[0]["digest"] == "sha256:" + expected, f"Unverified {name}.")

        files = read_pair(data, published=True)
        revision = files["REVISION"].decode().strip()
        verify_inputs(revision, sha)
        pair = directory / "pair"
        pair.mkdir()
        for name, content in files.items():
            path = pair / name
            path.write_bytes(content)
            path.chmod(0o755 if name in BINARIES else 0o644)
        pair.rename(output)
    print(f"Verified Apple Silicon compiler from {tag}, originally built at {revision}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        restore(args.output)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, tarfile.TarError,
            subprocess.SubprocessError, SystemExit) as error:
        sys.exit(f"No Apple Silicon compiler reuse: {error}")
