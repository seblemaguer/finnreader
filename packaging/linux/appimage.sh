#!/bin/sh
# Make FinnReader-linux-x86_64.AppImage from the PyInstaller build in dist/finnreader: one file that runs
# where it is, nothing installed. Usage: packaging/linux/appimage.sh PATH/TO/appimagetool
set -e
root=$(cd "$(dirname "$0")/../.." && pwd)
app="$root/build/FinnReader.AppDir"
rm -rf "$app"
mkdir -p "$app"
cp -R "$root/dist/finnreader" "$app/finnreader"
cp "$root/finnreader/qml/icons/app.png" "$app/finnreader.png"
sed 's|^Exec=.*|Exec=finnreader %f|; s|^Icon=.*|Icon=finnreader|' "$root/packaging/linux/finnreader.desktop" > "$app/finnreader.desktop"
cat > "$app/AppRun" <<'RUN'
#!/bin/sh
# finnreader also runs the commands: FinnReader.AppImage export book.pdf
exec "$(dirname "$(readlink -f "$0")")/finnreader/finnreader" "$@"
RUN
chmod +x "$app/AppRun"
[ -n "$1" ] || { echo "AppDir ready: $app (give appimagetool to make the AppImage)"; exit 0; }
# APPIMAGE_EXTRACT_AND_RUN: appimagetool is an AppImage itself, and build machines often have no FUSE
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$1" --no-appstream "$app" "$root/FinnReader-linux-x86_64.AppImage"
