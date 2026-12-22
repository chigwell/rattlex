"""Reuse only the published Linux compiler for an unchanged bootstrap.

Installed alongside rattle-build. The working directory is a fresh checkout
of the requested commit. Any failure falls back to a full bootstrap.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tarfile
import urllib.request

ARCHIVE = "rattlex-linux-x86_64.tar.gz"
STATE = Path("/var/lib/rattle-build")
LIMIT = 512 * 1024**2


def api(path):
    url = f"https://api.github.com/repos/chigwell/rattlex/{path}"
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inputs(revision):
    # Hash paths, modes and Git object IDs, including symlinks and Cargo locks.
    # Include new top-level inputs by default. Only omit known non-build files.
    tree = subprocess.check_output(["git", "ls-tree", "-rz", "--full-tree", revision])
    digest = hashlib.sha256()
    for entry in tree.split(b"\0")[:-1]:
        path = entry.split(b"\t", 1)[1]
        if path.startswith((b"macos/", b"skills/")):
            continue
        if path.startswith(b".github/") and not path.startswith(b".github/builder/rattle-build"):
            continue
        # Keep arbitrary Markdown inside source trees (e.g. include_str!).
        if path.endswith(b".md") and (b"/" not in path or path.startswith((b"antt/docs/", b"rattlex/docs/"))
                                     or path in (b"antt/README.md", b"rattlex/README.md", b"x86-model/README.md")):
            continue
        if path in (b"LICENSE", b"NOTICE", b"install.sh", b"logo-transparent.png"):
            continue
        digest.update(entry + b"\0")
    return digest.hexdigest()


def compiler(archive, sha, assets):
    # Verify a single snapshot and read only the executable. Never unpack the
    # previous release's notices or commit into the new package.
    fd = os.open(archive, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= LIMIT, "Invalid cached archive")
        data = source.read(LIMIT + 1)
    digest = hashlib.sha256(data).hexdigest()
    sums = hashlib.sha256(f"{digest}  {ARCHIVE}\n".encode()).hexdigest()
    for name, expected in [(ARCHIVE, digest), ("SHA256SUMS", sums)]:
        matches = [asset for asset in assets if asset["name"] == name]
        require(len(matches) == 1 and matches[0]["state"] == "uploaded"
                and matches[0]["digest"] == "sha256:" + expected, f"Unverified {name}")

    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as package:
        names = package.getnames()
        require(names.count("COMMIT") == names.count("rattlex") == 1, "Unexpected package contents")
        commit = package.getmember("COMMIT")
        binary = package.getmember("rattlex")
        require(commit.isfile() and commit.size == 41 and
                package.extractfile(commit).read() == (sha + "\n").encode(), "Wrong cached commit")
        require(binary.isfile() and binary.mode & 0o111 and 0 < binary.size <= LIMIT, "Invalid compiler")
        return package.extractfile(binary).read()


def reuse(output):
    release = api("releases/latest")
    tag = release["tag_name"]
    sha = release["target_commitish"]
    require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag) and re.fullmatch("[0-9a-f]{40}", sha)
            and release["published_at"] and not release["draft"] and not release["prerelease"]
            and release["author"]["login"] == "github-actions[bot]", "Expected a stable workflow release")
    ref = api(f"git/ref/tags/{tag}")["object"]
    require(ref["type"] == "commit" and ref["sha"] == sha, "Release and tag disagree")
    subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], check=True)
    key = inputs("HEAD")
    print(f"Linux bootstrap inputs: {key}")
    require(inputs(sha) == key, f"Linux inputs changed since {tag}")
    data = compiler(STATE / sha / ARCHIVE, sha, release["assets"])
    with output.open("xb") as target:
        target.write(data)
    output.chmod(0o755)
    print(f"Verified Linux compiler from {tag} ({sha})")


if __name__ == "__main__":
    try:
        reuse(Path(sys.argv[1]))
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError, subprocess.CalledProcessError) as error:
        sys.exit(f"No compiler reuse: {error}")
