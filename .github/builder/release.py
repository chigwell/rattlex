"""GitHub-hosted release controller. Never execute code from the build host."""
import hashlib
import http.client
import json
import os
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

REPO = "chigwell/rattlex"
VERSION = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
MARKER = r"([1-9][0-9]*)(?: macos-arm64:([0-9a-f]{64}|pending))? -->\r?\n"
REQUEST = re.compile(r"<!-- rattlex-build:" + MARKER)
PAUSED = re.compile(r"<!-- rattlex-paused:" + MARKER)
ARCHIVE = "rattlex-linux-x86_64.tar.gz"
CHECKSUM = "SHA256SUMS"
MAC_ARCHIVE = "rattlex-macos-arm64.tar.gz"
MAC_CHECKSUM = "SHA256SUMS-macos-arm64"
INITIAL = "v0.0.0"


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def report(message):
    print(message, flush=True)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(message, file=summary)


def set_output(name, tag):
    with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
        print(f"{name}={tag}", file=stream)


def api(path, method="GET", **fields):
    command = ["gh", "api", f"repos/{REPO}/{path}", "--method", method]
    data = None
    if fields:
        command.extend(["--input", "-"])
        data = json.dumps(fields).encode()
    return json.loads(subprocess.check_output(command, input=data))


def listing(path):
    pages = subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/{path}?per_page=100"]
    )
    return [entry for page in json.loads(pages) for entry in page]


def increment_version(major, minor, patch):
    if patch >= 99:
        return f"v{major}.{minor + 1}.0"
    return f"v{major}.{minor}.{patch + 1}"


def next_tag(tags, sha):
    versions = []
    for tag in tags:
        match = VERSION.fullmatch(tag["name"])
        if match:
            if tag["commit"]["sha"] == sha:
                return None
            versions.append(tuple(map(int, match.groups())))
    if not versions:
        return INITIAL
    return increment_version(*max(versions))


def reusable_draft(releases, tag):
    # Only an explicitly paused, empty workflow draft can be retargeted.
    reserved = [r for r in releases if r["tag_name"] == tag]
    if not reserved:
        return None
    old = reserved[0]
    require(len(reserved) == 1 and old["draft"] and not old["prerelease"]
            and old["author"]["login"] == "github-actions[bot]" and not old["assets"]
            and PAUSED.match(old["body"] or ""), f"{tag} is already reserved.")
    return old


def select_request(releases, manual):
    drafts = [r for r in releases if r["draft"] and REQUEST.match(r["body"] or "")]
    require(len(drafts) <= 1, "Multiple build drafts need review.")
    if drafts:
        return drafts[0]
    if not manual:
        return None

    sha = os.environ["GITHUB_SHA"]
    tag = next_tag(listing("tags"), sha)
    if tag is None:
        report(f"{sha} already has a version. Nothing to release.")
        return None
    paused = reusable_draft(releases, tag)
    run = os.environ["GITHUB_RUN_ID"]
    mac = os.environ.get("MACOS_SHA256", "")
    require(not mac or re.fullmatch("[0-9a-f]{64}", mac), "Invalid macOS SHA-256.")
    if os.environ.get("BUILD_MACOS") == "true":
        require(not mac, "Choose either an automatic Mac build or a pinned archive.")
        mac = "pending"
    marker = f" macos-arm64:{mac}" if mac else ""
    notes = api("releases/generate-notes", "POST", tag_name=tag, target_commitish=sha)
    intro = ""
    if mac:
        intro = (f"[Install Rattlex {tag}](https://github.com/{REPO}/blob/{tag}/README.md#install-a-release) "
                 "on Linux x86-64 with AVX2 or macOS ARM64 (experimental). "
                 "The macOS archive includes the compiler, its AnTT library and the original CI revision. "
                 "ARM64 code generation and the Darwin runtime are outside the Linux verification theorem.\n\n")
    endpoint = f"releases/{paused['id']}" if paused else "releases"
    draft = api(endpoint, "PATCH" if paused else "POST", draft=True, tag_name=tag,
                target_commitish=sha, name=tag, body=f"<!-- rattlex-build:{run}{marker} -->\n\n{intro}{notes['body']}")
    require(draft["draft"] and draft["target_commitish"] == sha and draft["tag_name"] == tag,
            "GitHub did not pin the requested version and commit.")
    return draft


