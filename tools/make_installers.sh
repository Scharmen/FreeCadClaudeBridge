#!/bin/sh
# Release downloads: one small installer file per system, in dist/. Runs on macOS (hdiutil).
# They hold no version: each one fetches the current version when it runs.
# The macOS launcher comes in a disk image because a browser download loses the executable bit.
set -e
cd "$(dirname "$0")/.."
mkdir -p dist
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cp "installer/Install FreeCAD Claude.command" "$tmp/"
chmod 755 "$tmp/Install FreeCAD Claude.command"
hdiutil create -quiet -ov -fs HFS+ -format UDZO -volname "FreeCAD Claude Installer" -srcfolder "$tmp" \
    dist/FreeCAD-Claude-Installer-macOS.dmg
cp "installer/Install FreeCAD Claude.cmd" dist/FreeCAD-Claude-Installer-Windows.cmd
cp install.sh dist/FreeCAD-Claude-Installer-Linux.sh
ls -l dist
