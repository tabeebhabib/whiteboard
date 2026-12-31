#!/bin/bash
# Builds Whiteboard.app in the folder above this one.
#   build.sh           uses the Python already on this Mac
#   build.sh --packed  includes everything it needs (requires: pip install pyinstaller)
set -e
cd "$(dirname "$0")"; T=$(mktemp -d); A=../Whiteboard.app
rm -rf "$A"; mkdir -p "$A/Contents/MacOS" "$A/Contents/Resources" "$T/i.iconset"
swiftc -O -target "$(uname -m)-apple-macos12.0" main.swift -o "$A/Contents/MacOS/Whiteboard"
swift icon.swift "$T/i.iconset"; iconutil -c icns "$T/i.iconset" -o "$A/Contents/Resources/icon.icns"
if [ "$1" = --packed ]; then
  python3 -m PyInstaller --noconfirm --clean --onedir --name whiteboard-server --add-data "$PWD/../index.html:." --distpath "$T/dist" --workpath "$T/work" --specpath "$T" ../wifi.py
  ditto "$T/dist/whiteboard-server" "$A/Contents/Resources/server"
else
  cp ../wifi.py ../index.html "$A/Contents/Resources/"
fi
cat > "$A/Contents/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Whiteboard</string><key>CFBundleDisplayName</key><string>Whiteboard</string>
<key>CFBundleIdentifier</key><string>local.whiteboard.wifi</string><key>CFBundleExecutable</key><string>Whiteboard</string>
<key>CFBundleIconFile</key><string>icon</string><key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>${VERSION:-1.0.0}</string><key>CFBundleVersion</key><string>1</string>
<key>LSMinimumSystemVersion</key><string>12.0</string><key>NSHighResolutionCapable</key><true/>
<key>NSLocalNetworkUsageDescription</key><string>Whiteboard links this Mac with your phone over your Wi-Fi.</string>
</dict></plist>
P
codesign --force --deep --sign - "$A"; codesign --verify --deep "$A"; rm -rf "$T"
