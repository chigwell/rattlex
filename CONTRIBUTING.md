# Contributing to Rattlex

PRs are welcome in [chigwell/rattlex](https://github.com/chigwell/rattlex). We review improvements to Rattlex, AnTT, and the x86 model, including documentation fixes, examples, bug fixes, tests, and proofs.

## Choose a change

Small fixes can go straight to a pull request. For a larger design change, consider [opening an issue](https://github.com/chigwell/rattlex/issues/new) first to discuss the approach. For bugs, include a minimal example, the revision you tested, and the expected and actual results.

## Prepare your branch

1. Create a topic branch in your fork from the latest [chigwell/rattlex main branch](https://github.com/chigwell/rattlex/tree/main).
2. Keep the change focused. Add a regression test for a bug fix when practical.
3. Run the checks relevant to the change. See the instructions for [Rattlex](rattlex/README.md), [AnTT](antt/README.md), or [the x86 model](x86-model/README.md). For documentation changes, preview the Markdown and check the links.

## Submit for review

On the [comparison page](https://github.com/chigwell/rattlex/compare), choose **compare across forks** if needed. GitHub may default to the original repository. Check these fields before submitting.

| Field | Selection |
| --- | --- |
| Base repository | `chigwell/rattlex` |
| Base branch | `main` |
| Head repository | Your fork |
| Compare branch | Your topic branch |

Explain what changed and why. Include the checks you ran, their results, and any checks you skipped. If the change affects contracts, proofs, or trusted assumptions, describe the effect on existing guarantees.

## Releases

Merges and pushes to `main` accumulate changes without creating tags or starting compiler builds. Maintainers choose when to ship a batch of changes.

1. Open [Actions → Release](https://github.com/chigwell/rattlex/actions/workflows/release.yml), click **Run workflow**, select **main** and run it. There is no version field.
2. The workflow pins that commit and reserves the next version in a draft. The patch number increases through 99, then rolls over to the next minor version (`v0.0.99` → `v0.1.0`). New commits wait for the next release.
3. The VPS builds the Linux compiler. [Collect release builds](https://github.com/chigwell/rattlex/actions/workflows/compiler.yml) periodically checks the pending draft and publishes the tag and release once the archive and checksum have been verified. Until then, `latest` keeps pointing at the previous release.
4. [Publish compiler image](https://github.com/chigwell/rattlex/actions/workflows/docker.yml) packages the published compiler, tests it in a container and pushes the matching `vX.Y.Z` tag to [Docker Hub](https://hub.docker.com/r/rattlex/rattlex). Only the current GitHub release updates the Docker `latest` tag.

A second run resumes the same draft. A commit that already has a version gets no new tag. See [builder operations](.github/builder/README.md) for recovery. Keep [the installer](install.sh) compatible with tagged source archives. Releases remain research previews.
