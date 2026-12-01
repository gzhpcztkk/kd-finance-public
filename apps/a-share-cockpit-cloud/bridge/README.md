# Local read-only bridge

This gateway is the only local service that may be attached to a temporary tunnel. Never attach a tunnel directly to port 8876. The original research service remains loopback-only and unchanged.

## Start protocol

**Historical manual protocol below. Current managed deployment (2026-10-27):** see `../recovery-2026-10-27.md`. Four user LaunchAgents now own these processes. Do not run this manual command concurrently with them. `managed-bridge.mjs` reads the dedicated owner-only runtime key and does not emit it; do not rotate it merely to check health. Removing a process with kill is not a durable stop while its LaunchAgent is loaded.

Run `node apps/a-share-cockpit-cloud/bridge/start.mjs` in a retained process. It binds **127.0.0.1:8878**, generates a fresh 256-bit random key in memory, then emits exactly one readiness JSON object containing `event`, `host`, `port`, and `key`.

**Capture that output privately in tool memory. Do not print the raw readiness object, pipe it to a log/file, include it in a URL, or commit it.** Configure only the server-side Sites bridge secret with the key. The browser must never receive it. The Sites relay sends `Authorization: Bearer <key>` to the authenticated tunnel endpoint; direct requests without the secret return 401 before any upstream request. Restarting the bridge rotates its in-memory key and requires updating the Sites secret.

Stop only this bridge with SIGINT/SIGTERM. This closes its connections and invalidates its key. It does not start or stop the cockpit service or a tunnel. No launch agent, scheduled process, account change or trading endpoint is created.

## Boundaries

- Fixed production upstream: `http://127.0.0.1:8876`; no client-controlled URL, host, path rewrite, forwarding headers or cookies.
- Only GET/HEAD of `/`, `/index.html`, content-addressed `/snapshot.<64 lowercase hex>.json`, and the three `/api/cockpit/{market,health,snapshot}` paths.
- Only `/` accepts query state: optional `view=1`, optional `tab=market|plans|coverage|live`, each at most once. Other paths and parameters are denied, including the legacy mutating scan API.
- Strict authentication occurs before method/path checks. Duplicate Authorization headers are rejected. Unsupported authenticated methods return 405, unexpected paths return 404.
- Bodyless GET/HEAD may arrive from Cloudflared as an empty chunked stream. The bridge waits for its terminator (at most 2 seconds, within the overall deadline) before contacting upstream. Any body byte returns 400; an unfinished stream returns 408. Both close the connection; this check consumes the same concurrency/rate budget and never buffers request bodies.
- 40-second deadline, no redirects, 32 MiB bounded stream read before returning bytes, 4 concurrent authenticated upstream requests, 120 accepted authenticated requests per minute per process. Generic error bodies and no request logging.
- Responses are `private, no-store`; upstream cookies, redirects and non-allowlisted headers are stripped. Offline/failure returns 502, never a fabricated successful snapshot.
- The bridge itself has no TLS; only loopback Cloudflared connects locally. Internet-facing TLS is the tunnel plus the private Sites entry. The temporary tunnel and computer are availability dependencies, not a production SLA.

## Tests

`node --test apps/a-share-cockpit-cloud/bridge/bridge.test.mjs`

Tests create ephemeral loopback fixtures, never call real market sources, and never expose a tunnel. Configuration overrides are bounded, loopback-only and not available via HTTP.
