# Working with this repository

Rattlex is a Rust-like language whose contracts and proofs are written in AnTT, a proof assistant. Neither is Rust, Lean or Agda, so read the matching skill before you write any.

| To write | Read |
|---|---|
| Rattlex code, contracts or proofs (`.rt` files, `specs/`, `proofs/`) | [skills/rattlex/SKILL.md](skills/rattlex/SKILL.md), then the one below |
| AnTT definitions or proofs (`.antt` files) | [skills/antt/SKILL.md](skills/antt/SKILL.md) |

Use the [chigwell/rattlex release installer](README.md#install-a-release) for a tagged toolchain. Respect the project's pinned tag and existing Bazel override. The `@rattlex` labels refer to the inner `rattlex/` module in the source tree. Keep `antt/`, `x86-model/` and both skills from the same version.

Check for `rattlex/build/rattlex` first. For a release, [install the matching compiler and source tree](README.md#install-a-release) from chigwell/rattlex using the project's pinned tag or `latest`. For a development checkout, [build from source](rattlex/README.md#building-from-source), which takes hours.

## Contributing

PRs are welcome. Follow the [contributing guide](CONTRIBUTING.md) and target the `main` branch of `chigwell/rattlex` when opening a pull request.
