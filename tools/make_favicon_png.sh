#!/bin/sh
# Make the PNG favicons from console/favicon.svg (Safari ignores the SVG file:
# it looks for apple-touch-icon.png and a PNG icon) and copy all three to web/.
# Needs rsvg-convert (librsvg: apt install librsvg2-bin, apk add rsvg-convert,
# brew install librsvg). Run from the repository root after changing the SVG.
set -eu
svg=console/favicon.svg
rsvg-convert -w 180 -h 180 "$svg" -o console/apple-touch-icon.png
rsvg-convert -w 32 -h 32 "$svg" -o console/favicon-32.png
cp "$svg" console/apple-touch-icon.png console/favicon-32.png web/
echo "made console/apple-touch-icon.png, console/favicon-32.png; copied to web/"
