#!/usr/bin/env bash
# Build Polymath, install it on a simulator, launch it, and delete the build. The app stays installed on the
# simulator; no build products stay on disk.
#
#   scripts/ios-run.sh                                  normal launch (onboarding on first run)
#   scripts/ios-run.sh --in-memory-store --skip-onboarding --seed-due-reviews   a demo state
#
# Launch arguments are passed to the app. SIM picks the device (default "iPhone 17").
set -euo pipefail
cd "$(dirname "$0")/../ios"
SIM="${SIM:-iPhone 17}"
work="$(mktemp -d "${TMPDIR:-/tmp}/polymath-build.XXXXXX")"
trap 'rm -rf "$work"' EXIT

udid="$(xcrun simctl list devices available -j | /usr/bin/python3 -S -c "
import json, sys
name = sys.argv[1]
for runtime, devices in json.load(sys.stdin)['devices'].items():
    for d in devices:
        if d['name'] == name and d['isAvailable']:
            print(d['udid']); sys.exit()
sys.exit('no available simulator named ' + name)" "$SIM")"

xcodebuild build -project Polymath.xcodeproj -scheme Polymath -destination "id=$udid" \
  -derivedDataPath "$work/DerivedData" -quiet
xcrun simctl boot "$udid" 2>/dev/null || true
# Xcode 26 and earlier ship Simulator.app; Xcode 27 shows simulators in DeviceHub.
xcode="$(xcode-select -p)/../.."
for viewer in "$xcode/Contents/Developer/Applications/Simulator.app" "$xcode/Contents/Applications/DeviceHub.app"; do
  if [ -d "$viewer" ]; then open "$viewer"; break; fi
done
xcrun simctl bootstatus "$udid" -b >/dev/null
xcrun simctl install "$udid" "$work/DerivedData/Build/Products/Debug-iphonesimulator/Polymath.app"
xcrun simctl terminate "$udid" com.corplynx.polymath 2>/dev/null || true
xcrun simctl launch "$udid" com.corplynx.polymath "$@" >/dev/null
echo "Polymath is running on $SIM. The build was deleted; the app stays installed on the simulator."