def builder(command, output=None):
    lines = Path("known_hosts").read_text().splitlines()
    host, kind, *_ = next(line.split() for line in lines if line.strip() and not line.startswith("#"))
    require(re.fullmatch(r"(?:[0-9]+\.){3}[0-9]+", host) and kind == "ssh-ed25519",
            "Invalid host key configuration.")
    result = subprocess.run(
        ["ssh", "-F", "/dev/null", "-T", "-i", "key", "-o", "BatchMode=yes",
         "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes",
         "-o", "UserKnownHostsFile=known_hosts", "-o", "ConnectTimeout=20",
         "-o", "ServerAliveInterval=30", "-o", "ClearAllForwardings=yes",
         f"rattle-ci@{host}", command],
        stdout=output or subprocess.PIPE, check=True, timeout=600,
    )
    if output is None:
        return result.stdout.decode().strip()


def upload(release_id, path):
    # Address the draft by numeric ID. Its tag does not exist yet.
    connection = http.client.HTTPSConnection("uploads.github.com", timeout=180)
    try:
        with path.open("rb") as data:
            connection.request("POST", f"/repos/{REPO}/releases/{release_id}/assets?name={path.name}",
                               body=data, headers={
                                   "User-Agent": "rattlex-release",
                                   "Authorization": "Bearer " + os.environ["GH_TOKEN"],
                                   "Content-Type": "application/octet-stream",
                                   "Content-Length": str(path.stat().st_size),
                               })
            response = connection.getresponse()
            require(response.status == 201, f"Upload of {path.name} failed ({response.status}).")
            response.read()
    finally:
        connection.close()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_archive(path, sha):
    with tarfile.open(path, "r:gz") as package:
        compiler = package.getmember("rattlex")
        commit = package.getmember("COMMIT")
        require(compiler.isfile() and compiler.size > 0 and compiler.mode & 0o111,
                "Invalid compiler file.")
        require(commit.isfile() and commit.size == 41 and
                package.extractfile(commit).read() == (sha + "\n").encode(), "Wrong build commit.")


def current_assets(endpoint, release):
    fresh = api(endpoint)
    require(all(fresh[k] == release[k] for k in
                ("tag_name", "draft", "prerelease", "target_commitish", "body")),
            "Release changed during upload.")
    return {a["name"]: a for a in fresh["assets"]}


def upload_missing_assets(release_id, existing, expected):
    # Check every conflict before uploading any missing file.
    for name, value in expected.items():
        if name in existing:
            require(existing[name]["digest"] == value and existing[name]["state"] == "uploaded",
                    f"Conflicting asset {name}. No files overwritten.")
    for name in expected:
        if name not in existing:
            upload(release_id, Path(name))


