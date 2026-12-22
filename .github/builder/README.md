# Release builder

Only a maintainer running [Release](../workflows/release.yml) on `main` can request a new version. Use **Actions → Release → Run workflow** or `gh workflow run release.yml --ref main`. Merges do not run this workflow.

## Lifecycle

1. The manual run takes the SHA from the event. The [controller](release.py) reserves the next version in a GitHub draft with that SHA and the original manual run ID. A shared concurrency group serializes the short requests and publication steps. At most one release draft is in flight. A repeat run resumes it, even if `main` has advanced.
2. A GitHub-hosted job asks the server to start the build. The SSH gate checks the run ID against the public GitHub API, including its workflow path, event, repository, branch and commit. The systemd service checks that the commit is reachable from the fork's `main`. A final tag does not need to exist yet.
3. The VPS runs a clean bootstrap in a separate account. Builds share a lock. Each has a 43 GiB memory limit and a 36-hour timeout including queue time. The build receives no GitHub token, SSH agent or administrator credentials. The service checks the stage 4 and 5 binaries, runs `--help` and bundles the compiler with its commit and license notices. These checks do not certify the compiler or its proofs.
4. [Collect release builds](../workflows/compiler.yml) checks the pending draft. While the build is running, a 25-minute environment timer delays the next check without holding a runner or the release lock. The chain stops after publication, failure, a missing request or 88 delayed checks. An independent schedule at minutes 27 and 57 of each hour can also collect a finished build. Run the workflow manually with `checks=0` for one immediate check. It never creates drafts or starts builds.
5. A hosted job verifies the archive's commit, uploads `rattlex-linux-x86_64.tar.gz` and `SHA256SUMS` to the draft by ID, checks both SHA-256 digests returned by GitHub and publishes the release. Only then does the new version become available through `latest`. The initial `v0.0.0` remains a source-only release.
6. After verifying the published tag's commit, the controller dispatches [Publish compiler image](../workflows/docker.yml) on `main`. A separate runner [verifies the published assets](prepare_image.py) against the tag, their GitHub digests and the checksum. It [packages the compiler](Dockerfile) for Linux amd64, bundles the standard library from the verified commit and the [entrypoint](entrypoint.sh), tests `--help`, compiles and runs Hello World offline, then logs in to Docker Hub and pushes `rattlex/rattlex:vX.Y.Z`. It updates `latest` only for the current GitHub release and compares the two manifests.

## Include a checked macOS ARM64 build

1. Download the successful [Check Apple Silicon](../workflows/macos.yml) artifact.
   Verify the CI archive digest against the job log. On the intended release
   commit, run `python3 macos/package.py PATH/TO/rattlex-macos-arm64.tar.gz CI_SHA256 rattlex-macos-arm64.tar.gz`.
   This keeps the verified binaries and original `REVISION`, rejects changed compiler
   sources and adds the license notices. Test the packaged pair on Apple Silicon.
2. Supply the **packaged** archive digest from that command as `macos_sha256`
   when starting **Release** on the same commit. Leave the field empty for a Linux-only release.
3. Check the draft’s tag, target SHA and request marker. Upload the packaged
   `rattlex-macos-arm64.tar.gz` to that draft while the Linux bootstrap runs.
   Leave the draft unpublished. The controller verifies its GitHub digest and
   adds `SHA256SUMS-macos-arm64`. A missing or conflicting archive blocks publication.
   Linux retains the single-entry `SHA256SUMS` for older installers and Docker.

## Operations

- If a build was deliberately stopped before any assets were uploaded, a maintainer can mark its empty workflow draft as paused by replacing `rattlex-build:` in the hidden request marker with `rattlex-paused:`. Collection ignores paused drafts. The next manual **Release** run reuses the same version with the newly selected commit. The existing host accounts, systemd service and GitHub environment keep their infrastructure names.
- A green launch indicates that the request succeeded. Check the [release page](https://github.com/chigwell/rattlex/releases) for publication. A new run of **Release** while a draft is pending checks it immediately. If its build failed, this retries the same commit. After publication, running **Release** again on a newer commit requests a new version.
- To inspect the build on the VPS, substitute the full SHA in `systemctl status rattle-build@SHA.service` or `journalctl -u rattle-build@SHA.service`. Investigate a failure before retrying. Keep the draft unpublished and its request marker intact. An existing asset with a different digest blocks publication.
- The archive remains in `/var/lib/rattle-build/SHA/` for recovery. Monitor disk use and prune old copies only after verifying the published assets. Inspect inactive work directories after a hard kill or power loss.
- If the Docker step fails after publication, run **Publish compiler image** on `main` with the existing GitHub release tag. This reuses the release assets without requesting a new version or recompiling. For a stalled collection, run **Collect release builds** with `checks=88` to restart the delayed checks.
- Run `python3 -B -m unittest discover -s .github/builder` from the repository root with Python 3.12 or newer for offline controller and packaging tests. Only merge trusted changes, including workflow and build script changes.

## GitHub environments

Restrict all three environments to the `main` branch. Keep Docker credentials off the VPS.

- `rattlex-poll` has a 25-minute wait timer and no secrets. The collector stops if the timer is missing or too short.
- `rattlex-docker` holds `DOCKER_USERNAME` and `DOCKER_TOKEN` with push access to `rattlex/rattlex`. Only the registry push step reads them.
- `rattle-builder` holds the restricted SSH credentials described below.

## Host configuration

Use Ubuntu 24.04 on x86-64 with AVX2. Install `build-essential ca-certificates curl git rustup`, GNU utilities, Python 3, OpenSSH and polkit. Use the checkout's `antt/rust-toolchain.toml`.

- Give the unprivileged `rattle-build` account no login shell. Install [the bootstrap](rattle-build) and [the SSH gate](rattle-gate) as root-owned executables under `/usr/local/libexec/`. Create a persistent root-owned file `/usr/local/libexec/rattle-build.lock` with mode 0644. Install [the unit](rattle-build@.service) in `/etc/systemd/system/` and [the polkit rule](49-rattle-build.rules) in `/etc/polkit-1/rules.d/`. Verify the unit and reload systemd.
- Give `rattle-ci` no sudo access. Its shell must support the forced command. Its home, SSH directory and authorized keys file must be root-owned and non-writable by the account. The only authorized key line starts with `restrict,command="/usr/local/libexec/rattle-gate"` followed by the dedicated public key. Allow only public-key SSH and disable forwarding.
- Restrict the `rattle-builder` GitHub environment to the branch `main`. Set `BUILDER_SSH_KEY` to the dedicated CI private key and `BUILDER_KNOWN_HOSTS` to a verified OpenSSH host line with the builder's IPv4 address and Ed25519 key. Keep administrator credentials separate.
- Review and deploy host scripts separately. Never run a privileged installer from a pull request or expose a Docker socket to the builder.
