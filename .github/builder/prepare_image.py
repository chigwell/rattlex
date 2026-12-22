"""Create an isolated Docker context from a published Linux compiler release."""
import os
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from release import ARCHIVE, CHECKSUM, REPO, VERSION, api, digest, require, verify_archive


def verify_checksums(archive, checksum, assets):
    uploaded = {a["name"]: a["digest"] for a in assets if a["state"] == "uploaded"}
    for path in (archive, checksum):
        require(uploaded.get(path.name) == "sha256:" + digest(path),
                f"GitHub digest mismatch for {path.name}.")
    require(checksum.read_bytes() == f"{digest(archive)}  {ARCHIVE}\n".encode(),
            "Unexpected SHA256SUMS.")


def unpack(directory, context, sha, assets):
    archive = directory / ARCHIVE
    checksum = directory / CHECKSUM
    verify_checksums(archive, checksum, assets)
    verify_archive(archive, sha)
    required = {"rattlex", "COMMIT", "LICENSE", "NOTICE"}
    seen = set()
    with tarfile.open(archive, "r:gz") as package:
        for item in package:
            path = PurePosixPath(item.name)
            require(item.name == str(path) and ".." not in path.parts and path not in seen
                    and ((item.name in required and item.isreg())
                         or (path.parts[:1] == ("licenses",) and (item.isreg() or item.isdir()))),
                    "Unexpected archive member.")
            seen.add(path)
        require(required.issubset(map(str, seen)) and package.getmember("licenses").isdir(),
                "Missing compiler files or license notices.")
        context.mkdir()
        package.extractall(context, filter="data")


def resolve_release(tag):
    require(VERSION.fullmatch(tag), "Expected a version tag such as v0.0.1.")
    release = api(f"releases/tags/{tag}")
    require(release["tag_name"] == tag and not release["draft"] and not release["prerelease"]
            and release["published_at"], "Expected a published stable release.")
    ref = api(f"git/ref/tags/{tag}")["object"]
    sha = ref["sha"]
    require(ref["type"] == "commit" and re.fullmatch("[0-9a-f]{40}", sha)
            and release["target_commitish"] == sha, "Release and tag commits differ.")
    return release, sha


def prepare(tag, context):
    release, sha = resolve_release(tag)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["gh", "release", "download", tag, "--repo", REPO, "--dir", tmp,
                        "--pattern", ARCHIVE, "--pattern", CHECKSUM], check=True)
        unpack(Path(tmp), context, sha, release["assets"])
    return sha


if __name__ == "__main__":
    revision = prepare(os.environ["TAG"], Path(os.environ["RUNNER_TEMP"]) / "compiler-image")
    with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
        print(f"revision={revision}", file=stream)
