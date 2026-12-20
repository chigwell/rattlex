# Notices for the `rattlex` executable

`rattlex` is under the Apache License 2.0. It is linked statically, and holds the work below. `bootstrap/notices.sh` copies each file unchanged, and fills in the last table.

| Part | Files |
|---|---|
| The compiler, and the work that it adapts | `rattlex/` |
| AnTT, and the work that it adapts. These also cover AnTT's libraries, which aren't linked. | `antt/` |
| The standard library of TOOLCHAIN | `toolchain/` |
| That toolchain's musl | `rattlex/bootstrap/LICENSE-MUSL` |
| Its unwinder, start files and arithmetic routines, from LLVM | `rattlex/bootstrap/LICENSE-LIBUNWIND`, and `compiler_builtins` below |

musl's text is that of 1.2.6. It differs from that of 1.2.5, which is linked, only in one contributor's name.

## Crates

Each has a folder in `crates/`.

| Crate | Version | License |
|---|---|---|
