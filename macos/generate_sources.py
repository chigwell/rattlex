#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# Modified for Rattlex from xymoxy/rattle (see NOTICE).
# SPDX-License-Identifier: Apache-2.0
"""Native macOS pure-Python equivalent of `generate_sources` in bootstrap/steps.sh.

Generates the three computed Rattlex compiler crates without GNU coreutils or Bash 4+:
  1. build/compiler/backend/abi/tables/listings/src/lib.rt
  2. build/compiler/proving/logic-hashes/src/lib.rt
  3. build/compiler/cli/source-hash/src/lib.rt
"""

import hashlib
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

# Run generation and compilation from the disposable source tree.
RATTLE_DIR = Path.cwd() / "rattlex"
DEFAULT_ANTT = RATTLE_DIR.parent / "antt/target/release/antt"


def model_header_and_body(root: Path, rel_path: str) -> tuple[str, str]:
    src = root.parent / "x86-model" / rel_path
    lines = src.read_text(encoding="utf-8").splitlines(keepends=True)
    header_lines: list[str] = []
    for idx, line in enumerate(lines):
        if idx == 0 and not line.startswith("-- Copyright "):
            break
        if not re.match(r"^--( [^\r\n]*)?\r?\n?$", line):
            break
        header_lines.append(line)
        if re.match(r"^-- (SPDX-License-Identifier: |Modified by )", line):
            break
    else:
        header_lines = []
    header = "".join(header_lines)
    body = "".join(lines[len(header_lines):])
    return header, body


def write_call_table(dest_src: Path, root: Path = RATTLE_DIR) -> None:
    lock = root / "logic/linux/table/model.lock"
    headers_path = dest_src.parent / "HEADERS"
    dest_src.mkdir(parents=True, exist_ok=True)
    headers_out: list[str] = []
    modules: list[str] = []
    for line in lock.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected_sum, rel = line.split(None, 1)
        parts = rel.split("/")
        module = "/".join(parts[3:])
        modules.append(module)
        to = dest_src / module
        to.parent.mkdir(parents=True, exist_ok=True)
        header, body = model_header_and_body(root, rel)
        headers_out.append(f"{module}:\n{header}\n")
        actual = hashlib.sha256(body.encode("utf-8")).hexdigest()
        if actual != expected_sum:
            sys.exit(f"error: {rel} differs from logic/linux/table/model.lock")
        rewritten = re.sub(r"\bX86(User)?\.([A-Z])", r"RattlexCallTable.\2", body)
        to.write_text(rewritten, encoding="utf-8")
    headers_path.write_text("".join(headers_out), encoding="utf-8")

    for module in modules:
        parent = dest_src
        for part in module.removesuffix(".antt").split("/"):
            if not Path(str(parent) + ".antt").exists():
                lib = parent / "Lib.antt"
                entry = f"pub mod {part}"
                existing = lib.read_text(encoding="utf-8").splitlines() if lib.exists() else []
                if entry not in existing:
                    existing.append(entry)
                    lib.write_text("\n".join(existing) + "\n", encoding="utf-8")
            parent = parent / part


def deps_of(crate: str) -> list[str]:
    bazel = RATTLE_DIR / crate.split(":")[0] / "BUILD.bazel"
    out = []
    if crate != "library/core":
        out.append("library/core")
    for line in bazel.read_text(encoding="utf-8").splitlines():
        m = re.match(r'^ *(?:deps = \[)?"//([^"]*)', line)
        if m:
            out.append(m.group(1))
    return out


def all_crates(root: str) -> list[str]:
    seen: set[str] = set()
    order: list[str] = []

    def visit(c: str) -> None:
        seen.add(c)
        for d in deps_of(c):
            if d not in seen:
                visit(d)
        order.append(c)

    visit(root)
    return order


def crate_root(crate: str) -> Path:
    base = crate.split(":")[0]
    for cand in (
        RATTLE_DIR / base / "src" / "lib.rt",
        RATTLE_DIR / base / "src" / "main.rt",
        RATTLE_DIR / "build" / base / "src" / "lib.rt",
    ):
        if cand.exists():
            return cand
    raise FileNotFoundError(f"Cannot find root .rt for crate {crate}")


