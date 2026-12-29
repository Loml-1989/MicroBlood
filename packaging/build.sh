#!/bin/sh
# Builds what a release needs, into dist/.   packaging/build.sh python   and then   packaging/build.sh pacman   (on Arch)
set -e
cd "$(dirname "$0")/.."
version=$(sed -n 's/^VERSION = "\([0-9.]*\)"$/\1/p' microblood.py)
source="microblood-$version.tar.gz"
case "$1" in
python)
    rm -rf dist
    if command -v uv >/dev/null; then uv build --quiet; else python3 -m build; fi ;;
pacman)
    [ -f "dist/$source" ] || { echo "First run: packaging/build.sh python" >&2; exit 1; }
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    cp "dist/$source" "$work/"
    sum=$(sha256sum "dist/$source" | cut -d' ' -f1)
    sed "/^# packaging\/build.sh/d; s/@VERSION@/$version/; s/@SHA256@/$sum/" packaging/PKGBUILD > "$work/PKGBUILD"
    (cd "$work" && env -u SRCDEST -u BUILDDIR PKGDEST="$work" PKGEXT=.pkg.tar.zst makepkg --nodeps --force)
    cp "$work/PKGBUILD" dist/PKGBUILD
    cp "$work/microblood-$version-1-any.pkg.tar.zst" dist/microblood-arch.pkg.tar.zst ;;
*)
    echo "Usage: packaging/build.sh python|pacman" >&2; exit 2 ;;
esac
ls -l dist
