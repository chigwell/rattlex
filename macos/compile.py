#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compile a standalone Rattlex program against this checkout's standard library."""

import argparse
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "rattlex"
LIBRARY = {
    "core": "",
    "os": ",core",
    "global": ",core",
    "access": ",core,os",
    "alloc": ",core,global",
    "heap": ",core,os,access,alloc",
    "std": ",core,os,access,heap,global,alloc",
}


def build(compiler: Path, source: Path, output: Path, *, name="app", core=False,
          target="arm64-macos", timeout=None) -> Path:
    library = {"core": ""} if core else LIBRARY
    deps = "core" if core else "core,os,std"
    subprocess.run(
        [
            compiler, "build", "--unproved", "--target", target,
            "--threads", "3", "--crate-name", name, "--output", output,
            "--library-crates", ",".join(library),
            *(f"{crate}={ROOT}/library/{crate}/src/lib.rt{uses}" for crate, uses in library.items()),
            f"{name}={source},{deps}",
        ],
        check=True, timeout=timeout,
    )
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unproved", required=True, action="store_true", help="skip proof checking")
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--compiler", type=Path, default=HERE / "bin/rattlex")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new output file.")
    build(args.compiler.resolve(strict=True), args.source.resolve(strict=True), args.output.resolve())
