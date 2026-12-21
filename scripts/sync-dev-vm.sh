#!/usr/bin/env bash
# Mirror this repo to dev-vm (~/src/polymath). The Mac copy is the source of truth; git lives here.
# Files that exist only on the VM (.env, .venv, caches) are excluded, so --delete never touches them.
set -euo pipefail
cd "$(dirname "$0")/.."
rsync -az --delete \
  --exclude .git/ --exclude .venv/ --exclude __pycache__/ --exclude .pytest_cache/ --exclude .mypy_cache/ \
  --exclude .ruff_cache/ --exclude .env --exclude .build/ --exclude DerivedData/ --exclude .DS_Store \
  ./ "${DEV_VM:-dev-vm}:src/polymath/"
