#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# SPDX-License-Identifier: Apache-2.0
# Adapted from xymoxy/rattle's prove_macos.py for Rattlex regression tests.
"""Check a MIR contract, run its ARM64 executable, and reject a false contract."""

import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from test import check_native
from generate_sources import hash_library, logic_libraries, write_call_table

FIXTURE = Path(__file__).resolve().parent / "proof"


def check(compiler: Path, root: Path, work: Path) -> None:
    # The staged Rattlex logic still describes the Linux model. A successful
    # verdict does not certify the ARM64 emitter or Darwin runtime.
    table = work / "call-table"
    write_call_table(table / "src", root)
    libraries = logic_libraries(root, full=True, table=table)
    hashes = work / "linux_logic.hashes"
    hashes.write_text("".join(hash_library(*lib) for lib in libraries), encoding="utf-8")
    checked = work / "checked_linux_logic"
    checked.mkdir()
    logic = ["--threads", "2", "--logic-hashes", hashes]
    for name, src in libraries:
        logic.extend(["--logic", f"{name}={src}"])
    print(f"Checking {len(libraries)} AnTT libraries", flush=True)
    subprocess.run(
        [compiler, "logic", "--crate-name", checked.name, "--output", checked, *logic],
        cwd=root, check=True, timeout=1200,
    )

    common = ["--crate-name", "proved_demo", "--checked-logic", checked, *logic]
    theorem = [compiler, "theorem", *common, "--antt", f"Lib.antt={FIXTURE / 'Lib.antt'}"]
    source = FIXTURE / "main.rt"
    proof = work / "valid.theorem"
    subprocess.run([*theorem, "--output", proof, source], cwd=root, check=True, timeout=180)
    binary = work / "proved_demo"
    subprocess.run(
        [compiler, "verdict", *common, "--target", "arm64-macos", "--output", binary, proof],
        cwd=root, check=True, timeout=180,
    )
    check_native(binary)
    status = subprocess.run([binary], cwd=work, timeout=10).returncode
    if status != 42:
        raise SystemExit(f"Expected exit status 42, got {status}")
    print("MIR contract accepted and native program returned 42", flush=True)

    # Change only the postcondition. Use a fresh output and require a proof
    # diagnostic, so a syntax error or crash cannot pass the negative test.
    invalid = work / "invalid.rt"
    text = source.read_text(encoding="utf-8")
    invalid.write_text(text.replace("result ≡ 42", "result ≡ 43"), encoding="utf-8")
    rejected = work / "invalid.theorem"
    result = subprocess.run(
        [*theorem, "--output", rejected, invalid], cwd=root, timeout=180,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if result.returncode != 1 or rejected.exists() or "the goal does not follow" not in result.stdout:
        raise SystemExit(f"Expected proof rejection, got status {result.returncode}\n{result.stdout}")
    print("False postcondition rejected", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("tree", type=Path, nargs="?", default=FIXTURE.parents[1])
    args = parser.parse_args()
    with TemporaryDirectory(prefix="rattlex-proof-") as tmp:
        check(args.compiler.resolve(), args.tree.resolve() / "rattlex", Path(tmp))
