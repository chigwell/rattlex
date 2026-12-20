# Working with this repository

Rattle is a Rust-like language whose contracts and proofs are written in AnTT, a proof assistant. Neither is Rust, Lean or Agda, so read the matching skill before you write any.

| To write | Read |
|---|---|
| Rattle code, contracts or proofs (`.rt` files, `specs/`, `proofs/`) | [skills/rattle/SKILL.md](skills/rattle/SKILL.md), then the one below |
| AnTT definitions or proofs (`.antt` files) | [skills/antt/SKILL.md](skills/antt/SKILL.md) |

Use the [chigwell/rattle release installer](README.md#install-a-release) for a tagged toolchain. Respect the project's pinned tag and existing Bazel override. The `@rattle` labels refer to the inner `rattle/` module in the source tree. Keep `antt/`, `x86-model/` and both skills from the same version.

The compiler has to be [built from source](rattle/README.md#building-from-source) first, which takes hours. Check for `rattle/build/rattle` before you start that.

## Contributing

PRs are welcome. Follow the [contributing guide](CONTRIBUTING.md) and target the `main` branch of `chigwell/rattle` when opening a pull request.
