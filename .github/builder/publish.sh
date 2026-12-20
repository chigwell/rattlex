#!/bin/bash
# Runs on GitHub-hosted Linux. Never execute the downloaded compiler here.
set -euo pipefail
[[ $GITHUB_REPOSITORY == chigwell/rattle && $GITHUB_REF == refs/heads/main ]]
[[ $TAG =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]
repo="repos/$GITHUB_REPOSITORY"
archive=rattle-linux-x86_64.tar.gz
release=$(gh api "$repo/releases/tags/$TAG")
jq -e --arg tag "$TAG" '.tag_name == $tag and .draft == false and .prerelease == false' <<< "$release" >/dev/null
release_id=$(jq -r .id <<< "$release")

commit() {
    gh api "$repo/git/ref/tags/$TAG" | jq -er '.object | select(.type=="commit") | .sha'
}
sha=$(commit)
[[ $sha =~ ^[0-9a-f]{40}$ ]]
gh api "$repo/compare/$sha...main?per_page=1" |
    jq -e '.status == "ahead" or .status == "identical"' >/dev/null
if jq -e --arg file "$archive" '([.assets[] | select(.state=="uploaded") | .name] |
    contains([$file, "SHA256SUMS"]))' <<< "$release" >/dev/null; then
    echo "$TAG already has both assets."
    exit 0
fi

umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
printf '%s\n' "${BUILDER_SSH_KEY:?}" > key
printf '%s\n' "${BUILDER_KNOWN_HOSTS:?}" > known_hosts
unset BUILDER_SSH_KEY BUILDER_KNOWN_HOSTS
read -r host type _ < <(grep -vE "^(#|$)" known_hosts)
[[ $host =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ && $type == ssh-ed25519 ]]
builder() {
    ssh -F /dev/null -T -o BatchMode=yes -o IdentitiesOnly=yes -i ./key \
        -o StrictHostKeyChecking=yes -o UserKnownHostsFile=./known_hosts \
        -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ClearAllForwardings=yes \
        "rattle-ci@$host" "$1 $TAG $sha"
}
action=ensure
if [[ ${RETRY:-false} == true ]]; then action=retry; fi
state=$(builder "$action")
case "$state" in
    building)
        echo "$TAG ($sha) is building on the VPS. A scheduled run will collect it." |
            tee -a "$GITHUB_STEP_SUMMARY"
        exit 0 ;;
    ready) ;;
    *) echo "Unexpected response from builder." >&2; exit 1 ;;
esac

builder fetch > "$archive"
test "$(tar -xOzf "$archive" COMMIT)" = "$sha"
tar -tzf "$archive" | grep -Fx rattle
sha256sum "$archive" > SHA256SUMS
for file in "$archive" SHA256SUMS; do
    digest="sha256:$(sha256sum "$file" | cut -d' ' -f1)"
    test "$(commit)" = "$sha"
    current=$(gh api "$repo/releases/tags/$TAG")
    test "$(jq -r .id <<< "$current")" = "$release_id"
    if ! jq -e --arg name "$file" 'any(.assets[]; .name == $name)' <<< "$current" >/dev/null; then
        gh release upload "$TAG" "$file" --repo "$GITHUB_REPOSITORY"
    fi
    gh api "$repo/releases/$release_id" |
        jq -e --arg name "$file" --arg digest "$digest" \
            'any(.assets[]; .name == $name and .state == "uploaded" and .digest == $digest)' >/dev/null
    echo "Verified $TAG/$file ($digest)" | tee -a "$GITHUB_STEP_SUMMARY"
done