def collect(release, manual):
    tag = release["tag_name"]
    sha = release["target_commitish"]
    endpoint = f"releases/{release['id']}"
    require(VERSION.fullmatch(tag) and re.fullmatch("[0-9a-f]{40}", sha)
            and not release["prerelease"], "Invalid release target.")
    command = f"status {tag} {sha}"
    match = REQUEST.match(release["body"] or "")
    require(release["draft"] and match and release["author"]["login"] == "github-actions[bot]",
            "Expected a release workflow draft.")
    if manual:
        command = f"start {tag} {sha} {match.group(1)}"

    require(api(f"compare/{sha}...main?per_page=1")["status"] in ("ahead", "identical"),
            "Requested commit is outside main.")
    state = builder(command)
    if match.group(2) == "pending":
        require(state in ("ready", "building"), "Unexpected response from the build host.")
        if manual and os.environ["GITHUB_RUN_ID"] == match.group(1):
            set_output("macos_draft", str(release["id"]))
        report(f"{tag} is waiting for the checked Apple Silicon build from run {match.group(1)}.")
        set_output("building", tag)
        return
    if state == "building":
        report(f"{tag} ({sha}) is building. Scheduled checks will collect it.")
        set_output("building", tag)
        return
    require(state == "ready", "Unexpected response from the build host.")
    archive, checksum = Path(ARCHIVE), Path(CHECKSUM)
    with archive.open("wb") as output:
        builder(f"fetch {tag} {sha}", output)
    verify_archive(archive, sha)
    checksum.write_text(f"{digest(archive)}  {ARCHIVE}\n")
    expected = {p.name: "sha256:" + digest(p) for p in (archive, checksum)}

    existing = current_assets(endpoint, release)
    # The workflow or maintainer stages the checked Mac archive on this draft while Linux builds.
    # Keep the Linux checksum single-entry for older installers and Docker.
    mac = match.group(2)
    if mac:
        require(MAC_ARCHIVE in existing, "Attach the requested macOS archive before publication.")
        Path(MAC_CHECKSUM).write_text(f"{mac}  {MAC_ARCHIVE}\n")
        expected[MAC_ARCHIVE] = "sha256:" + mac
        expected[MAC_CHECKSUM] = "sha256:" + digest(Path(MAC_CHECKSUM))
    else:
        require(MAC_ARCHIVE not in existing and MAC_CHECKSUM not in existing,
                "Unexpected macOS assets on a Linux-only draft.")
    upload_missing_assets(release["id"], existing, expected)
    assets = current_assets(endpoint, release)
    for name, value in expected.items():
        require(assets[name]["state"] == "uploaded" and assets[name]["digest"] == value,
                f"Could not verify {name}.")
    require(next_tag(listing("tags"), sha) == tag, "Version changed while building.")
    # GitHub can replace an unpublished draft's version with an untagged-* ID
    # when updating it without explicitly passing the tag name.
    published = api(endpoint, "PATCH", draft=False, tag_name=tag, target_commitish=sha,
                    make_latest="true", body=REQUEST.sub("", release["body"], count=1).lstrip())
    require(not published["draft"] and not published["prerelease"] and published["tag_name"] == tag
            and published["published_at"], "GitHub did not publish the release.")
    require(api(f"git/ref/tags/{tag}")["object"]["sha"] == sha, "Unexpected tag commit.")
    report(f"Verified [{tag}](https://github.com/{REPO}/releases/tag/{tag}) and {len(expected)} assets.")
    set_output("published", tag)


def is_release_request():
    event = os.environ["GITHUB_EVENT_NAME"]
    ref = os.environ["GITHUB_WORKFLOW_REF"]
    require(os.environ["GITHUB_REPOSITORY_ID"] == "1503341447"
            and os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/main",
            "Unexpected repository or branch.")
    if ref == f"{REPO}/.github/workflows/compiler.yml@refs/heads/main":
        require(event in ("workflow_dispatch", "schedule"), "Unexpected collection event.")
        return False
    require(ref == f"{REPO}/.github/workflows/release.yml@refs/heads/main"
            and event == "workflow_dispatch", "Expected a manual Release run.")
    return True


def main():
    manual = is_release_request()
    require(os.environ.get("BUILDER_SSH_KEY") and os.environ.get("BUILDER_KNOWN_HOSTS"),
            "Missing credentials in the rattle-builder environment.")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        Path("key").write_text(os.environ.pop("BUILDER_SSH_KEY").strip() + "\n")
        known = os.environ.pop("BUILDER_KNOWN_HOSTS")
        Path("known_hosts").write_text(known.strip() + "\n")
        releases = listing("releases")
        request = select_request(releases, manual)
        if request:
            collect(request, manual)


if __name__ == "__main__":
    main()
