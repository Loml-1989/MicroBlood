#!/bin/sh
# Builds the page into site/public. Needs Blood.   ./build.sh preview   also opens it at http://localhost:8017
set -e
here=$(cd "$(dirname "$0")" && pwd)
out="$here/public"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
(cd "$here/light" && blood build --release --target wasm32-unknown-unknown --emit cdylib -o "$out/light.wasm")
(cd "$here/page" && blood build --release -o "$work/page")
"$work/page" > "$out/index.html"
chmod 644 "$out/light.wasm"
if [ "$1" = preview ]; then
    cp -r "$out" "$work/www"
    cp "$here/../trailer/microblood-trailer-2.mp4" "$work/www/trailer.mp4"
    sed -i.old 's#{{repo}}#your-name/MicroBlood#g; s#{{url}}#http://localhost:8017#g' "$work/www/index.html"
    echo "Open http://localhost:8017   Stop with Ctrl+C"
    python3 -m http.server 8017 --bind 127.0.0.1 --directory "$work/www"
fi
