#!/bin/sh
set -eu

project=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
version=v24.22.3
destination="$project/.tooling/node"
if [ -x "$destination/bin/node" ] && [ "$("$destination/bin/node" --version)" = "$version" ]; then
    printf 'Project Node %s is ready at %s\n' "$version" "$destination"
    exit 0
fi

case "$(uname -s)" in
    Darwin) platform=darwin ;;
    Linux) platform=linux ;;
    *) printf '%s\n' 'Use an isolated Node 24 installation on this platform.' >&2; exit 1 ;;
esac
case "$(uname -m)" in
    arm64|aarch64) architecture=arm64 ;;
    x86_64) architecture=x64 ;;
    *) printf '%s\n' 'Use an isolated Node 24 installation on this architecture.' >&2; exit 1 ;;
esac

archive="node-$version-$platform-$architecture.tar.gz"
release="https://nodejs.org/dist/$version"
mkdir -p "$project/.tooling"
temporary=$(mktemp -d "$project/.tooling/node-download.XXXXXXXX")
trap 'rm -rf "$temporary"' EXIT
curl -fsSL "$release/$archive" -o "$temporary/$archive"
curl -fsSL "$release/SHASUMS256.txt" -o "$temporary/SHASUMS256.txt"
(
    cd "$temporary"
    awk -v archive="$archive" '$2 == archive { print; found = 1 } END { if (!found) exit 1 }' SHASUMS256.txt > archive.sha256
    if command -v shasum >/dev/null 2>&1; then
        shasum -a 256 -c archive.sha256
    else
        sha256sum -c archive.sha256
    fi
    mkdir node
    tar -xzf "$archive" -C node --strip-components 1
    test "$(node/bin/node --version)" = "$version"
)
if [ -e "$destination" ]; then
    mv "$destination" "$temporary/previous"
fi
mv "$temporary/node" "$destination"
printf 'Project Node %s is ready at %s\n' "$version" "$destination"
