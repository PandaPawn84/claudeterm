#!/usr/bin/env bash
# Builds release files for both editions into dist/:
#   claudeterm-<version>-<edition>.zip                     source, ready for ./install.sh
#   Claudeterm-<version>-<edition>-macOS-<arch>.zip        the Mac app (needs the TUI installed too)
# Uses the last commit (git archive), so commit first. Nothing is installed on this Mac.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
VERSION="$(grep -m1 '^version' pyproject.toml | sed 's/.*"\(.*\)"/\1/')"
ARCH="$(uname -m)"
DIST="$ROOT/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
rm -rf "$DIST"
mkdir -p "$DIST"

for EDITION in stable cloud-preview; do
  NAME="claudeterm-$VERSION-$EDITION"
  TREE="$WORK/$NAME"
  echo "✻ $NAME"
  mkdir -p "$TREE"
  git archive HEAD | tar -x -C "$TREE"
  sed -i '' "s/^EDITION = \".*\"/EDITION = \"$EDITION\"/" "$TREE/claudeterm/edition.py"
  if [ "$EDITION" = "stable" ]; then
    rm -f "$TREE/claudeterm/cloud.py" "$TREE/claudeterm/cloud_app.py" "$TREE/claudeterm/windows.py"
  fi
  (cd "$WORK" && zip -qr "$DIST/$NAME.zip" "$NAME")

  # Reuse the SwiftTerm checkout so each build doesn't download it again.
  [ -d "$ROOT/mac-app/.build" ] && cp -R "$ROOT/mac-app/.build" "$TREE/mac-app/.build"
  (cd "$TREE/mac-app" && EDITION="$EDITION" SKIP_TUI=1 NO_INSTALL=1 NO_OPEN=1 ./build-app.sh >/dev/null)
  ditto -c -k --keepParent "$TREE/mac-app/build/Claudeterm.app" "$DIST/Claudeterm-$VERSION-$EDITION-macOS-$ARCH.zip"
done

(cd "$DIST" && shasum -a 256 *.zip > SHA256SUMS.txt)
ls -lh "$DIST"
