#!/usr/bin/env bash
# CI: build once, run the app and UI tests, and run any that failed once more. GitHub's simulators are slow and
# flaky, and xcodebuild's own -retry-tests-on-failure doesn't retry on the Xcode 27.1 image.
set -euo pipefail
cd "$(dirname "$0")/../ios"
work="${RUNNER_TEMP:-$(mktemp -d)}/polymath-tests"
rm -rf "$work"
DEST="${DEST:-platform=iOS Simulator,name=iPhone 17}"
common=(-project Polymath.xcodeproj -scheme Polymath -destination "$DEST" -derivedDataPath "$work/DerivedData")

xcodebuild build-for-testing "${common[@]}" -quiet
if xcodebuild test-without-building "${common[@]}" -resultBundlePath "$work/first.xcresult"; then
  exit 0
fi

failed=$(xcrun xcresulttool get test-results tests --path "$work/first.xcresult" | /usr/bin/python3 -c '
import json, sys
def walk(node, path):
    kind = node.get("nodeType")
    name = node.get("name", "")
    if kind == "Test Case":
        if node.get("result") == "Failed":
            print("/".join([*path, name.removesuffix("()")]))
        return
    if kind in ("Unit test bundle", "UI test bundle", "Test Suite"):
        path = [*path, name]
    for child in node.get("children", []):
        walk(child, path)
for node in json.load(sys.stdin)["testNodes"]:
    walk(node, [])
')
if [ -z "$failed" ]; then
  echo "The test run failed without a failed test case (a build or launch problem)." >&2
  exit 1
fi
echo "::warning::Retrying failed tests once:"$'\n'"$failed"
only=()
while IFS= read -r test; do only+=("-only-testing:$test"); done <<< "$failed"
xcodebuild test-without-building "${common[@]}" "${only[@]}" -resultBundlePath "$work/retry.xcresult"
