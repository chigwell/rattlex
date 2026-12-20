# Contributing to Rattle

PRs are welcome in [chigwell/rattle](https://github.com/chigwell/rattle). We review improvements to Rattle, AnTT, and the x86 model, including documentation fixes, examples, bug fixes, tests, and proofs.

## Choose a change

Small fixes can go straight to a pull request. For a larger design change, consider [opening an issue](https://github.com/chigwell/rattle/issues/new) first to discuss the approach. For bugs, include a minimal example, the revision you tested, and the expected and actual results.

## Prepare your branch

1. Create a topic branch in your fork from the latest [chigwell/rattle main branch](https://github.com/chigwell/rattle/tree/main).
2. Keep the change focused. Add a regression test for a bug fix when practical.
3. Run the checks relevant to the change. See the instructions for [Rattle](rattle/README.md), [AnTT](antt/README.md), or [the x86 model](x86-model/README.md). For documentation changes, preview the Markdown and check the links.

## Submit for review

On the [comparison page](https://github.com/chigwell/rattle/compare), choose **compare across forks** if needed. GitHub may default to the original repository. Check these fields before submitting.

| Field | Selection |
| --- | --- |
| Base repository | `chigwell/rattle` |
| Base branch | `main` |
| Head repository | Your fork |
| Compare branch | Your topic branch |

Explain what changed and why. Include the checks you ran, their results, and any checks you skipped. If the change affects contracts, proofs, or trusted assumptions, describe the effect on existing guarantees.

## Releases

After a pull request merges into `chigwell/rattle:main`, [GitHub Actions](https://github.com/chigwell/rattle/actions/workflows/release.yml) tags the merge commit and publishes a [GitHub Release](https://github.com/chigwell/rattle/releases) with generated notes and source archives. Direct pushes skip publication. Contributors do not need to bump a version or create a tag.

The initial release was published manually as [v0.0.0](https://github.com/chigwell/rattle/releases/tag/v0.0.0). Keep [the installer](install.sh) compatible with the full GitHub source archive. The patch number increases through 99, then resets to zero as the minor number increases (`v0.0.99` → `v0.1.0`). Releases remain research previews.

The [Linux compiler workflow](.github/workflows/compiler.yml) starts a separate source build after the release is created. The binary and its checksum appear later. No pull request job has access to the build host. See [builder operations](.github/builder/README.md) for checks and recovery.
