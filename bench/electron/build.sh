#!/bin/sh
# Builds HushWeb.app, the Electron fixture, into the folder given (default
# ~/.cache/hush-web) from Electron's release zip, downloaded once.
#
#   bench/electron/build.sh [folder]
set -eu
version=43.8.1
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-$HOME/.cache/hush-web}
app="$out/HushWeb.app"
[ -d "$app" ] && [ "$app" -nt "$here/main.js" ] && [ "$app" -nt "$here/index.html" ] && { echo "$app"; exit 0; }
mkdir -p "$out"
zip="$out/electron-v$version.zip"
cached=$(ls "$HOME"/Library/Caches/electron/*/electron-v$version-darwin-arm64.zip 2>/dev/null | head -1 || true)
if [ ! -f "$zip" ]; then
  if [ -n "$cached" ]; then cp "$cached" "$zip"; else
    curl -fsSL -o "$zip" "https://github.com/electron/electron/releases/download/v$version/electron-v$version-darwin-$(uname -m | sed 's/x86_64/x64/').zip"
  fi
fi
rm -rf "$app" "$out/Electron.app"
unzip -q -o "$zip" 'Electron.app/*' -d "$out"
mv "$out/Electron.app" "$app"
mkdir -p "$app/Contents/Resources/app"
cp "$here/package.json" "$here/main.js" "$here/index.html" "$app/Contents/Resources/app/"
/usr/libexec/PlistBuddy -c "Set :CFBundleName HushWeb" -c "Set :CFBundleDisplayName HushWeb" \
  -c "Set :CFBundleIdentifier dev.hush.web-fixture" "$app/Contents/Info.plist"
touch "$app"
echo "$app"
