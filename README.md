# rattlex

[chigwell/rattlex](https://github.com/chigwell/rattlex) is an independently maintained fork of Anthropic's original Rattle research preview. **PRs are welcome!** Please select `chigwell/rattlex` as the base repository and `main` as the base branch.

[Website](http://rattle.beer/) · [Contributing guide](CONTRIBUTING.md) · [Report an issue](https://github.com/chigwell/rattlex/issues/new) · [Open a pull request](https://github.com/chigwell/rattlex/compare)

> [!WARNING]
> Rattlex is a research preview and is not production-ready. It has not been security audited, so it should not be used for deployment or verification of untrusted or malicious code.

Rattlex is a Rust-like, dependently-typed language with the following goals:

- **Correctness**: Rattlex enables end-to-end verification of general-purpose programs, all the way down to their executable's bytes running on the target processor. It includes memory safety by default but scales up to functional correctness proofs of large systems, and it clearly states its assumptions on its environment.
- **Fast compilation**: Rattlex aims for 10x faster debug builds than Rust and fast incremental builds, with less than 100ms from an edit to a binary in incremental mode.
- **Fast binaries**: Rattlex is as expressive as Rust and is suitable for low-level systems programming, from OS kernels and drivers to language runtimes to distributed systems. It has a fully verified, self-hosted O3 backend that is competitive with LLVM O3.

We built Rattlex to enable the development of high-performance, general-purpose programs with strong correctness guarantees and a relatively small trusted codebase. Our design of Rattlex is intended to scale to large codebases and with increasing model intelligence, where smarter models can assist with mechanizing the proofs for increasingly complex implementations. We believe formal verification of programs is a critical technology for enabling the correct and secure development of software when LLMs write most code.

This repository contains several major artifacts:

| Folder | Contents |
|---|---|
| [`rattlex/`](rattlex/README.md) | The Rattlex language: its compiler, program logic, standard library and examples |
| [`antt/`](antt/README.md) | AnTT, the dependent type theory and proof assistant in which contracts and proofs are written |
| [`x86-model/`](x86-model/README.md) | A formal model of x86 processors and Linux processes, in both Lean and AnTT |

## Overview

Rattlex functions are annotated with `requires` and `ensures` contracts, which are expressed in AnTT. For example, this accessor of [a `Vec`](rattlex/tests/programs/vec/vec/src/lib.rt) has no bounds check, since each caller proves that the index is in bounds.

```rattlex
#[total]
pub fn at(&self, index: usize) -> &T
    requires { index < length self.now }
    ensures { specs.IsAt self.now index result.now }
{
    unsafe { &*self.buffer.as_ptr().add(index) }
}
```

Rattlex has fully defined formal semantics on its MIR, the compiler's intermediate representation, and a function's contracts are lifted into proof obligations over its MIR. The compiler then lowers MIR into an x86 Linux executable via its verified backends, and each backend has to prove that it preserves the original program's semantics. Because the surface language does not currently have defined semantics, the frontend's compilation of Rattlex source to MIR is trusted.

The compiler itself is [bootstrapped directly from AnTT](rattlex/README.md#bootstrapping). See [the threat model](rattlex/docs/THREAT_MODEL.md) for more details.

## Demos

### Rattlex

- [A verified compiler](rattlex/examples/exprc/README.md) from a small expression language to x86 executables. Its specification is just an interpreter, and its theorem is one line: when Linux loads and runs the bytes it emits, they print what the interpreter returns.
- [A verified zlib](rattlex/examples/zlib/README.md) that decompresses whole files about 1.5x as fast as libdeflate, the fastest unverified library in our preliminary benchmark. Three implementations meet the same 500-line specification, and even the inline AVX-512 assembly is proved.
- [A verified ray tracer](rattlex/examples/ray_tracer/README.md), proved from the physics over real numbers down to floating point, SIMD and threads. Its specification is proven to converge to the rendering equation, and the implementation is competitive with industry ray tracers on millions of shapes (preliminary).

### AnTT

- [Nearly all of Lean's Mathlib](antt/mathlib/README.md), as an AnTT library: over 230,000 theorems, translated and checked.
- [An existing Lean proof of the Generalized Riemann Hypothesis](antt/mathlib/README.md), based on Levent Alpöge's proof with Claude, and translated into 1.4 GB of AnTT proof terms and checked. The same checker that verifies your Rattlex programs scales to research mathematics. Note that this proof has not been peer-reviewed yet.

### The formal x86 processor model

- [Linux boots on the model](x86-model/x86-examples/README.md), from reset to a shell on four processors. It can also boot a second Linux inside a virtual machine. The model is executable (in Lean) and complete enough to run a real kernel.
- [Full user-space applications](x86-model/x86-examples/README.md), such as GCC, Python, Java with its JIT, nginx and Doom run. Even Lean runs on the model, where it checks a proof about the model while running on the model.
- [A verified compiler for a small expression language in Lean](x86-model/x86-demo/README.md), the counterpart of the Rattlex one, shows how to prove programs against the model.

## Getting Started

### Install a release

Choose a [release](https://github.com/chigwell/rattlex/releases/latest) that includes `rattlex-linux-x86_64.tar.gz` and `SHA256SUMS`. The [installer](install.sh) resolves `latest` to a single published tag, downloads its sources, agent skills and Linux compiler, and checks the archive against the checksum. No Git clone or Bazel registry entry is required.

The source-only release `v0.0.0` predates the rename. If it is still the latest release, [build the renamed toolchain from main](#work-on-the-fork).

Use x86-64 Linux with AVX2, Bash, curl, tar and GNU coreutils. See the [requirements for building programs](rattlex/README.md#getting-started). Run these commands in a directory without an existing `rattlex/`.

```bash
curl -fsSL https://raw.githubusercontent.com/chigwell/rattlex/main/install.sh -o install-rattlex.sh &&
  bash install-rattlex.sh latest &&
  ./rattlex/rattlex/build/rattlex --help
```

The compiler is `rattlex/rattlex/build/rattlex`. Run Bazel from `rattlex/rattlex/` or [connect a separate project](rattlex/README.md#using-this-fork-from-another-project). Keep the full tree together, including `antt/` and `x86-model/`.

- To pin a version, replace `latest` with a tag from [Releases](https://github.com/chigwell/rattlex/releases). Pass a new directory as the last argument to keep multiple versions side by side.
- For sources and skills alone, run `bash install-rattlex.sh --source-only latest`.
- To [build from source](rattlex/README.md#building-from-source), run `bash install-rattlex.sh --build latest`. Allow four to six hours on 12 cores with 32 GiB of RAM.

### Run the compiler in Docker

For releases with a Linux compiler, look for the matching **`vX.Y.Z`** tag on [Docker Hub](https://hub.docker.com/r/rattlex/rattlex/tags). Run the compiler on an x86-64 Linux host with AVX2.

```sh
docker run --rm --pull=always rattlex/rattlex:latest --help
```

Replace `latest` with the full GitHub release tag to pin a version. The image contains the compiler and license notices. For Bazel, the standard library, examples and skills, [install the release](#install-a-release). The container runs as a non-root user in `/work`. To work with local files, add `--user "$(id -u):$(id -g)" -v "$PWD:/work"` before the image name.

### Hello World with Docker

Use Bash, curl, tar and Docker with Linux amd64 support and AVX2. Start in a writable directory. The image provides the compiler. The commands below download the matching source archive and extract only the standard library. No local compiler or Bazel installation is required.

```bash
set -e
mkdir rattlex-hello
cd rattlex-hello
tag=v0.0.1
curl -fLsS "https://github.com/chigwell/rattlex/archive/refs/tags/$tag.tar.gz" -o source.tar.gz
tar -xzf source.tar.gz --strip-components=2 "rattlex-${tag#v}/rattlex/library"

cat > hello.rt <<'EOF'
fn main() {
    println!("Hello, world!");
}
EOF

image=rattlex/rattlex:$tag
docker run --rm --platform linux/amd64 --user "$(id -u):$(id -g)" -v "$PWD:/work" "$image" \
  build --unproved --crate-name hello --output hello \
  --library-crates core,os,access,heap,global,alloc,std \
  core=library/core/src/lib.rt os=library/os/src/lib.rt,core \
  access=library/access/src/lib.rt,core,os heap=library/heap/src/lib.rt,core,access,os \
  global=library/global/src/lib.rt,core alloc=library/alloc/src/lib.rt,core,global \
  std=library/std/src/lib.rt,core,access,alloc,global,heap,os hello=hello.rt,core,std

docker run --rm --platform linux/amd64 -v "$PWD:/work:ro" --entrypoint /work/hello "$image"
```

The first container writes the Linux executable to `./hello`. The second overrides the compiler entrypoint to run it and prints `Hello, world!`. Edit `hello.rt` and repeat the two Docker commands to rebuild and run it.

The `--unproved` option skips proof checking for this example. The compiler's notice about unchecked proofs is expected. Use the [Bazel workflow](rattlex/README.md#getting-started) for verification.

### Migrating an existing project

Keep the `.rt` extension. Switch the compiler command and Bazel module to `rattlex`, update the local override and load rules such as `rattlex_library` from `@rattlex//bazel:rules.bzl`. Update proof imports to `Rattlex` and `RattlexGenerated`, dialect attributes to `#![dialect(Rattlex)]` and native linkage declarations to `extern "Rattlex"`. Rebuild dependencies and generated files from source. The new compiler writes different file headers and linker symbols.

### Work on the fork

For development on `main`, use a separate clone and [build from source](rattlex/README.md#building-from-source).

```sh
git clone https://github.com/chigwell/rattlex.git rattlex-dev
cd rattlex-dev/rattlex
```

### Learn Rattlex

- To write Rattlex programs, read [the guide](rattlex/docs/GUIDE.md).
- To learn AnTT, read [the primer](antt/docs/primer.md).
- To work with an AI model, give it [the two skills](skills). They follow the Agent Skills format, so you can copy them into your tool's folder of skills.
- To run binaries on the x86 processor model, follow [its build instructions](x86-model/README.md#building) and look at [the demo applications](x86-model/x86-examples/README.md).

## Security considerations

[The threat model](rattlex/docs/THREAT_MODEL.md) enumerates the trusted base, and lists known holes. [AnTT's README](antt/README.md#trusted-base) describes the proof checker's trusted base.

- AnTT and Rattlex both have known holes, and there may be more. Please do not use either for production use cases.
- Bootstrapping the Rattlex toolchain depends on AnTT, which is currently unverified, which then uses the Rust toolchain. Theorems about Rattlex's compiler do not strictly carry over to the `rattlex` executable since it statically links AnTT and musl.
- Our proofs end at a model of x86 and Linux, whose match with the real ones is tested, not proved. It makes assumptions about its environment, and nothing checks them at run time. For example, it assumes the processor and kernel have no bugs, no debugger is attached, and nobody (including the program itself) writes to its memory through `/proc`. See [the threat model summary](rattlex/docs/THREAT_MODEL.md#the-machine) and the full lists of assumptions for [Linux](x86-model/x86-user/docs/CLAIM.md) and [the processor](x86-model/x86/docs/CLAIM.md).
- A check does not defend against hostile build files or forged caches. Do not share AnTT's or Bazel's cache with people or jobs that you do not trust.
- Rattlex makes no guarantees for a program that's built without proofs.
- The scripts under `tools` and `tests` folders are for trusted input only.

## Open questions

- **Effects**: Contracts can say which system calls a function makes and whether it may panic or fail to terminate, but each statement has its own mechanism. Can we unify these with an effect system in the surface language?
- **Contract legibility**: How can we make contracts legible to human readers that aren't familiar with AnTT? And how can we design the "pit of success" for adopting formal methods?
- **Proving abort-freedom with stack and heap overflows**: Rattlex's semantics model stack and heap overflows but currently don't provide a mechanism to rule them out. How should resource bounds look in contracts and get passed to the optimizing backend?
- **Proving liveness and constant time**: We can prove termination but can't show liveness or security properties around timing or side channels.
- **Proving FFI**: Calls to C take their declared contract as an axiom, and no theorem covers the resulting executable. Is there a way we can easily compose theorems across languages?
- **Rattlex for kernel development**: Rattlex is ideal for high assurance kernel development but needs a freestanding target, model of the hardware, and assembly stubs that don't conform to the calling convention.
- **More targets**: How should library crates be proven across multiple target architectures and operating systems? We currently only support x86-64 Linux with no glibc.
- **Scaling verification**: Rattlex currently verifies a single userspace Linux process. How can it scale up to theorems for large distributed systems?
- **Incremental adoption**: How can we make it easy to incrementally adopt Rattlex within an existing Rust crate graph as well as from other language ecosystems, like JavaScript, the JVM, and .NET?
- **Toolchain and package management**: Rattlex currently assumes a monorepo-like setup driven by Bazel and doesn't provide any package registry.

## Acknowledgments

Rattlex builds on decades of work from the programming languages community. We owe the most to:

- **Rust**: Rattlex's syntax, type system, MIR, and standard library all follow Rust's, and our borrow checker follows Polonius. Our design for pinning comes from withoutboats's articles, especially Pinned Places (withoutboats, 2024).
- **RustBelt and its successors**: Our program logic builds on Iris (Jung et al., JFP 2018), RustBelt (Jung et al., POPL 2018), RustBelt Meets Relaxed Memory (Dang et al., POPL 2020), RustHornBelt (Matsushita et al., PLDI 2022), RefinedRust (Gäher et al., PLDI 2024) and its follow-up (Gäher et al., OOPSLA 2026), and Nola (Matsushita et al., PLDI 2025).
- **Semantics**: MIR's semantics draw on MiniRust, Miri (Jung et al., POPL 2026), Interaction Trees (Xia et al., POPL 2020), Choice Trees (Chappe et al., POPL 2023), and VIP (Lepigre et al., POPL 2022).
- **Termination and deadlock freedom**: We follow Deadlock-Free Channels and Locks (Leino et al., ESOP 2010), Modular Termination Verification (Jacobs et al., ECOOP 2015), and Ghost Signals (Reinhard et al., CAV 2021).
- **Verified compilation**: Our backend's proofs follow the papers on CompCert (Leroy, CACM 2009) and Concurrent CompCert (Cuellar et al., Princeton TR 2020), along with Sequential Reasoning for Optimizing Compilers under Weak Memory Concurrency (Cho et al., PLDI 2022).
- **Compilers and runtimes**: We take our approach to generics from Swift, many optimizations from LLVM, our compiler's data-oriented design from Zig, and our allocator's design from Mimalloc (Leijen et al., APLAS 2019).
- **Type theory**: AnTT implements Cartesian cubical type theory (Angiuli et al., MSCS 2021) with higher inductive types (Cavallo et al., POPL 2019). It draws on cooltt, redtt, Agda, and András Kovács's cctt and smalltt, and its libraries follow Lean and Mathlib.
- **Processor and memory modeling**: We implement a standard non-deterministic operational semantics that describe x86 processors. The instruction semantics are based on the Intel and AMD manuals, as well as on synthesis of observed experimental data, similar to Stratified Synthesis (Heule et al., PLDI 2016). We implement an x86-TSO memory model (Sewell et al., CACM 2010).

See [Rattlex's related work](rattlex/RELATED_WORK.md), [AnTT's sources](antt/docs/sources.md), and [the notices](NOTICE) for the full lists.

## License

Copyright 2026 Anthropic PBC

The code is under the [Apache License 2.0](LICENSE), except where a folder's `NOTICE` or license file says otherwise. [`NOTICE`](NOTICE) lists the notices for the work of others.
