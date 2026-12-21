# Decisions

Choices the spec leaves open, and deliberate deviations from it. Newest last within each section.

## Open decisions (spec table)

| Decision | Choice | Status |
| --- | --- | --- |
| App name and bundle ID | Polymath, `com.corplynx.polymath` (CloudKit `iCloud.com.corplynx.polymath`, App Group `group.com.corplynx.polymath`) | Default; confirm before the first Xcode build, because the CloudKit container can't be renamed |
| Where the backend runs | `dev-vm` on Proxmox (192.168.254.39) under Podman for development; the compose file is plain Compose, so a VPS, Fly.io or Railway still works | Decided for development |
| Monthly AI spending limit | Unset until M3 | Open, needed by M3 |
| Placement quiz | Offered, optional (spec default) | Default |
| FSRS implementation | Decide in M2 after checking the Swift package's license | Open, needed by M2 |
| EPUB support in v1 | SHOULD, through Readium (spec default) | Default |
| What "OpenCode" means | An OpenAI-compatible gateway through `openai_compat.py` (spec default) | Default |
| Search API | Brave or Tavily, decided in M6 | Open, needed by M6 |
| Push notifications | Background polling until an APNs key is added (spec default) | Default |
| TestFlight audience | Internal testers first (spec default) | Default |

## Development setup

- **Source of truth is the Mac** (`~/Desktop/repo/polymath`, git). `scripts/sync-dev-vm.sh` mirrors it to `dev-vm:~/src/polymath`, where the backend's tests and compose stack run. iOS work needs Xcode on the Mac anyway, and one git checkout avoids two diverging copies. Files that live only on the VM (`.env`, `.venv`) are excluded from the sync and never deleted by it.
- **Podman instead of Docker** on dev-vm. `docker-compose.yml` uses only standard Compose features, so `docker compose up` works the same.
- **uv** manages the backend's Python 3.12 and dependencies (`uv.lock` is committed). The Dockerfile installs from the lock.

## Backend (M0)

- **Valkey instead of Redis** for the queue service. Redis 8 is licensed AGPLv3/SSPL/RSALv2, and the spec asks for permissively licensed dependencies; Valkey is BSD-3 and speaks the same protocol. The compose service is still called `redis`, `REDIS_URL` is unchanged, and the `redis` Python client and arq work as-is.
- **Token storage.** Tokens are `pm_` + 32 random bytes (URL-safe base64), shown once, stored as HMAC-SHA256 with `TOKEN_HASH_SECRET` (at least 32 characters). Revoking a token keeps its row for the record and renames it to `<name>#revoked-<timestamp>`, so the device name can be reused.
- **Admin tokens.** `create-token --admin` marks a token as admin, for `GET /v1/admin/usage` (M3). Device tokens get 403 there.
- **QR payload.** `create-token --qr` encodes `polymath://connect?server=<url>&token=<token>`. The server URL comes from `--server-url` or `PUBLIC_BASE_URL`. The app's onboarding scanner and the `polymath://connect` deep link both fill Settings from it.
- **Client version gate.** Only requests that send `X-Client-Version` are checked, and only under `/v1/`. Requests without the header (curl, admin tools) pass. A malformed version gets 400 `invalid_request`. The gate runs before auth, so an outdated app is told to update rather than to reconnect.
- **Extra problem types.** The spec's slug list doesn't cover generic failures, so three more exist: `invalid_request` (malformed input outside a brief), `not_found` (unknown route) and `internal_error` (unhandled exception; details go to the log only).
- **`GET /v1/providers` needs a token** and returns an empty list when no provider key is set. The app's Test connection calls `/health` and then this endpoint, so it checks both reachability and the token.
- **Not yet in M0:** per-token rate limits, Sentry, the `jobs` tables and `sse-starlette`. They arrive with the milestones that need them (M3 for jobs and streaming).

## iOS (M0, before Xcode)

- **PolymathCore Swift package** (`ios/PolymathCore`) holds non-UI code: networking, settings state, and later the pure logic (FSRS, SessionPlanner, progress math). It builds and tests with `swift test` on a Mac without Xcode; `scripts/test.sh` adds the framework paths that the Command Line Tools need. The Xcode app target will link it as a local package.
- **HTTP is allowed only on the local network.** `ServerAddress` requires HTTPS except for localhost, `.local` names and private, link-local and CGNAT/Tailscale IPv4 ranges. The app will set `NSAllowsLocalNetworking` to match. A missing scheme means `https://`.
- **Token in the Keychain** as a device-only generic password (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`), so it isn't synced to other devices and background build checks can still read it. The server URL is in `UserDefaults`.
- **Test connection checks the fields as typed**, without saving, so the user can test before committing a change.
