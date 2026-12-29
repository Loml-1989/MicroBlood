#!/bin/sh
# Linux: adds MicroBlood to your app launcher and the command `microblood`. Undo with: ./install.sh remove
set -e
here=$(cd "$(dirname "$0")" && pwd)
bin="$HOME/.local/bin/microblood"
app="${XDG_DATA_HOME:-$HOME/.local/share}/applications/microblood.desktop"
if [ "$1" = remove ]; then
    rm -f "$bin" "$app"
    echo "Removed. Your programs in $here/programs are still there."
    exit
fi
python3 -c 'import serial, PySide6' 2>/dev/null || echo "Still needed: pyserial and PySide6 (see step 1 in README.md)"
mkdir -p "$(dirname "$bin")" "$(dirname "$app")"
printf '#!/bin/sh\nexec python3 "%s/editor.py" "$@"\n' "$here" > "$bin"
chmod +x "$bin"
cat > "$app" <<D
[Desktop Entry]
Type=Application
Name=MicroBlood
Comment=Write Blood code and run it on your Pico
Exec="$bin"
Icon=$here/assets/icon.svg
Terminal=false
Categories=Development;IDE;
Keywords=blood;pico;xiao;editor;code;microcontroller;
StartupWMClass=microblood
D
echo "Done. Start MicroBlood from your app launcher."
