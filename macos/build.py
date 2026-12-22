#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build and test Rattlex for Apple Silicon from a clean snapshot of HEAD."""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TAG = "v0.1.4-arm64-macos"
SEED = f"https://github.com/xymoxy/rattle/releases/download/{TAG}/rattle-{TAG}.tar.gz"
SHA256 = "9a5509aff0d32562e3c45ddf3293a9a030670eb198faaffacbdf5c41589b61a4"
INPUTS = [
    "antt", ":!antt/mathlib", "x86-model", "rattlex/antt", "rattlex/bazel",
    "rattlex/compiler", "rattlex/library", "rattlex/logic", "rattlex/third_party",
]


def run(*args, cwd):
    subprocess.run(args, check=True, cwd=cwd)


def prepare(tree: Path, seed: Path | None):
    snapshot = tree / "source.tar"
    run("git", "archive", "-o", snapshot, "HEAD", *INPUTS, cwd=ROOT)
    run("tar", "-xf", snapshot, cwd=tree)
    snapshot.unlink()
    for patch in ("antt.patch", "compiler.patch"):
        run("git", "apply", HERE / patch, cwd=tree)
    shutil.copytree(HERE / "arm64", tree / "rattlex/compiler/backend/arm64")

    if seed is None:
        seed = tree / "seed.tar.gz"
        run("curl", "--proto", "=https", "-fsSL", "--retry", "4", "-o", seed, SEED, cwd=tree)
    if hashlib.sha256(seed.read_bytes()).hexdigest() != SHA256:
        sys.exit("The bootstrap archive does not match the pinned SHA-256.")
    (tree / "seed").mkdir()
    run("tar", "-xzf", seed, "rattle", "libantt_facade.dylib", cwd=tree / "seed")
    for name in ("rattle", "libantt_facade.dylib"):
        run("codesign", "--verify", tree / "seed" / name, cwd=tree)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for the compiler and dynamic library")
    parser.add_argument("--seed", type=Path, help="local copy of the pinned bootstrap archive")
    parser.add_argument("-j", type=int, default=2, help="parallel compiler processes")
    args = parser.parse_args()
    if (platform.system(), platform.machine()) != ("Darwin", "arm64") or args.j < 1:
        parser.error("Use native arm64 macOS and a positive job count.")
    output = args.output.resolve()
    if output.exists():
        parser.error("Choose a new output directory.")
    # Keep Rust memory use bounded on standard macOS runners. Preserve overflow
    # checks and the project's package-specific debug assertions.
    os.environ.update(CARGO_BUILD_JOBS="1", CARGO_PROFILE_RELEASE_LTO="off",
                      CARGO_PROFILE_RELEASE_CODEGEN_UNITS="64", CARGO_PROFILE_RELEASE_OPT_LEVEL="1")
    with TemporaryDirectory(prefix="rattlex-") as tmp:
        tree = Path(tmp).resolve()
        if tree.is_relative_to(ROOT):
            sys.exit("Select a TMPDIR outside the checkout.")
        prepare(tree, args.seed.resolve() if args.seed else None)
        os.environ["CARGO_TARGET_DIR"] = str(tree / "antt/target")
        run("cargo", "build", "--release", "--locked", "--bin", "antt", cwd=tree / "antt")
        run(sys.executable, "-B", HERE / "generate_sources.py", cwd=tree)
        run(sys.executable, "-B", HERE / "stages.py", str(args.j), cwd=tree)
        compiler = tree / "stage3/rattlex"
        run(sys.executable, "-B", HERE / "test.py", compiler, cwd=tree)
        run(sys.executable, "-B", HERE / "prove.py", compiler, tree, cwd=tree)
        output.mkdir(parents=True)
        for name in ("rattlex", "libantt_facade.dylib"):
            shutil.copy2(compiler.parent / name, output / name)
        print(f"Tested compiler: {output}/rattlex")


if __name__ == "__main__":
    main()
