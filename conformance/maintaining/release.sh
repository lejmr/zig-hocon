#!/bin/sh
# The repository side of a conformance suite release
# (.github/workflows/conformance-release.yml runs it).
#
#   conformance/maintaining/release.sh --check <version>        refuse a version that cannot be released
#   conformance/maintaining/release.sh <version>                conformance/CHANGELOG.md and
#                                                               conformance/VERSION say the version;
#                                                               nothing is committed
#   conformance/maintaining/release.sh --notes <version>        the version's CHANGELOG section
#   conformance/maintaining/release.sh --dist <version> <dir>   the release tarball and its
#                                                               checksum, into <dir>
#
# The suite has versions of its own, apart from zig-hocon's: tags are
# conformance-vX.Y.Z, conformance-vX follows the newest X.y.z and
# conformance-latest the newest release: what the GitHub Action's users name
# when they do not pin one. conformance/README.md, "Versions", says
# what each part of the number promises.
set -eu
caller=$(pwd)
cd "$(dirname "$0")/.."

mode=prepare
case "${1:-}" in
    --check | --notes | --dist) mode=${1#--}; shift ;;
esac
v=${1:?usage: conformance/maintaining/release.sh [--check | --notes | --dist] <version> [<dir>]}

fail() {
    echo "::error::$*" >&2
    exit 1
}

if [ "$mode" = notes ]; then
    awk -v head="## [$v]" '
        index($0, head) == 1 { found = 1; next }
        found && /^## \[/ { exit }
        found { print }
    ' CHANGELOG.md | sed -e '/./,$!d'
    exit 0
fi

if [ "$mode" = dist ]; then
    out=${2:?usage: conformance/maintaining/release.sh --dist <version> <dir>}
    case "$out" in /*) ;; *) out=$caller/$out ;; esac
    mkdir -p "$out"
    out=$(cd "$out" && pwd)
    name=hocon-conformance-$v
    stage=$(mktemp -d)
    trap 'rm -rf "$stage"' EXIT
    # What someone needs to run the suite on their parser, and to read why a
    # case says what it says: the cases, the runner and the gate, the example
    # adapter and the documents run.sh and the README point at. Not the
    # results of other implementations, nor the adapters and tools that only
    # make sense inside this repository.
    mkdir -p "$stage/$name/adapters" "$stage/$name/maintaining" "$stage/$name/ci"
    cp -R suite "$stage/$name/suite"
    cp run.sh README.md CHANGELOG.md "$stage/$name/"
    cp ../LICENSE "$stage/$name/LICENSE"
    cp adapters/example.sh "$stage/$name/adapters/"
    cp ci/gate.py ci/github-init.py "$stage/$name/ci/"
    cp maintaining/suite.py maintaining/*.md "$stage/$name/maintaining/"
    echo "$v" > "$stage/$name/VERSION"
    find "$stage" -name __pycache__ -prune -exec rm -rf {} +
    # the same bytes from the same commit: no owner, one date, a fixed order
    mtime=$(git log -1 --format=%cI 2>/dev/null || date -u +%Y-%m-%dT%H:%M:%SZ)
    (cd "$stage" && find "$name" -print | LC_ALL=C sort > files &&
        if tar --version 2>/dev/null | grep -q GNU; then
            tar --owner=0 --group=0 --numeric-owner --mtime="$mtime" --no-recursion -cf - -T files
        else
            tar --uid 0 --gid 0 --numeric-owner --no-recursion -cf - -T files
        fi) | gzip -n -9 > "$out/$name.tar.gz"
    (cd "$out" && { sha256sum "$name.tar.gz" 2>/dev/null || shasum -a 256 "$name.tar.gz"; } > "$name.tar.gz.sha256")
    echo "$out/$name.tar.gz"
    exit 0
fi

echo "$v" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || fail "'$v' is not a version like 1.0.0"
if git rev-parse -q --verify "refs/tags/conformance-v$v" >/dev/null; then
    fail "tag conformance-v$v exists: $v was released already"
fi
# a release never goes backwards: 1.2.0 after 1.3.0 would move conformance-v1
# and conformance-latest back
last=$(git tag -l 'conformance-v*.*.*' | sed 's/^conformance-v//' | sort -t. -k1,1n -k2,2n -k3,3n | tail -1)
if [ -n "$last" ]; then
    newest=$(printf '%s\n%s\n' "$last" "$v" | sort -t. -k1,1n -k2,2n -k3,3n | tail -1)
    [ "$newest" = "$v" ] || fail "$v is older than conformance-v$last, the newest release"
fi
if ! grep -q "^## \[$v\]" CHANGELOG.md; then
    grep -q '^## \[Unreleased\]$' CHANGELOG.md || fail "conformance/CHANGELOG.md has neither '## [$v]' nor '## [Unreleased]'"
    entries=$(awk '$0 == "## [Unreleased]" { f = 1; next } f && /^## \[/ { exit } f && /^- / { n++ } END { print n + 0 }' CHANGELOG.md)
    [ "$entries" -gt 0 ] || fail "'## [Unreleased]' in conformance/CHANGELOG.md has no entries: nothing to release"
fi
[ "$mode" = check ] && { echo "conformance-v$v can be released"; exit 0; }

if ! grep -q "^## \[$v\]" CHANGELOG.md; then
    sed -i.bak "s/^## \[Unreleased\]\$/## [$v] - $(date -u +%F)/" CHANGELOG.md
    rm -f CHANGELOG.md.bak
fi
echo "$v" > VERSION
grep -q "^## \[$v\]" CHANGELOG.md || fail "conformance/CHANGELOG.md has no section for $v"
echo "conformance-v$v: conformance/CHANGELOG.md and conformance/VERSION"
