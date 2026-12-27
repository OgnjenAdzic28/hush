#!/bin/sh
# Installs Hush from the latest GitHub release, then runs `hush setup`:
#
#   curl -fsSL https://raw.githubusercontent.com/OgnjenAdzic28/hush/main/install.sh | sh
#
# On a Mac, pipe into `sh -s -- --voice` to also install Hush Voice.
# HUSH_INSTALL_DIR picks the folder (default ~/.local/bin). HUSH_DOWNLOAD_URL
# points at another build (hush-macos.tar.gz, hush-voice-macos.tar.gz with
# --voice, or either Linux archive), with its .sha256 next to it.
set -eu

repo="OgnjenAdzic28/hush"
dir="${HUSH_INSTALL_DIR:-$HOME/.local/bin}"

fail() {
	echo "hush install: $1" >&2
	exit 1
}

voice=no
case "$#:${1:-}" in
0:) ;;
1:--voice) voice=yes ;;
*) fail "usage: sh install.sh [--voice]" ;;
esac

os="$(uname -s)"
case "$os" in
Darwin)
	major="$(sw_vers -productVersion | cut -d. -f1)"
	[ "$major" -ge 15 ] || fail "Hush needs macOS 15 or later (this Mac has $(sw_vers -productVersion))"
	build="hush-macos"
	if [ "$voice" = yes ]; then
		build="hush-voice-macos"
		app="$HOME/Applications/Hush Voice.app"
		if [ -e "$app" ] || [ -L "$app" ]; then
			fail "Quit Hush Voice and move $app aside before installing again."
		fi
	fi
	;;
Linux)
	[ "$voice" = no ] || fail "Hush Voice needs macOS 15 or later. Run without --voice to install Hush on Linux."
	case "$(uname -m)" in
	x86_64 | amd64) build="hush-linux-x86_64" ;;
	aarch64 | arm64) build="hush-linux-aarch64" ;;
	*) fail "there's no Hush build for $(uname -m) Linux yet" ;;
	esac
	;;
*) fail "Hush runs on macOS and Linux for now. Windows is next: https://github.com/$repo/issues/133" ;;
esac
url="${HUSH_DOWNLOAD_URL:-https://github.com/$repo/releases/latest/download/$build.tar.gz}"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

fetch() {
	case "$1" in
	file://*) cp "${1#file://}" "$2" ;;
	*) curl -fsSL "$1" -o "$2" ;;
	esac
}

verify() {
	if command -v sha256sum >/dev/null 2>&1; then
		actual="$(sha256sum "$1" | cut -d' ' -f1)"
	else
		actual="$(shasum -a 256 "$1" | cut -d' ' -f1)"
	fi
	[ "$2" = "$actual" ] || fail "the download doesn't match its checksum; try again"
}

echo "Downloading Hush..."
fetch "$url" "$tmp/hush.tar.gz" || fail "couldn't download $url"
fetch "$url.sha256" "$tmp/hush.sha256" || fail "couldn't download $url.sha256"
expected="$(cut -d' ' -f1 <"$tmp/hush.sha256")"
verify "$tmp/hush.tar.gz" "$expected"
tar -xzf "$tmp/hush.tar.gz" -C "$tmp"

# The app remembers its install-time PATH. Keep a private copy of uv when
# needed, so that path never includes a temporary directory.
install_voice() (
	[ -x "$tmp/hush-voice/install" ] || fail "expected the Hush Voice archive"
	if ! command -v uv >/dev/null 2>&1; then
		case "$(uname -m)" in
		arm64) arch=aarch64; digest=9f29a3f22aff771cb5695eb5e3f77e359177e6d09ea0278b0aa3928ec6b63fb1 ;;
		x86_64) arch=x86_64; digest=07fdb9ee2c47f75a690aa112499a47795d16f4d4c6003e1fb039d129a7f75f45 ;;
		*) fail "install uv first, then try again" ;;
		esac
		echo "Downloading uv for Hush Voice..."
		package="uv-$arch-apple-darwin"
		fetch "https://github.com/astral-sh/uv/releases/download/0.14.0/$package.tar.gz" "$tmp/uv.tar.gz" || fail "couldn't download uv"
		verify "$tmp/uv.tar.gz" "$digest"
		tar -xzf "$tmp/uv.tar.gz" -C "$tmp" "$package/uv"
		tools="$HOME/Library/Application Support/Hush Voice/tools"
		mkdir -p "$tools"
		install -m 755 "$tmp/$package/uv" "$tools/uv"
		PATH="$PATH:$tools"
	fi
	"$tmp/hush-voice/install"
)

binary="$tmp/hush"
if [ "$voice" = yes ]; then
	install_voice
	binary="$tmp/hush-voice/bin/hush"
fi

mkdir -p "$dir"
# Replace by renaming, so a Hush host still running the old file keeps it;
# the next command notices the new build and starts a fresh host.
install -m 755 "$binary" "$dir/.hush.new"
mv -f "$dir/.hush.new" "$dir/hush"
echo "Installed $("$dir/hush" --version) to $dir/hush"

# The native installer connects editors by absolute path. It must not edit
# shell startup files, install agent skills or request access for itself.
if [ "${HUSH_INSTALL_ONLY:-}" = 1 ]; then exit 0; fi

case ":$PATH:" in
*":$dir:"*) ;;
*)
	case "$dir" in
	"$HOME"/*) shown="\$HOME${dir#"$HOME"}" ;;
	*) shown="$dir" ;;
	esac
	line="export PATH=\"$shown:\$PATH\""
	case "${SHELL:-}" in
	*/zsh) rc="$HOME/.zshrc" ;;
	*/bash)
		# Terminals on macOS start login shells; on Linux they read .bashrc.
		if [ "$os" = Darwin ]; then rc="$HOME/.bash_profile"; else rc="$HOME/.bashrc"; fi
		;;
	*) rc="" ;;
	esac
	if [ -n "$rc" ]; then
		grep -qsF "$line" "$rc" || printf '\n# Hush\n%s\n' "$line" >>"$rc"
		echo "Added hush to your PATH in $rc. Open a new terminal, or run: $line"
	else
		echo "Add $dir to your PATH to run hush from anywhere."
	fi
	;;
esac

echo
"$dir/hush" setup || true
if [ "$voice" = yes ]; then
	echo "Open $app and choose the waveform in the menu bar to get started."
fi
