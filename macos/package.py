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


def verify_inputs(revision, head):
    git("merge-base", "--is-ancestor", revision, head)
    changed = git("diff", "--name-only", "--no-renames", "-z", revision, head, "--",
                  ".gitattributes", *TREES)
    for name in changed.decode().split("\0")[:-1]:
        if name in ("macos/package.py", "macos/reuse.py", "macos/NOTICE",
                    "macos/README.md", "antt/README.md", "rattlex/README.md", "x86-model/README.md"):
            continue
        if name.startswith(("antt/docs/", "rattlex/docs/")) and name.endswith(".md"):
            continue
        raise SystemExit(f"Rebuild the Apple Silicon compiler. {name} changed since {revision}.")


def notices(revision):
    head = git("rev-parse", "HEAD").decode().strip()
    verify_inputs(revision, head)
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


def read_pair(data, *, published=False):
    required = {*BINARIES, "REVISION"}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as source:
        names = source.getnames()
        if len(set(names)) != len(names) or not required.issubset(names):
            raise SystemExit("Unexpected archive members.")
        for item in source:
            if item.name not in required:
                if not (published and item.isfile() and (item.name in ("LICENSE", "NOTICE")
                        or (item.name.startswith("licenses/") and ".." not in Path(item.name).parts))):
                    raise SystemExit(f"Unexpected archive member {item.name}.")
                continue
            if (not item.isfile() or not 0 < item.size <= 512 * 1024**2
                    or (item.name in BINARIES and not item.mode & 0o111)):
                raise SystemExit(f"Invalid archive member {item.name}.")
        revision = source.extractfile("REVISION").read()
        if not re.fullmatch(rb"[0-9a-f]{40}\n", revision):
            raise SystemExit("Invalid CI build revision.")
        files = {name: source.extractfile(name).read() for name in BINARIES}
    files["REVISION"] = revision
    return files


def package(archive, sha256, output):
    data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SystemExit("CI archive SHA-256 mismatch.")
    files = read_pair(data)
    files.update(notices(files["REVISION"].decode().strip()))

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
