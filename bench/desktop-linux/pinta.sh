#!/usr/bin/env bash
# Ubuntu 24.04 has the required GTK libraries but no Pinta installation candidate.
# Package the last upstream series that supports this image's GTK and libadwaita.
set -euo pipefail
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "${RUNNER_OS:-}" = Linux
stage=$(mktemp -d -p "$RUNNER_TEMP")
dest="$PWD/bench/desktop-linux/optional"
cd "$stage"
curl --fail --location --max-time 75 --proto '=https' --proto-redir '=https' \
  https://github.com/PintaProject/Pinta/releases/download/3.0.5/pinta-3.0.5.tar.gz -o source.tgz
echo 'b463311362f4ab5f1e08343eb3ed43943fe8795378a82d2c113ae4d252d98c10  source.tgz' | sha256sum -c -
tar -xzf source.tgz
cd pinta-3.0.5
pkg="$stage/app"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
dotnet publish Pinta/Pinta.csproj -c Release --self-contained -r linux-x64 -o "$pkg/opt/pinta"
test -x "$pkg/opt/pinta/Pinta"
mkdir -p "$pkg/DEBIAN" "$pkg/usr/share/applications" "$pkg/usr/bin"
ln -s /opt/pinta/Pinta "$pkg/usr/bin/pinta"
sed 's/^_//' xdg/pinta.desktop.in > "$pkg/usr/share/applications/pinta.desktop"
cat > "$pkg/DEBIAN/control" <<'CONTROL'
Package: pinta
Architecture: amd64
Version: 3.0.5
Maintainer: Hush guest <guest@example.invalid>
Description: Pinta for an offline desktop trial
CONTROL
dpkg-deb --build --root-owner-group -Znone "$pkg" "$stage/pinta.deb"
mv "$stage/pinta.deb" "$dest/"
