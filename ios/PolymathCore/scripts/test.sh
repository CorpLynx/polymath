#!/usr/bin/env bash
# Run PolymathCore tests. With full Xcode this is plain `swift test`; with only the Command Line Tools,
# Swift Testing's framework lives outside the default search path, so point the compiler and linker at it.
set -euo pipefail
cd "$(dirname "$0")/.."
FW=/Library/Developer/CommandLineTools/Library/Developer/Frameworks
if [[ "$(xcode-select -p)" == /Library/Developer/CommandLineTools* && -d "$FW/Testing.framework" ]]; then
  # The CLT ship _Testing_Foundation without its module interface, so skip that cross-import overlay.
  exec swift test -Xswiftc -F -Xswiftc "$FW" -Xswiftc -Xfrontend -Xswiftc -disable-cross-import-overlays -Xlinker -F -Xlinker "$FW" -Xlinker -rpath -Xlinker "$FW" "$@"
fi
exec swift test "$@"
