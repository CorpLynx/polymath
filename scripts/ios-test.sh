#!/usr/bin/env bash
# Build and test the iOS side without keeping build products. Everything (DerivedData, SwiftPM's .build, result
# bundles) goes into one temporary folder that is deleted when the script exits, pass or fail.
#
#   scripts/ios-test.sh            package tests, renderer test, then app + UI tests on the simulator
#   scripts/ios-test.sh core       PolymathCore and PolymathData only (swift test)
#   scripts/ios-test.sh renderer   lesson renderer only (node)
#   scripts/ios-test.sh app [xcodebuild args...]   app and UI tests, e.g. -only-testing:PolymathUITests/StudyFlowUITests
#
# Set KEEP_RESULTS=1 to keep the .xcresult bundle (for screenshots); it's printed at the end and is yours to delete.
set -euo pipefail
cd "$(dirname "$0")/../ios"
what="${1:-all}"
[ $# -gt 0 ] && shift
work="$(mktemp -d "${TMPDIR:-/tmp}/polymath-build.XXXXXX")"
cleanup() { rm -rf "$work"; rm -rf PolymathCore/.build; }
trap cleanup EXIT
DEST="${DEST:-platform=iOS Simulator,name=iPhone 17}"

core() {
  (cd PolymathCore && swift test --scratch-path "$work/spm")
}

renderer() {
  node LessonRendererTests/render.test.js
}

app() {
  local result="$work/Tests.xcresult" status=0
  xcodebuild test -project Polymath.xcodeproj -scheme Polymath -destination "$DEST" \
    -derivedDataPath "$work/DerivedData" -resultBundlePath "$result" "$@" > "$work/xcodebuild.log" 2>&1 || status=$?
  grep -E "Test Case .*(passed|failed)|: error:|\*\* TEST" "$work/xcodebuild.log" || tail -20 "$work/xcodebuild.log"
  if [ "${KEEP_RESULTS:-0}" = 1 ] && [ -d "$result" ]; then
    local kept="${TMPDIR:-/tmp}/polymath-results-$(date +%s).xcresult"
    mv "$result" "$kept"
    echo "kept $kept"
  fi
  return "$status"
}

case "$what" in
  core) core ;;
  renderer) renderer ;;
  app) app "$@" ;;
  all) core && renderer && app "$@" ;;
  *) echo "usage: $0 [all|core|renderer|app] [xcodebuild args...]" >&2; exit 2 ;;
esac
