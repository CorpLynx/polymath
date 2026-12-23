#!/usr/bin/env bash
# Run every backend check on dev-vm: sync the repo, format (and copy the formatted files back here, the source
# of truth), then lint, type-check, the contract and sample-course checks, and pytest. Extra arguments go to
# pytest, e.g. scripts/check-backend.sh -x tests/test_builds_api.py
set -euo pipefail
cd "$(dirname "$0")/.."
vm="${DEV_VM:-dev-vm}"
scripts/sync-dev-vm.sh
ssh "$vm" 'cd ~/src/polymath/backend && uv sync -q && uv run ruff format -q . && uv run ruff check --fix -q . || true'
rsync -az --exclude __pycache__/ --exclude '.*_cache/' --include '*/' --include '*.py' --exclude '*' \
  "$vm:src/polymath/backend/" backend/
args=$(printf '%q ' "$@")
ssh "$vm" "cd ~/src/polymath/backend && uv run ruff format --check -q . && uv run ruff check -q . \
  && uv run mypy app tests tools && uv run python -m app.contract check \
  && uv run python -m tools.build_sample_course --check && uv run pytest -q $args"
