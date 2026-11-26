#!/bin/sh
# Install FinnReader for the current user (no root needed):
#   the app in ~/.local/share/finnreader, the commands finnreader and finnreader-cli in ~/.local/bin,
#   and an entry in the applications menu that can open PDFs.
# ./install.sh --uninstall removes all of it (your vocabulary and settings are kept).
set -e
here=$(cd "$(dirname "$0")" && pwd)
data="${XDG_DATA_HOME:-$HOME/.local/share}"
dest="$data/finnreader"
bin="$HOME/.local/bin"
entry="$data/applications/finnreader.desktop"

rm -rf "$dest" "$bin/finnreader" "$bin/finnreader-cli" "$entry"
if [ "$1" = "--uninstall" ]; then
    echo "FinnReader removed."
    exit 0
fi

mkdir -p "$dest" "$bin" "$(dirname "$entry")"
cp -R "$here/finnreader/." "$dest/"
ln -s "$dest/finnreader" "$bin/finnreader"
ln -s "$dest/finnreader-cli" "$bin/finnreader-cli"
sed "s|@DEST@|$dest|g" "$here/finnreader.desktop" > "$entry"
update-desktop-database "$(dirname "$entry")" 2>/dev/null || true

echo "FinnReader installed: find it in your applications menu, or run 'finnreader book.pdf'."
case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "To run it from a terminal, add $bin to your PATH." ;;
esac
