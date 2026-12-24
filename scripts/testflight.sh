#!/usr/bin/env bash
# Archive Polymath (Release), upload it to App Store Connect for TestFlight, and delete the archive. Nothing stays
# on disk. Signs with the Apple account signed in to Xcode (automatic signing, team LXU355Z8Z9).
#
#   scripts/testflight.sh
#
# The build number is the commit count, so every upload from a new commit is higher than the last. Upload from a
# committed tree: uncommitted changes would ship under a build number that doesn't match a commit.
# Needs the app record for com.corplynx.polymath in App Store Connect. After the upload, App Store Connect takes
# 5-30 minutes to process the build before it shows up in TestFlight.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -n "$(git status --porcelain -- ios)" ] && [ -z "${ALLOW_DIRTY:-}" ]; then
  echo "ios/ has uncommitted changes; commit them first (or ALLOW_DIRTY=1)." >&2
  exit 1
fi
build="$(git rev-list --count HEAD)"
work="$(mktemp -d "${TMPDIR:-/tmp}/polymath-testflight.XXXXXX")"
trap 'rm -rf "$work"' EXIT
cd ios
echo "Archiving build $build..."
xcodebuild archive -project Polymath.xcodeproj -scheme Polymath -configuration Release \
  -destination 'generic/platform=iOS' -archivePath "$work/Polymath.xcarchive" \
  -derivedDataPath "$work/DerivedData" -allowProvisioningUpdates \
  CURRENT_PROJECT_VERSION="$build" -quiet
cat > "$work/ExportOptions.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>method</key><string>app-store-connect</string>
  <key>destination</key><string>upload</string>
  <key>teamID</key><string>LXU355Z8Z9</string>
  <key>signingStyle</key><string>automatic</string>
  <key>uploadSymbols</key><true/>
  <key>manageAppVersionAndBuildNumber</key><false/>
  <key>testFlightInternalTestingOnly</key><true/>
</dict>
</plist>
PLIST
echo "Uploading..."
xcodebuild -exportArchive -archivePath "$work/Polymath.xcarchive" -exportOptionsPlist "$work/ExportOptions.plist" \
  -exportPath "$work/export" -allowProvisioningUpdates
echo "Uploaded build $build. It appears in App Store Connect → TestFlight once processing finishes."
