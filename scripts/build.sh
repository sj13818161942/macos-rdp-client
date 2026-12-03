#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$ROOT/build"
PREFIX="$WORK/deps"
# Bump by 0.1 for each subsequent release.
APP_VERSION="2.0"
export MACOSX_DEPLOYMENT_TARGET=10.15
mkdir -p "$WORK" "$PREFIX" "$ROOT/dist"
cd "$WORK"
# Compile OpenSSL for Catalina instead of relying on the runner's newer binaries.
curl -fsSL https://github.com/openssl/openssl/releases/download/openssl-3.5.4/openssl-3.5.4.tar.gz -o openssl.tar.gz
tar -xzf openssl.tar.gz
cd openssl-3.5.4
./Configure darwin64-x86_64-cc no-shared no-module no-tests --prefix="$PREFIX"
make -j3
make install_sw
cat > "$WORK/check-legacy.c" <<'EOF'
#include <openssl/provider.h>
#include <openssl/evp.h>
int main(void) {
  OSSL_PROVIDER *def = OSSL_PROVIDER_load(NULL, "default");
  OSSL_PROVIDER *legacy = OSSL_PROVIDER_load(NULL, "legacy");
  EVP_MD *md4 = EVP_MD_fetch(NULL, "MD4", NULL);
  EVP_CIPHER *rc4 = EVP_CIPHER_fetch(NULL, "RC4", NULL);
  int ok = def && legacy && md4 && rc4;
  EVP_MD_free(md4);
  EVP_CIPHER_free(rc4);
  OSSL_PROVIDER_unload(legacy);
  OSSL_PROVIDER_unload(def);
  return ok ? 0 : 1;
}
EOF
cc -mmacosx-version-min=10.15 -I"$PREFIX/include" "$WORK/check-legacy.c" "$PREFIX/lib/libcrypto.a" -o "$WORK/check-legacy"
"$WORK/check-legacy"
cd "$WORK"
git clone --depth 1 --branch 3.33.1 https://github.com/FreeRDP/FreeRDP.git freerdp
python3 "$ROOT/scripts/patch_drive_zone.py" "$WORK/freerdp"
# Debug build: reveal only the password field in FreeRDP's login dialog.
python3 - "$WORK/freerdp/client/Mac" <<'PY'
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

root = Path(sys.argv[1])
files = list(root.rglob('PasswordDialog.xib'))
assert len(files) == 1, 'Expected one PasswordDialog.xib'
path = files[0]
tree = ET.parse(path)
outlets = [e for e in tree.iter('outlet') if e.get('property') == 'passwordText']
assert len(outlets) == 1, 'Password field outlet not found'
fields = [e for e in tree.iter() if e.get('id') == outlets[0].get('destination')]
assert len(fields) == 1 and fields[0].tag == 'secureTextField', 'Unexpected password field'
field = fields[0]
field.tag = 'textField'
cells = list(field.iter('secureTextFieldCell'))
assert len(cells) == 1, 'Unexpected password cell'
cells[0].tag = 'textFieldCell'
for child in list(cells[0]):
    if child.tag == 'allowedInputSourceLocales':
        cells[0].remove(child)
tree.write(path, encoding='UTF-8', xml_declaration=True)
source = root / 'PasswordDialog.m'
text = source.read_text()
old = 'Authenticate to %@'
assert text.count(old) == 1
source.write_text(text.replace(old, 'Authenticate to %@ (debug: password visible)'))

# The legacy Mac client implements smart-sizing drawing and mouse mapping, but
# does not update its client dimensions when the user resizes the window.
delegate = root / 'cli' / 'AppDelegate.m'
text = delegate.read_text()
anchor = '\tmfc->view = (void *)mrdpView;'
assert text.count(anchor) == 1
text = text.replace(anchor, anchor + '''
	/* Keep the display window fixed; smart sizing fits it on small screens. */
	[window setStyleMask:([window styleMask] & ~NSWindowStyleMaskResizable)];
	[[NSNotificationCenter defaultCenter] addObserver:self
	                                         selector:@selector(rdpWindowDidResize:)
	                                             name:NSWindowDidResizeNotification
	                                           object:window];''')
anchor = '- (void)applicationWillBecomeActive:(NSNotification *)notification'
assert text.count(anchor) == 1
text = text.replace(anchor, '''- (void)rdpWindowDidResize:(NSNotification *)notification
{
	(void)notification;
	if (!context || !mrdpView || !mrdpView.is_connected)
		return;
	NSRect area = [[window contentView] bounds];
	if (area.size.width < 1 || area.size.height < 1)
		return;
	[mrdpView setFrame:area];
	[mrdpView setScrollOffset:0 y:0 w:(int)area.size.width h:(int)area.size.height];
	[mrdpView setNeedsDisplay:YES];
}

''' + anchor)
anchor = '\t[view setFrame:innerRect];'
assert text.count(anchor) == 1
text = text.replace(anchor, anchor + '''
	[view setAutoresizingMask:(NSViewWidthSizable | NSViewHeightSizable)];
	[[view window] setContentAspectRatio:innerRect.size];''')
anchor = '\t[[view window] setContentMaxSize:innerRect.size];'
assert text.count(anchor) == 1
text = text.replace(anchor, '\t[[view window] setContentMinSize:NSMakeSize(320, 240)];')
delegate.write_text(text)

# Keep mouse-move tracking valid after a window grows or shrinks.
view = root / 'MRDPView.m'
text = view.read_text()
anchor = 'NSTrackingActiveWhenFirstResponder'
assert text.count(anchor) == 2
text = text.replace(anchor, anchor + ' | NSTrackingInVisibleRect')
anchor = '\t\t[view setIs_connected:1];'
assert text.count(anchor) == 1
text = text.replace(anchor, anchor + '''
		dispatch_async(dispatch_get_main_queue(), ^{
			NSRect area = [[[view window] contentView] bounds];
			if (area.size.width >= 1 && area.size.height >= 1)
			{
				[view setFrame:area];
				[view setScrollOffset:0 y:0 w:(int)area.size.width h:(int)area.size.height];
				[view setNeedsDisplay:YES];
			}
		});''')
view.write_text(text)
PY
python3 "$ROOT/scripts/patch_dynamic.py" "$WORK/freerdp/client/Mac"
python3 "$ROOT/scripts/patch_keyboard.py" "$WORK/freerdp/client/Mac"
python3 "$ROOT/scripts/patch_sleep_reconnect.py" "$WORK/freerdp/client/Mac"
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
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Remote Desktop</string>
<key>CFBundleIdentifier</key><string>com.sj13818161942.remotedesktop</string>
<key>CFBundleExecutable</key><string>RemoteDesktop</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$APP_VERSION</string>
<key>CFBundleVersion</key><string>$APP_VERSION</string>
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
hdiutil create -volname "Remote Desktop" -srcfolder "$WORK/dmg" -ov -format UDZO "$ROOT/dist/RemoteDesktop-v${APP_VERSION}.dmg"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  printf 'version=%s\n' "$APP_VERSION" >> "$GITHUB_OUTPUT"
fi
