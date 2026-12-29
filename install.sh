#!/bin/sh
# Linux: adds MicroBlood to your app launcher and the command `microblood`. Undo with: ./install.sh remove
set -e
here=$(cd "$(dirname "$0")" && pwd)
py="${PYTHON:-python3}"
bin="$HOME/.local/bin/microblood"
app="${XDG_DATA_HOME:-$HOME/.local/share}/applications/microblood.desktop"
# pip already made the command `microblood`, so leave that one alone.
[ -e "$here/packaged" ] && mine=no || mine=yes
if [ "$1" = remove ]; then
    [ $mine = no ] || rm -f "$bin"
    rm -f "$app"
    echo "Removed. Your programs are still there."
    exit
fi
"$py" -c 'import serial, PySide6' 2>/dev/null || echo "Still needed: pyserial and PySide6 (see step 1 in README.md)"
mkdir -p "$(dirname "$app")"
if [ $mine = yes ]; then
    mkdir -p "$(dirname "$bin")"
    printf '#!/bin/sh\nexec "%s" "%s/launch.py" "$@"\n' "$py" "$here" > "$bin"
    chmod +x "$bin"
fi
cat > "$app" <<D
[Desktop Entry]
Type=Application
Name=MicroBlood
Comment=Write Blood code and run it on your Pico
Exec="$py" "$here/launch.py"
Icon=$here/assets/icon.svg
Terminal=false
Categories=Development;IDE;
Keywords=blood;pico;xiao;editor;code;microcontroller;
StartupWMClass=microblood
D
echo "Done. Start MicroBlood from your app launcher."
