#!/bin/sh
# The `addon` service of docker-compose.yml: build the Blender extension (the add-on) from
# blender/ with Blender itself, then install it in a headless Blender and use its operators
# (dev/addon.py). The zip and the results go to ./out/addon/ (install the zip in a desktop
# Blender: Edit > Preferences > Get Extensions > Install from Disk).
set -eu
out="${OUT_DIR:-/out}/addon"
run="$out/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$run"
blender="${BLENDER_BIN:-blender}"
"$blender" --background --factory-startup --command extension build \
    --source-dir /src/blender --output-dir "$out"
zip="$(ls -t "$out"/ai_glade_house-*.zip | head -1)"
"$blender" --background --factory-startup --command extension validate "$zip"
"$blender" --background --factory-startup --python /src/dev/addon.py -- "$zip" "$run" 2>&1 \
    | tee "$run/addon.log" | grep -E '^\[addon\]|Error|error' || true
grep -q '^\[addon\] OK$' "$run/addon.log"
echo "add-on: $zip"
echo "results: $run"
