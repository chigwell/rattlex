#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Add release notices from HEAD to the checked Apple Silicon CI archive."""

import argparse
import gzip
import hashlib
import io
from pathlib import Path
import re
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parent.parent
TREES = ("antt", "rattlex", "x86-model", "macos")
BINARIES = ("rattlex", "libantt_facade.dylib")
# Exclude similarly named source files such as Copying.antt and notices.rt.
NOTICE = re.compile(r"(licen[cs]e|notices?|copyright|copying)([-_][\w-]+(\.\d+[\w-]*)*)?(\.(md|txt|v8))?", re.I)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def notices(revision):
    head = git("rev-parse", "HEAD").decode().strip()
    git("merge-base", "--is-ancestor", revision, head)
    changed = git("diff", "--name-only", "--no-renames", "-z", revision, head, "--", *TREES)
    for name in changed.decode().split("\0")[:-1]:
        if name == "macos/package.py" or name.endswith(".md") or NOTICE.fullmatch(Path(name).name):
            continue
        raise SystemExit(f"Rebuild the Apple Silicon compiler. {name} changed since {revision}.")

    paths = git("ls-tree", "-r", "-z", head, "--", *TREES)
    names = ["LICENSE", "NOTICE"]
    for entry in paths.decode().split("\0")[:-1]:
        attributes, name = entry.split("\t", 1)
        if attributes.startswith("100") and NOTICE.fullmatch(Path(name).name):
            names.append(name)
    if "macos/NOTICE" not in names:
        raise SystemExit("Missing macos/NOTICE.")
    # Read Git objects directly so this also works in a sparse checkout.
    data = git("--literal-pathspecs", "archive", head, "--", *names)
    with tarfile.open(fileobj=io.BytesIO(data)) as source:
        for name in names:
            if not source.getmember(name).isfile():
                raise SystemExit(f"Expected a regular file at {name}.")
            yield (f"licenses/{name}" if "/" in name else name), source.extractfile(name).read()


def package(archive, sha256, output):
    data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SystemExit("CI archive SHA-256 mismatch.")
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as source:
        if sorted(source.getnames()) != sorted((*BINARIES, "REVISION")):
            raise SystemExit("Unexpected CI archive members.")
        for item in source:
            if not item.isfile() or not item.size or (item.name in BINARIES and not item.mode & 0o111):
                raise SystemExit(f"Invalid CI archive member {item.name}.")
        revision = source.extractfile("REVISION").read()
        if not re.fullmatch(rb"[0-9a-f]{40}\n", revision):
            raise SystemExit("Invalid CI build revision.")
        files = {name: source.extractfile(name).read() for name in BINARIES}
    files["REVISION"] = revision
    files.update(notices(revision.decode().strip()))

    with (
        output.open("xb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as stream,
        tarfile.open(mode="w", fileobj=stream) as result,
    ):
        for name, content in files.items():
            item = tarfile.TarInfo(name)
            item.mode = 0o755 if name in BINARIES else 0o644
            item.size = len(content)
            result.addfile(item, io.BytesIO(content))
    with output.open("rb") as stream:
        print(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {output.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="rattlex-macos-arm64.tar.gz from CI")
    parser.add_argument("sha256", help="expected SHA-256 from the Check Apple Silicon job log")
    parser.add_argument("output", type=Path, help="new release archive path")
    args = parser.parse_args()
    package(args.archive, args.sha256, args.output)
