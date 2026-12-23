#!/usr/bin/env bash
# Build Polymath, install it on a simulator or a connected iPhone, launch it, and delete the build. The app stays
# installed; no build products stay on disk.
#
#   scripts/ios-run.sh                                  normal launch (onboarding on first run)
#   scripts/ios-run.sh --in-memory-store --skip-onboarding --seed-due-reviews   a demo state
#   DEVICE=00008150-000828422183C01C scripts/ios-run.sh  on a connected iPhone (UDID from `xcrun devicectl list devices`)
#
# Launch arguments are passed to the app. SIM picks the simulator (default "iPhone 17"). A device needs Developer
# Mode on; the first device build registers the iPhone with the team and creates the provisioning profile.
set -euo pipefail
cd "$(dirname "$0")/../ios"
work="$(mktemp -d "${TMPDIR:-/tmp}/polymath-build.XXXXXX")"
trap 'rm -rf "$work"' EXIT
bundle=com.corplynx.polymath

if [ -n "${DEVICE:-}" ]; then
  xcodebuild build -project Polymath.xcodeproj -scheme Polymath -destination "id=$DEVICE" \
    -derivedDataPath "$work/DerivedData" -allowProvisioningUpdates -allowProvisioningDeviceRegistration -quiet
  xcrun devicectl device install app --device "$DEVICE" \
    "$work/DerivedData/Build/Products/Debug-iphoneos/Polymath.app" >/dev/null
  xcrun devicectl device process launch --device "$DEVICE" --terminate-existing "$bundle" "$@" >/dev/null
  echo "Polymath is running on the iPhone. The build was deleted; the app stays installed."
  exit 0
fi

SIM="${SIM:-iPhone 17}"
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
xcrun simctl terminate "$udid" "$bundle" 2>/dev/null || true
xcrun simctl launch "$udid" "$bundle" "$@" >/dev/null
echo "Polymath is running on $SIM. The build was deleted; the app stays installed on the simulator."
