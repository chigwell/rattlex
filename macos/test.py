#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compile and run unproved repository fixtures with a native macOS Rattlex build."""

import argparse
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from compile import ROOT, build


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


def test(compiler: Path, work: Path) -> None:
    check_native(compiler)
    check_native(compiler.with_name("libantt_facade.dylib"))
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
