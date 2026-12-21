#!/usr/bin/env bash
# End-to-end check of a running compose stack: health, token auth, version gate, revoke, worker queue.
# Run from backend/:  scripts/smoke.sh [base-url]
set -euo pipefail
BASE="${1:-http://127.0.0.1:8000}"
COMPOSE="${COMPOSE:-podman compose}"
NAME="smoke-$(date +%s)"
fail() { echo "FAIL: $*" >&2; exit 1; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

[ "$(curl -s "$BASE/health")" = '{"ok":true}' ] || fail "health"
echo "ok   GET /health"

[ "$(code "$BASE/v1/providers")" = 401 ] || fail "providers without token should be 401"
echo "ok   401 without a token"

TOKEN="$($COMPOSE exec -T api python -m app.admin create-token --name "$NAME" | tail -1)"
[[ "$TOKEN" == pm_* ]] || fail "create-token printed no token"
trap '$COMPOSE exec -T api python -m app.admin revoke-token --name "$NAME" >/dev/null 2>&1 || true' EXIT
AUTH=(-H "Authorization: Bearer $TOKEN")

[ "$(code "${AUTH[@]}" "$BASE/v1/providers")" = 200 ] || fail "providers with token should be 200"
echo "ok   200 with a token: $(curl -s "${AUTH[@]}" "$BASE/v1/providers")"

[ "$(code "${AUTH[@]}" -H 'X-Client-Version: 0.0.1' "$BASE/v1/providers")" = 426 ] || fail "old client should get 426"
echo "ok   426 for an outdated client"

$COMPOSE exec -T api python -m app.admin revoke-token --name "$NAME" >/dev/null
[ "$(code "${AUTH[@]}" "$BASE/v1/providers")" = 401 ] || fail "revoked token should be 401"
echo "ok   401 after revoke"

$COMPOSE exec -T api python - <<'EOF' || fail "worker ping"
import asyncio, os
from arq import create_pool
from arq.connections import RedisSettings

async def main() -> None:
    pool = await create_pool(RedisSettings.from_dsn(os.environ["REDIS_URL"]))
    job = await pool.enqueue_job("ping")
    assert job is not None and await job.result(timeout=15) == "pong"

asyncio.run(main())
EOF
echo "ok   worker answered ping through Redis"
echo "smoke test passed"
