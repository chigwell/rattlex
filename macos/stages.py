#!/usr/bin/env python3
# Copyright 2026 Anthropic PBC
# Modified for Rattlex from xymoxy/rattle (see NOTICE).
# SPDX-License-Identifier: Apache-2.0
"""Native Apple Silicon macOS multi-stage builder for Rattlex.

Orchestrates:
  - Fast parallel per-crate compilation (`interface`, `codegen-interface`, `mir`, `shims`)
  - Native `aarch64-apple-darwin` `libantt_facade.dylib` build with exported `rattle_shim_*`
  - Direct ARM64 Mach-O linking (`arm64-link`)
  - Compare the last two compilers and their generated Rust shims byte for byte
"""

import concurrent.futures
import hashlib
import os
import sys
import tomllib
import re
import shutil
import subprocess
import time
from pathlib import Path

import generate_sources as gs

RATTLE_DIR = gs.RATTLE_DIR
REPO_DIR = RATTLE_DIR.parent
LIBRARY_CRATES = "core,os,access,heap,global,alloc,std"


def crate_name(crate: str) -> str:
    return re.split(r"[/:]", crate)[-1]


def run_step(
    compiler: Path,
    out_dir: Path,
    crate: str,
    step: str,
    extra_args: list[str],
    deps: list[str] | None = None,
) -> Path:
    cname = crate_name(crate)
    out_file = out_dir / f"{cname}.{step}"
    cmd = [
        str(compiler),
        step,
        "--library-crates",
        LIBRARY_CRATES,
        "--crate-name",
        cname,
        "--output",
        str(out_file),
    ]
    if deps is not None:
        for d in deps:
            dn = crate_name(d)
            cmd += [
                "--interface",
                str(out_dir / f"{dn}.interface"),
                "--codegen-interface",
                str(out_dir / f"{dn}.rtc"),
            ]
    cmd += extra_args
    res = subprocess.run(cmd, cwd=RATTLE_DIR, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"{step} failed for {crate} (rc={res.returncode}):\n"
            f"CMD: {' '.join(cmd)}\n"
            f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return out_file


def compile_graph(
    compiler: Path,
    target_crate: str,
    out_dir: Path,
    jobs: int = 8,
) -> list[str]:
    """Compile interface, codegen-interface, and mir for `target_crate` and all its deps."""
    out_dir.mkdir(parents=True, exist_ok=True)
    crates = gs.all_crates(target_crate)
    dep_map = {c: gs.deps_of(c) for c in crates}
    root_map = {c: str(gs.crate_root(c)) for c in crates}

    # Build interfaces in topological waves (so every crate's deps finish before it starts)
    done_iface: set[str] = set()
    remaining = list(crates)
    t0 = time.monotonic()

    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
        mir_futures: dict[str, concurrent.futures.Future] = {}

        def do_iface(c: str) -> str:
            cname = crate_name(c)
            iface = out_dir / f"{cname}.interface"
            ciface = out_dir / f"{cname}.rtc"
            run_step(
                compiler,
                out_dir,
                c,
                "interface",
                ["--codegen-output", str(ciface), root_map[c]],
                dep_map[c],
            )
            return c

        def do_mir(c: str) -> str:
            cname = crate_name(c)
            run_step(compiler, out_dir, c, "mir", [root_map[c]], dep_map[c])
            return c

        wave = 0
        while remaining:
            ready = [c for c in remaining if all(d in done_iface for d in dep_map[c])]
            if not ready:
                raise RuntimeError(f"Dependency cycle in remaining crates: {remaining[:5]}")
            wave += 1
            print(
                f"[build] wave {wave}: {len(ready)} crate(s) ({', '.join(crate_name(c) for c in ready[:5])}{'...' if len(ready) > 5 else ''})",
                flush=True,
            )
            iface_futs = {ex.submit(do_iface, c): c for c in ready}
            for fut in concurrent.futures.as_completed(iface_futs):
                c = fut.result()
                done_iface.add(c)
                # As soon as interfaces are ready, kick off MIR generation in background!
                mir_futures[c] = ex.submit(do_mir, c)
            remaining = [c for c in remaining if c not in done_iface]

        # Wait for all MIR jobs
        mir_done = 0
        for fut in concurrent.futures.as_completed(mir_futures.values()):
            fut.result()
            mir_done += 1
            if mir_done % 25 == 0 or mir_done == len(crates):
                dt = time.monotonic() - t0
                print(f"[build] mir: {mir_done}/{len(crates)} ({dt:.1f}s)", flush=True)

    return crates


def build_facade_dylib(shims_file: Path, out_dylib: Path) -> None:
    """Build native Apple Silicon `libantt_facade.dylib` exporting all `rattle_shim_*` symbols."""
    ws = REPO_DIR / "build" / "macos-facade-dylib"
    facade_pkg = ws / "facade-pkg"
    ws.mkdir(parents=True, exist_ok=True)
    facade_pkg.mkdir(parents=True, exist_ok=True)

    # Symlink antt and compiler/antt-facade
    antt_link = ws / "antt"
    if antt_link.is_symlink() or antt_link.exists():
        antt_link.unlink()
    antt_link.symlink_to(REPO_DIR / "antt")

    facade_src_link = facade_pkg / "src"
    if facade_src_link.is_symlink() or facade_src_link.exists():
        facade_src_link.unlink()
    facade_src_link.symlink_to(RATTLE_DIR / "compiler" / "antt-facade" / "src")

    # antt's Cargo.lock pins the outside crates. Cargo adds these two packages to it, so not `--locked`.
    shutil.copy2(REPO_DIR / "antt" / "Cargo.lock", ws / "Cargo.lock")
    shutil.copy2(shims_file, ws / "antt.shims")

    # Inner rlib package: `antt-facade` (exposed as `::antt_facade::*` to `antt.shims`!)
    antt_crates = REPO_DIR / "antt" / "crates"
    (facade_pkg / "Cargo.toml").write_text(
        f"""[package]
name = "antt-facade"
version = "0.1.0"
edition = "2024"

[lib]
path = "src/lib.rs"

[dependencies]
antt-elab = {{ path = "{antt_crates}/antt-elab" }}
antt-meter = {{ path = "{antt_crates}/antt-meter" }}
antt-native = {{ path = "{antt_crates}/antt-native" }}
antt-process-sys = {{ path = "{antt_crates}/antt-process-sys" }}
antt-terms = {{ path = "{antt_crates}/antt-terms" }}
antt-text = {{ path = "{antt_crates}/antt-text" }}
""",
        encoding="utf-8",
    )

    # Outer cdylib package: `antt-facade-dylib` exporting `libantt_facade.dylib`
    (ws / "Cargo.toml").write_text(
        """[package]
name = "antt-facade-dylib"
version = "0.1.0"
edition = "2024"

[lib]
name = "antt_facade"
crate-type = ["cdylib"]
path = "lib.rs"

[dependencies]
antt-facade = { path = "facade-pkg" }

[workspace]
members = [".", "facade-pkg"]

[profile.release]
lto = "thin"
codegen-units = 4
overflow-checks = true
package.antt-appendvec.debug-assertions = true
""",
        encoding="utf-8",
    )

    (ws / "lib.rs").write_text(
        """//! Native macOS Apple Silicon dynamic library exporting `antt-facade` + `rattle_shim_*`.

pub extern crate antt_facade;

#[path = "antt.shims"]
pub mod shims;
""",
        encoding="utf-8",
    )

    target_dir = Path(os.environ.get("CARGO_TARGET_DIR", REPO_DIR / "antt/target"))
    print(f"[facade] building native Apple Silicon libantt_facade.dylib...", flush=True)
    cmd = [
        "cargo",
        "build",
        "--offline",
        "--release",
        "--manifest-path",
        str(ws / "Cargo.toml"),
        "--target-dir",
        str(target_dir),
    ]
    res = subprocess.run(cmd, cwd=REPO_DIR / "antt", capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"cargo build libantt_facade.dylib failed:\n{res.stdout}\n{res.stderr}")

    # Cargo adds the local adapter crates. Disallow any change to outside crates.
    def external(lock: Path):
        with lock.open("rb") as f:
            packages = tomllib.load(f)["package"]
        return {(p["name"], p["version"], p["source"], p.get("checksum"))
                for p in packages if "source" in p}

    if not external(ws / "Cargo.lock") <= external(REPO_DIR / "antt/Cargo.lock"):
        raise RuntimeError("Unexpected dependencies in the AnTT adapter")
    built = target_dir / "release" / "libantt_facade.dylib"
    out_dylib.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, out_dylib)

    # Set install name to @loader_path/libantt_facade.dylib and ad-hoc sign
    subprocess.run(
        ["install_name_tool", "-id", "@loader_path/libantt_facade.dylib", str(out_dylib)],
        check=True,
    )
    subprocess.run(["codesign", "-f", "-s", "-", str(out_dylib)], check=True, capture_output=True)

    # Stage 1 is linked by the legacy seed. Later stages use Rattlex symbols.
    nm = subprocess.run(["nm", "-gU", str(out_dylib)], capture_output=True, text=True, check=True)
    prefix = "_rattle_shim_" if out_dylib.parent.name == "stage1" else "_rattlex_shim_"
    shims = [line for line in nm.stdout.splitlines() if prefix in line]
    print(
        f"[facade] built {out_dylib} ({out_dylib.stat().st_size:,} bytes, {len(shims)} exported {prefix}* symbols)",
        flush=True,
    )
    if not shims:
        raise RuntimeError(f"No {prefix}* symbols exported from libantt_facade.dylib!")


