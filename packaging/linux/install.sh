#!/bin/sh
# Instala o Snapdesk na pasta do usuário e cria o atalho no menu de aplicativos.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/snapdesk"
mkdir -p "$DEST" "$HOME/.local/share/applications"
cp -R "$DIR"/. "$DEST"/
cat > "$HOME/.local/share/applications/snapdesk.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Snapdesk
Comment=Salve e restaure o layout das suas janelas
Exec=$DEST/snapdesk
Icon=$DEST/snapdesk.png
Categories=Utility;
DESKTOP
echo "Snapdesk instalado! Procure por 'Snapdesk' no menu de aplicativos."