def generate_table_listings(antt_bin: Path) -> None:
    out_file = RATTLE_DIR / "build/compiler/backend/abi/tables/listings/src/lib.rt"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    header = (RATTLE_DIR / "compiler/backend/abi/tables/listings/line.rt").read_text(encoding="utf-8")
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    res = subprocess.run(
        [str(antt_bin), "nf", "--whole", "--no-cache", "compiler/backend/abi/tables/assembly/src/Print.antt", "text"],
        cwd=RATTLE_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    if res.returncode:
        sys.exit(res.stderr)
    body = res.stdout.replace('"', "")
    out_file.write_text(header + body, encoding="utf-8")
    print(f"[gen] wrote {out_file} ({out_file.stat().st_size} bytes)", file=sys.stderr)


def hash_library(library: str, src_dir: Path) -> str:
    rel_files: list[str] = []
    for dp, _, fns in os.walk(src_dir, followlinks=True):
        for fn in fns:
            if fn.endswith(".antt"):
                rel = os.path.relpath(os.path.join(dp, fn), src_dir)
                rel_files.append(rel.replace(os.sep, "/"))
    # LC_ALL=C sort (byte order)
    rel_files.sort(key=lambda s: s.encode("utf-8"))

    chunks: list[bytes] = []
    total = 0
    for rel in rel_files:
        data = (src_dir / rel).read_bytes()
        chunks.append(data)
        chunks.append(b"\0")
        total += len(data) + 1

    h = hashlib.sha256()
    h.update(struct.pack("<Q", total))
    for c in chunks:
        h.update(c)
    return f"{library} {h.hexdigest()} {' '.join(rel_files)}\n"


def logic_libraries(root: Path, *, full: bool, table: Path | None = None) -> list[tuple[str, Path]]:
    groups = {"compiler_logic", "stated_logic"}
    if full:
        groups.update(("logic", "linux_logic"))
    names = {f'name = "{name}",' for name in groups}
    bazel_text = (root / "bazel/BUILD.bazel").read_text(encoding="utf-8")
    in_block = False
    entries: list[tuple[str, str]] = []
    for line in bazel_text.splitlines():
        if line.strip() in names:
            in_block = True
            continue
        if in_block:
            if line.strip() == ")":
                in_block = False
                continue
            m = re.search(r'"//([^"]+)":\s*"([^"]+)"', line)
            if m:
                entries.append((m.group(1), m.group(2)))

    if not entries:
        raise RuntimeError("Found no libraries in compiler_logic / stated_logic")

    libraries = []
    for folder, library in entries:
        if folder == "antt:std":
            mapped = "antt/lib"
        elif folder == "antt:native":
            mapped = "antt/lib/native"
        elif folder == "antt:text":
            mapped = "antt/lib/native-text"
        elif folder == "antt:reals":
            mapped = "antt/lib/reals"
        elif folder.startswith("antt:"):
            mapped = "antt/port/" + folder[len("antt:") :]
        elif folder == "logic/linux/table":
            mapped = table if table is not None else "build/call-table"
        else:
            mapped = folder
        src = root / mapped / "src"
        if not (src / "Lib.antt").is_file():
            raise FileNotFoundError(src)
        libraries.append((library, src))
    return libraries


def generate_logic_hashes() -> None:
    lines = [hash_library(*pair) for pair in logic_libraries(RATTLE_DIR, full=False)]

    out_file = RATTLE_DIR / "build/compiler/proving/logic-hashes/src/lib.rt"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    content = '#![dialect(Rust)]\npub const HASHES: &str = "' + "".join(lines) + '";\n'
    out_file.write_text(content, encoding="utf-8")
    print(f"[gen] wrote {out_file} ({len(lines)} logic libraries)", file=sys.stderr)


def generate_source_hash() -> None:
    crates = [c for c in all_crates("compiler/cli/rattlex") if "cli/source-hash" not in c]
    rt_files: list[str] = []
    seen_dirs: set[Path] = set()
    for c in crates:
        d = crate_root(c).parent
        if d in seen_dirs:
            continue
        seen_dirs.add(d)
        for dp, _, fns in os.walk(d):
            for fn in fns:
                if fn.endswith(".rt"):
                    rel = os.path.relpath(os.path.join(dp, fn), RATTLE_DIR).replace(os.sep, "/")
                    rt_files.append(rel)

    sum_lines: list[str] = []
    for rel in rt_files:
        digest = hashlib.sha256((RATTLE_DIR / rel).read_bytes()).hexdigest()
        norm = re.sub(r"^(?:bazel-out/[^/]+/bin/|build/)?(?:external/[^/]+/)?", "", rel)
        sum_lines.append(f"{digest}  {norm}\n")
    sum_lines.sort(key=lambda s: s.encode("utf-8"))
    final_hash = hashlib.sha256("".join(sum_lines).encode("utf-8")).hexdigest()[:16]

    out_file = RATTLE_DIR / "build/compiler/cli/source-hash/src/lib.rt"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(f'#! [dialect(Rust)]\npub const HASH: &[u8] = b"{final_hash}";\n'.replace("#! [", "#!["), encoding="utf-8")
    print(f"[gen] wrote {out_file} (hash={final_hash}, {len(rt_files)} .rt files)", file=sys.stderr)


def main() -> None:
    antt_bin = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_ANTT
    write_call_table(RATTLE_DIR / "build/call-table/src")
    generate_table_listings(antt_bin)
    generate_logic_hashes()
    generate_source_hash()


if __name__ == "__main__":
    if not (RATTLE_DIR.parent / "seed/rattle").is_file() or (RATTLE_DIR.parent / ".git").exists():
        sys.exit("Use macos/build.py from the checkout.")
    main()