def link_stage(
    compiler: Path,
    stage_dir: Path,
    crates: list[str],
    main_crate: str,
    out_bin: Path,
    foreign_dylib: str | None = None,
    target: str = "arm64-macos",
) -> Path:
    mir_files = [str(stage_dir / f"{crate_name(c)}.mir") for c in crates]
    cmd = [
        str(compiler),
        "arm64-link",
        "--unproved",
        "--target",
        target,
        "--library-crates",
        LIBRARY_CRATES,
        "--crate-name",
        main_crate,
        "--output",
        str(out_bin),
    ]
    if foreign_dylib is not None:
        cmd += ["--image", foreign_dylib]
    cmd += mir_files
    t0 = time.monotonic()
    res = subprocess.run(cmd, cwd=RATTLE_DIR, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(
            f"arm64-link failed for {main_crate} (rc={res.returncode}):\n"
            f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    dt = time.monotonic() - t0
    print(f"[link] built {out_bin} ({out_bin.stat().st_size:,} bytes in {dt:.2f}s)", flush=True)
    return out_bin


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def build_rattle_stage(
    compiler: Path,
    stage_dir: Path,
    jobs: int,
    dylib_source: Path | None = None,
) -> tuple[Path, Path]:
    crates = compile_graph(compiler, "compiler/cli/rattlex", stage_dir, jobs=jobs)

    # Generate antt.shims from compiler/antt
    antt_deps = gs.deps_of("compiler/antt")
    shims_file = run_step(
        compiler,
        stage_dir,
        "compiler/antt",
        "shims",
        [str(gs.crate_root("compiler/antt"))],
        antt_deps,
    )
    print(f"[shims] generated {shims_file} ({shims_file.stat().st_size:,} bytes)", flush=True)

    stage_dylib = stage_dir / "libantt_facade.dylib"
    if dylib_source is not None and (dylib_source.parent / "antt.shims").read_bytes() == shims_file.read_bytes():
        shutil.copy2(dylib_source, stage_dylib)
    else:
        build_facade_dylib(shims_file, stage_dylib)

    out_bin = stage_dir / "rattlex"
    link_stage(
        compiler,
        stage_dir,
        crates,
        "rattlex",
        out_bin,
        foreign_dylib="@loader_path/libantt_facade.dylib",
    )
    return out_bin, stage_dylib


def bootstrap(jobs: int) -> None:
    # Only the seed speaks the former ABI and dialect. Preserve identifiers,
    # proof namespaces, string literals and the compiler's own parser tables.
    compiler = REPO_DIR / "seed/rattle"
    originals = {}
    if not (RATTLE_DIR / "compiler/backend/arm64").is_dir():
        raise RuntimeError("Missing macOS overlay")
    library = RATTLE_DIR / "library"
    for path in [library / "global/src/lib.rt", *(library / "std/src/net").rglob("*.rt")]:
        path = path.resolve()
        if not path.is_relative_to(library):
            raise ValueError(f"Unexpected library symlink: {path}")
        source = path.read_bytes()
        legacy = source.replace(b'unsafe extern "Rattlex" {', b'unsafe extern "Rattle" {')
        legacy = legacy.replace(b"#![dialect(Rattlex)]", b"#![dialect(Rattle)]")
        if source != legacy:
            originals[path] = source
            path.write_bytes(legacy)
    try:
        compiler, dylib = build_rattle_stage(compiler, REPO_DIR / "stage1", jobs)
    finally:
        for path, source in originals.items():
            path.write_bytes(source)

    for stage in (2, 3):
        previous = compiler
        print(f"Building stage {stage} with {previous}", flush=True)
        compiler, dylib = build_rattle_stage(previous, REPO_DIR / f"stage{stage}", jobs, dylib)
        subprocess.run(["codesign", "--verify", compiler], check=True)
    for name in ("rattlex", "antt.shims"):
        digest = sha256_file(compiler.parent / name)
        if sha256_file(previous.parent / name) != digest:
            raise SystemExit(f"Stages 2 and 3 disagree on {name}")
        print(f"Stages 2 and 3 match: {digest}  {name}", flush=True)


if __name__ == "__main__":
    if not (REPO_DIR / "seed/rattle").is_file() or (REPO_DIR / ".git").exists():
        sys.exit("Use macos/build.py from the checkout.")
    bootstrap(int(sys.argv[1]))
