#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$ROOT/build"
PREFIX="$WORK/deps"
export MACOSX_DEPLOYMENT_TARGET=10.15
mkdir -p "$WORK" "$PREFIX" "$ROOT/dist"
cd "$WORK"
# Compile OpenSSL for Catalina instead of relying on the runner's newer binaries.
curl -fsSL https://github.com/openssl/openssl/releases/download/openssl-3.5.4/openssl-3.5.4.tar.gz -o openssl.tar.gz
tar -xzf openssl.tar.gz
cd openssl-3.5.4
./Configure darwin64-x86_64-cc no-shared no-tests --prefix="$PREFIX"
make -j3
make install_sw
cd "$WORK"
git clone --depth 1 --branch 3.33.1 https://github.com/FreeRDP/FreeRDP.git freerdp
cmake -S freerdp -B freerdp-build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=10.15 -DCMAKE_OSX_ARCHITECTURES=x86_64 \
  -DCMAKE_INSTALL_PREFIX="$WORK/install" -DBUILD_SHARED_LIBS=OFF \
  -DOPENSSL_ROOT_DIR="$PREFIX" -DOPENSSL_USE_STATIC_LIBS=TRUE \
  -DWITH_CLIENT_MAC=ON -DWITH_X11=OFF -DWITH_SERVER=OFF \
  -DWITH_CLIENT_SDL2=OFF -DWITH_CLIENT_SDL3=OFF -DWITH_FFMPEG=OFF -DWITH_SWSCALE=OFF -DWITH_OPUS=OFF -DCHANNEL_URBDRC=OFF -DWITH_JSON_DISABLED=ON -DWITH_CLIPRDR_FILE_APPLE=OFF \
  -DWITH_CUPS=OFF -DWITH_PCSC=OFF -DWITH_PULSE=OFF -DWITH_MANPAGES=OFF \
  -DWITH_JPEG=OFF -DWITH_CAIRO=OFF -DWITH_WEBVIEW=OFF -DBUILD_TESTING=OFF
cmake --build freerdp-build --parallel 3
cmake --install freerdp-build
APP="$WORK/RemoteDesktop.app"
INNER="$APP/Contents/Resources/MacFreeRDP.app/Contents"
mkdir -p "$APP/Contents/MacOS" "$INNER/MacOS" "$INNER/Resources/en.lproj"
cp "$WORK/install/bin/MacFreeRDP" "$INNER/MacOS/MacFreeRDP"
cp "$WORK/install/Info.plist" "$INNER/Info.plist"
cp -R "$WORK/install/share/"*.nib "$INNER/Resources/"
cp "$WORK/install/share/FreeRDP.icns" "$INNER/Resources/"
cp "$WORK/install/share/"*.strings "$INNER/Resources/en.lproj/"
swiftc -target x86_64-apple-macosx10.15 "$ROOT/Sources/main.swift" -o "$APP/Contents/MacOS/RemoteDesktop"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Remote Desktop</string>
<key>CFBundleIdentifier</key><string>com.sj13818161942.remotedesktop</string>
<key>CFBundleExecutable</key><string>RemoteDesktop</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.1.0</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSMinimumSystemVersion</key><string>10.15</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
# Reject binaries linked to runner-only package manager libraries.
for binary in "$APP/Contents/MacOS/RemoteDesktop" "$INNER/MacOS/MacFreeRDP"; do
  otool -L "$binary"
  if otool -L "$binary" | grep -E '/(opt/homebrew|usr/local|opt/local)/'; then
    echo "Unexpected dependency on a build-machine library" >&2; exit 1
  fi
done
cp "$WORK/freerdp/LICENSE" "$APP/Contents/Resources/FreeRDP-LICENSE.txt"
cp "$WORK/openssl-3.5.4/LICENSE.txt" "$APP/Contents/Resources/OpenSSL-LICENSE.txt"
codesign --force --deep --sign - "$APP"
mkdir -p "$WORK/dmg"
cp -R "$APP" "$WORK/dmg/"
ln -s /Applications "$WORK/dmg/Applications"
hdiutil create -volname "Remote Desktop" -srcfolder "$WORK/dmg" -ov -format UDZO "$ROOT/dist/RemoteDesktop.dmg"
