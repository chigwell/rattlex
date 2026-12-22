#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compile and run unproved repository fixtures with a native macOS Rattlex build."""

import argparse
import os
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory

from compile import LIBRARY, ROOT, build


def check_native(binary: Path) -> None:
    # Match a thin little-endian MH_MAGIC_64 header and CPU_TYPE_ARM64.
    with binary.open("rb") as stream:
        if stream.read(8) != struct.pack("<II", 0xFEEDFACF, 0x0100000C):
            raise SystemExit(f"{binary}: expected arm64 Mach-O")
    subprocess.run(["codesign", "--verify", binary], check=True, timeout=30)


def sample_program(compiler: Path, work: Path, sample: str, target: str) -> Path:
    source = ROOT / "tests/programs" / sample / "src/main.rt"
    return build(compiler, source, work / f"{sample}-{target}", name=sample,
                 core=sample == "operations", target=target, timeout=300)


def single_file(compiler: Path, work: Path) -> None:
    # Simulate an installed toolchain, including launch through a Homebrew-style
    # symlink from an unrelated directory. Keep cache writes out of the checkout.
    install = work / "tool chain"
    bin_dir = install / "build"
    bin_dir.mkdir(parents=True)
    for name in ("rattlex", "libantt_facade.dylib"):
        shutil.copy2(compiler.parent / name, bin_dir / name)
    library = install / "library"
    for name in LIBRARY:
        shutil.copytree(ROOT / "library" / name / "src", library / name / "src")
    exe = work / "rattlex"
    exe.symlink_to(bin_dir / "rattlex")
    env = os.environ.copy()
    env.pop("RATTLEX_LIBRARY", None)

    def invoke(*args, code=0):
        result = subprocess.run([exe, *args], cwd=work, env=env, capture_output=True, timeout=300)
        if result.returncode != code:
            raise SystemExit(f"{args}: expected exit {code}, got {result.returncode}: {result.stderr!r}")
        return result

    src = work / "hello world.rt"
    shutil.copy2(ROOT / "tests/programs/hello/src/main.rt", src)
    baseline = build(compiler, src, work / "uncached", timeout=300)
    result = invoke("build", src.name)
    output = src.with_suffix("")
    if b"no proof" not in result.stderr or output.read_bytes() != baseline.read_bytes():
        raise SystemExit("single-file build: missing proof warning or different executable")
    caches = list(bin_dir.glob("stdlib-*"))
    if len(caches) != 1:
        raise SystemExit("single-file build: expected one standard library cache")
    if b"refusing to replace" not in invoke("build", src.name, code=1).stderr:
        raise SystemExit("single-file build: expected existing file rejection")
    output.unlink()
    result = invoke("run", src.name)
    if result.stdout != b"hello\n" or output.exists() or b"Preparing" in result.stderr:
        raise SystemExit("single-file run: unexpected output or cache miss")
    src.write_text("fn main() -> u8 { 7 }\n")
    invoke("run", src.name, code=7)
    output.symlink_to("missing")
    invoke("build", src.name, code=1)
    if not output.is_symlink():
        raise SystemExit("single-file build replaced a dangling symlink")
    src.write_text("fn main(\n")
    invoke("run", src.name, code=1)
    with (library / "std/src/lib.rt").open("a") as f:
        f.write("\n// Exercise content-based cache invalidation.\n")
    invoke("prepare")
    if len(list(bin_dir.glob("stdlib-*"))) != 2:
        raise SystemExit("prepare reused the old standard library after a source edit")
    print("PASS single-file build, run and standard library cache", flush=True)


def test(compiler: Path, work: Path) -> None:
    check_native(compiler)
    check_native(compiler.with_name("libantt_facade.dylib"))
    single_file(compiler, work)
    # Cross the save program's 4096-byte buffer boundary and include NUL bytes.
    payload = bytes(range(256)) * 33
    for sample, status, stdout in [
        ("hello", 0, b"hello\n"),
        ("operations", 7, b""),
        ("counter", 200, b""),  # spawn, join, locks and atomic increments
        ("save", 0, b""),
    ]:
        program = sample_program(compiler, work, sample, "arm64-macos")
        check_native(program)
        result = subprocess.run(
            [program], cwd=work, input=payload if sample == "save" else b"",
            stdout=subprocess.PIPE, timeout=30,
        )
        if (result.returncode, result.stdout) != (status, stdout):
            raise SystemExit(f"{sample}: exit {result.returncode}, stdout {result.stdout!r}")
        if sample == "save" and (work / "out").read_bytes() != payload:
            raise SystemExit("save: file differs from stdin")
        print(f"PASS arm64-macos {sample}", flush=True)

    # Inspect the cross-target output here. Execute Linux tests on an x86-64 host.
    elf = sample_program(compiler, work, "operations", "x86_64-linux")
    with elf.open("rb") as stream:
        header = stream.read(64)
    if len(header) != 64 or not header.startswith(b"\x7fELF\x02\x01") or header[18:20] != b"\x3e\x00":
        raise SystemExit("operations: expected little-endian x86-64 ELF")
    print("PASS x86_64-linux ELF header", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="rattlex-test-") as directory:
        test(args.compiler.resolve(strict=True), Path(directory))
