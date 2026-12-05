#!/bin/bash
# Builds dist/FreeShape-<version>-x86_64.flatpak from a FreeShape AppImage (the release's, or one you built with
# packaging/linux/build_appimage.sh):
#   bash packaging/flatpak/build_flatpak.sh dist/FreeShape-<version>-x86_64.AppImage
# Needs flatpak-builder (or the org.flatpak.Builder Flatpak) and the org.freedesktop.Sdk//25.08 SDK:
#   flatpak install --user flathub org.flatpak.Builder org.freedesktop.Sdk//25.08
# Install the result with  flatpak install --user dist/FreeShape-<version>-x86_64.flatpak
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APPIMAGE="$(readlink -f "${1:?give the path to a FreeShape AppImage}")"
ID=io.github.richiewillmott.FreeShape
cd "$ROOT"
VER="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' freeshape/__init__.py)"
OUT="dist/FreeShape-$VER-x86_64.flatpak"

mkdir -p build/flatpak-src dist
cp -f "$APPIMAGE" build/flatpak-src/FreeShape.AppImage

new_enough() {   # flatpak-builder 1.4 or later: older ones run appstream-compose, which the 25.08 SDK no longer has
    local v
    # (it says "flatpak-builder 1.2.2" or "flatpak-builder-1.4.8", depending on the build: take the number)
    v="$(flatpak-builder --version 2>/dev/null | grep -oE '[0-9]+(\.[0-9]+)+' | head -1)"
    [ -n "$v" ] && [ "$(printf '%s\n1.4\n' "$v" | sort -V | head -1)" = "1.4" ]
}
if command -v flatpak-builder >/dev/null && new_enough; then
    BUILDER=(flatpak-builder)
else
    # (in its sandbox, "user" Flatpaks would be looked for in its own data folder: point it at yours)
    BUILDER=(flatpak run --env=FLATPAK_USER_DIR="$HOME/.local/share/flatpak" --command=flatpak-builder
             org.flatpak.Builder)
fi
echo "[FreeShape] Building the Flatpak..."
"${BUILDER[@]}" --user --force-clean --disable-rofiles-fuse --repo=build/flatpak-repo \
    --state-dir=build/flatpak-state build/flatpak-app "packaging/flatpak/$ID.yml"
echo "[FreeShape] Making $OUT..."
flatpak build-bundle --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
    build/flatpak-repo "$OUT" "$ID"
echo "[FreeShape] Done: $OUT"
