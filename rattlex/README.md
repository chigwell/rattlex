# Rattlex

This folder contains the Rattlex language, its compiler, program logic, standard library and examples. If you are new to Rattlex, [install a release](../README.md#install-a-release) and then read [the guide](docs/GUIDE.md).

## How it works

- **Contracts**: Functions declare `requires` and `ensures` contracts written in AnTT. The compiler turns each function into proof obligations, discharges the routine ones from the borrow checker, and leaves the rest to a tactic or [handwritten proof](docs/BY_HAND.md).
- **Verified unsafe code**: `unsafe` blocks are verified along with everything else, so a verified program without foreign code has no undefined behavior.
- **A Rust dialect**: Rattlex supports a Rust dialect, similar to how Rust handles editions. You can start from [ordinary Rust](tests/dialect/README.md) without contracts and get memory safety proofs, often without manual proof effort.
- **A verified backend**: Proofs are about MIR, the compiler's intermediate representation, and [the backend's theorem](compiler/backend/refinement/README.md) carries them down to the executable for programs without foreign code. The front end, which lowers source to MIR, is proven memory safe apart from its calls into AnTT, but we trust it to be correct.
- **Self-hosting**: The compiler is written in Rattlex and [bootstraps from AnTT](#bootstrapping).

## Bootstrapping

The Rattlex compiler is written in Rattlex, so something else has to compile it first. We use AnTT for this, which means that you can [build the whole toolchain from source](#building-from-source) without a prebuilt Rattlex binary.

1. **Build AnTT**: Cargo builds AnTT, which can run programs as well as check proofs. This currently trusts the production implementation of AnTT in Rust.
2. **Build a first compiler**: AnTT runs a small Rattlex compiler that is itself written in AnTT, with a reference front end and a simple, verified backend. This compiles the real compiler's source into an executable.
3. **Self-host**: The compiler then rebuilds itself multiple times, ending with two O3 builds that must match byte for byte.

The final `rattlex` executable is not verified, since it statically links AnTT and we build it without checking proofs. To avoid trusting it to check its own backend, we also [recheck those proofs](bootstrap/recheck/README.md) with AnTT alone. See [the bootstrap's README](bootstrap/README.md) for each stage and what is trusted.

## Limitations

The verified backends target x86-64 Linux. The [experimental Apple Silicon port](../macos/README.md) builds separately and checks contracts at the MIR level. The language and standard library are [incomplete](docs/GUIDE.md#what-is-missing).

A verified program can still abort by running out of stack or heap, and the backend's theorem allows a stack overflow at any call. [The threat model](docs/THREAT_MODEL.md) enumerates the trusted base and lists known holes.

For a first program without installing Bazel, try [Hello World with Docker](../README.md#hello-world-with-docker). The image bundles the standard library and supports `build hello.rt` without checking proofs.

## Getting started

On Apple Silicon, [install the macOS ARM64 release](../README.md#install-a-release)
and [compile a native program](../README.md#hello-world-on-apple-silicon).
The Bazel instructions below are for Linux.

From v0.0.4, the installed compiler also handles a single trusted source file
on either platform. `build/rattlex build hello.rt` creates `./hello` if that
path is unused. `build/rattlex run hello.rt` compiles in a temporary directory,
runs the program and returns its status. Both shortcuts pass `--unproved` and
offer no verification guarantees. They read `library/` beside the `build/`
directory. Set `RATTLEX_LIBRARY` to the matching library directory if you move
the executable separately.

You will need x86-64 Linux with AVX2, 16 GiB of memory, about 10 GB of disk, network access, gcc, and [Bazelisk](https://bazel.build/install/bazelisk) installed as `bazel`. [Install a tagged release](../README.md#install-a-release) for a prebuilt compiler or [build from an existing source tree](#building-from-source). Only a local bootstrap requires rustup and 32 GiB of memory. Once you have `build/rattlex`, run the following from this folder.

```sh
echo hello | bazel run //tests/programs/cat   # prove a program that copies its input, and run it
bazel test //tests/runner/stack:stack_test    # run a crate's #[test] functions
```

The first build checks the logic and standard library, which takes about 5 minutes on 12 cores. See [`tests/outside`](tests/outside) for how to use Rattlex from your own Bazel module.

## Using this fork from another project

After [installing a tagged release](../README.md#install-a-release) into the default `rattlex/` directory, run these commands from its parent. They create a project next to the installation using the [external example](tests/outside).

```sh
mkdir my-app && cd my-app
example=../rattlex/rattlex/tests/outside
cp -R "$example/.bazelversion" "$example/BUILD.bazel" "$example/src" .
cat > MODULE.bazel <<'EOF'
bazel_dep(name = "rattlex")
local_path_override(module_name = "rattlex", path = "../rattlex/rattlex")
EOF
bazel query '//:program + @rattlex//library/std' --output=location
bazel build //:program
```

The root project's `MODULE.bazel` selects the source. Adjust the path to the directory containing [Rattlex's MODULE.bazel](MODULE.bazel) if you use a different layout. The query loads the build rules and lists the program and standard library targets. The build then checks and compiles the program.

In `BUILD.bazel`, `@rattlex//bazel:rules.bzl` loads [the rules](bazel/rules.bzl) and `@rattlex//library/std` selects [the standard library](library/std) from that same installation. Keep both labels unchanged. When switching versions, update the override to the new module directory. For a development clone named `rattlex-dev`, use `../rattlex-dev/rattlex` instead.

## Building without proofs

`rattlex build --unproved` skips all proofs, which is the fastest way to iterate. Rattlex makes no guarantees for these builds, and even safe code can corrupt memory.

```sh
bazel build --output_groups=code //library/{core,os,access,heap,global,alloc,std}
build/rattlex build --unproved --crate-name bank --output build/bank \
    --library-crates core,os,access,heap,global,alloc,std \
    $(for c in core os access heap global alloc std; do echo $c=bazel-bin/library/$c/$c.rti; done) \
    bank=tests/first_programs/bank/src/main.rt,core,std
build/bank
```

## Building from source

Run these commands from the inner `rattlex/` directory of the [release source tree or development clone](../README.md#getting-started). Bootstrapping the compiler takes four to six hours on 12 cores with 32 GiB of memory. You will need [rustup](https://rustup.rs), network access, Bash 4.4 or later, the GNU command line tools (coreutils 8.31 or later), and the x86 model in `../x86-model`. Then run:

```sh
(cd ../antt && rustup target add x86_64-unknown-linux-musl)
./bootstrap.sh
```

This builds AnTT with Cargo, uses AnTT to build a first compiler, and then rebuilds the compiler with itself four times, checking that the last two builds match byte for byte. The result is in `build/rattlex`. A healthy run can be silent for an hour, and it prints a harmless note that some functions aren't compiled. After editing the compiler or the logic, run `./bootstrap.sh build/rattlex` to rebuild from your existing compiler in about 45 minutes.

## Testing

The tests run unverified programs, so we recommend running them in a sandbox. These take about 90 and 45 minutes on 12 cores, and you should allow 32 GiB of memory and 100 GB of disk.

```sh
bazel test --define checked=off //...              # tests, and proofs of the logic, library and examples
bazel test //compiler:proved //compiler:verdicts   # the compiler's own proofs
```

The `rattlex` executable checks these proofs itself, and it is not verified since it links AnTT and musl. You can [recheck the backend's proofs](bootstrap/recheck/README.md) with AnTT alone.

## Layout

| Folder | Contents |
|---|---|
| `compiler/` | The compiler, as ordinary Rattlex crates |
| `library/` | `core`, `alloc`, `std` and the allocators, with their proofs |
| `logic/` | The semantics of MIR and the program logic, as AnTT libraries |
| `bootstrap/`, `reference/` | The backend and front end, written in AnTT, that bootstrap the compiler |
| `examples/` | Larger verified programs, such as [a compiler](examples/exprc/README.md), [zlib](examples/zlib/README.md) and [a ray tracer](examples/ray_tracer/README.md) |
| `tests/` | Compiler tests and [smaller verified programs](tests/programs/README.md) |
| `docs/` | The guide, the threat model, and references for [macros](docs/MACROS.md) and handwritten proofs |
| `tools/` | [The formatter](tools/format/README.md), [a tracer](tools/tracer/README.md) and other utilities |
| `bazel/`, `antt/` | Bazel rules and links to AnTT's libraries |
| `third_party/` | Ported code, and the licenses of the projects that Rattlex builds on |

Each crate keeps its specifications in `specs/` and its proofs in `proofs/`. See [RELATED_WORK.md](RELATED_WORK.md) and [NOTICE](NOTICE) for the work that Rattlex builds on.
