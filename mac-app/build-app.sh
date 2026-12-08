#!/usr/bin/env bash
# Builds Claudeterm.app (native window + built-in terminal) and installs it into Applications.
#   EDITION=stable|cloud-preview  which edition to build (default: the one in claudeterm/edition.py)
#   SKIP_TUI=1                    don't (re)install the claudeterm TUI first
#   NO_INSTALL=1                  only build mac-app/build/Claudeterm.app; don't copy it to Applications
#   NO_OPEN=1                     don't open the app when done
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
APP_NAME="Claudeterm"
OUT="$HERE/build/$APP_NAME.app"

if ! command -v swift >/dev/null; then
  echo "Swift not found. Install Apple's command line tools first:  xcode-select --install" >&2
  exit 1
fi

EDITION="${EDITION:-$(sed -n 's/^EDITION = "\(.*\)"/\1/p' "$ROOT/claudeterm/edition.py")}"
SWIFT_FLAGS=()
[ "$EDITION" = "stable" ] && SWIFT_FLAGS=(-Xswiftc -DSTABLE)
echo "✻ Building the ${EDITION:-cloud-preview} edition"

if [ "${SKIP_TUI:-}" = "1" ]; then
  echo "✻ 1/4 Skipping the TUI install"
else
  echo "✻ 1/4 Installing the claudeterm TUI…"
  "$ROOT/install.sh"
fi

echo "✻ 2/4 Compiling the app (first build downloads SwiftTerm, ~1 min)…"
cd "$HERE"
swift build -c release --product ClaudetermApp ${SWIFT_FLAGS[@]+"${SWIFT_FLAGS[@]}"}
BIN="$(swift build -c release --product ClaudetermApp ${SWIFT_FLAGS[@]+"${SWIFT_FLAGS[@]}"} --show-bin-path)/ClaudetermApp"

echo "✻ 3/4 Assembling $APP_NAME.app…"
rm -rf "$OUT"
mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
cp "$BIN" "$OUT/Contents/MacOS/$APP_NAME"
cp "$HERE/Resources/AppIcon.icns" "$OUT/Contents/Resources/AppIcon.icns"
VERSION="$(grep -m1 '^version' "$ROOT/pyproject.toml" | sed 's/.*"\(.*\)"/\1/')"
cat > "$OUT/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>claudeterm</string>
  <key>CFBundleDisplayName</key><string>claudeterm</string>
  <key>CFBundleExecutable</key><string>$APP_NAME</string>
  <key>CFBundleIdentifier</key><string>local.claudeterm.app</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.developer-tools</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSSupportsAutomaticGraphicsSwitching</key><true/>
  <key>CFBundleURLTypes</key>
  <array>
    <dict>
      <key>CFBundleURLName</key><string>local.claudeterm.app</string>
      <key>CFBundleURLSchemes</key><array><string>claudeterm</string></array>
    </dict>
  </array>
  <key>CFBundleDocumentTypes</key>
  <array>
    <dict>
      <key>CFBundleTypeName</key><string>Folder</string>
      <key>CFBundleTypeRole</key><string>Viewer</string>
      <key>LSHandlerRank</key><string>Alternate</string>
      <key>LSItemContentTypes</key><array><string>public.folder</string></array>
    </dict>
  </array>
</dict>
</plist>
PLIST
codesign --force --deep --sign - "$OUT" >/dev/null 2>&1 || echo "  (ad-hoc signing skipped)"

if [ "${NO_INSTALL:-}" = "1" ]; then
  echo "✻ Built $OUT (not installed)"
  exit 0
fi

echo "✻ 4/4 Installing…"
DEST="/Applications"
[ -w "$DEST" ] || DEST="$HOME/Applications"
mkdir -p "$DEST"
rm -rf "$DEST/$APP_NAME.app"
cp -R "$OUT" "$DEST/"
touch "$DEST/$APP_NAME.app"
echo "✻ Done: $DEST/$APP_NAME.app  (drag it to your Dock; drop a folder on it to open there)"
[ "${NO_OPEN:-}" = "1" ] || open "$DEST/$APP_NAME.app"
