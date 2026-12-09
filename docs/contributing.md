# Development and distribution

These instructions are for maintainers. Application users can open the supplied
launcher; the player is already included and no build tools are required.

## Run and test

The Python runtime has no third-party dependencies. Use a security-supported
CPython 3.11–3.15 release with current security patches. `runtime.py` rejects
unrecognized branches and expires each accepted branch conservatively on October 1
of its scheduled end-of-support year. Review that table when adding support for
a new branch. This branch check does not establish the host's patch status.
The full development test suite also requires Node.js >=22 for dependency-free
JavaScript contract tests:

```bash
python3 start.py
python3 -m unittest discover -v
python3 -m compileall -q bbb_presentation_downloader tools tests start.py
node --test tests/frontend.test.cjs tests/i18n.test.cjs
```

Tests use temporary directories and synthetic HTTP recordings. The distribution
test builds a fresh zipapp, runs it outside the repository with an empty `PATH`,
and exercises downloading, verification, playback, ZIP export, and shutdown.
Tests of process locks include terminating the process holding the lock.

For a headless application or a separate library, use:

```bash
python3 start.py --no-browser --library-dir build/test-library
```

Open the printed **Local access file** in a browser; the plain local URL no longer
provides credentials. It is created in an owner-private temporary directory and
removed on normal shutdown. Never copy its contents or browser credentials into
logs, bug reports, or command arguments. `BBB_PLAYER_CACHE` can override
the player cache for isolated tests. Otherwise the cache follows the platform's
standard user cache directory; no repository folder is required.

## Package the application

```bash
python3 tools/package_app.py
```

This creates `dist/BBB-Presentation-Downloader.pyz`, the launcher
`dist/BBB-Presentation-Downloader.zip`, `SHA256SUMS`, an SPDX 2.3 SBOM and an
unsigned local build record. The ZIP includes launchers, a short user guide, and
the license. The zipapp includes the application code, interface, player bundle,
and license. The package writer itself uses only the standard library and does not use
network access, source extraction, player compilation, or an external build
tool. Git is read for the local build record and required for `--require-clean`.

Production release approval, evidence retention and the final review gate are
defined in [release governance](release-governance.md).

The packager preserves existing distributions. To rebuild, choose a new output
directory with `--output-dir` or remove only your own previous build artifacts.
The source/resource set must match `APPLICATION_FILES` in `tools/package_app.py`;
unexpected files, symlinks and hardlinks cause packaging to fail. Add new
production modules to that reviewed list and to `RUNTIME_MODULES` in `archive.py`
where needed.

For a release build, use `--require-clean`; it rejects a dirty worktree or a
directory without Git. `python3 tools/package_app.py --verify DIR` checks the
published checksums, the embedded application bytes and the provenance record.
The application ZIP and launcher are byte-reproducible for the same source,
player bytes, CPython runtime and deterministic writer. The release SBOM treats the player as an
opaque pinned bundle; `tools/supply_chain.py` separately emits the complete npm
dependency inventory from the tracked player lock. The build record is local,
unsigned evidence, not the release attestation; release tags use the keyless
GitHub/Sigstore workflow. Runtime and build-chain SCA gates run in CI; the full
build chain currently has no critical, high or low findings and three moderate
development-server-only findings with exact owner/expiry exceptions. The reviewed
package manifest is applied during the player build. Rebuilding the player is
reproducible on the pinned local toolchain. The Linux/macOS/Windows workflow
passed on run 47927811467; macOS/Windows use Python 3.11.9 with a narrow
patch-level allowance, and only platform-specific dependency-license differences
are accepted.

## Rebuild the included player

This maintainer-only step needs Git, Node.js >=22, npm, and Internet access.
The source revision, dependency lockfile hash, and font asset integrity values
are pinned in `tools/player-lock.json`.

```bash
mkdir -p build/upstream
git clone --branch v5.5.0 --depth 1 https://github.com/bigbluebutton/bbb-playback.git build/upstream/bbb-playback
python3 tools/build_player.py --source build/upstream/bbb-playback --work-dir build/player-work --output build/player
python3 tools/bundle_player.py --source build/player
```

The player work and output directories must not already exist. The builder
preserves the upstream checkout while applying the reviewed files in
`tools/player-overrides`; the override manifest records the base revision,
adaptation name and per-file hashes. `tools/bundle_player.py` regenerates the
tracked `resources/player.zip` and `resources/player-bundle.json`; do not edit
these generated assets by hand. Fixed ZIP timestamps and ordering make bundling
the same already-built player files reproducible. The full player rebuild is
byte-reproducible on the pinned Node/npm/Python toolchain with the
deterministic tar and stored ZIP writers; independent CI rebuild passed in
run 47417909877 for the pre-SH-09d pin, run 47839266651 for the SH-09d pin and
run 47927811467 for the SH-09e pin. Both the player source
and third-party notices are included in the bundle. Re-run application packaging
after changing it. After reviewing a new player bundle, update the independent
`BUNDLE_PIN` in `player.py` (revision, version, adaptation, overrides digest,
byte size, and SHA-256), `tools/player-lock.json` and the generated metadata. A
replacement ZIP and its adjacent metadata are insufficient to bypass this pin.
The pin is internal integrity checking, not a substitute for an external
application signature. The notes/chat sanitizer and SVG/TLdraw URL/style policy are reviewed in
`tools/player-overrides`; captions/polls/media fixtures, Trusted Types and the
cross-browser matrix remain future SH-06b2 work.

## Browser checks

Synthetic playback fixtures use the included player by default. Generating
their media requires local FFmpeg; the smoke test requires Node.js >=22 and Chrome:

```bash
python3 -m tests.make_browser_fixtures --output build/browser-fixtures
mkdir -p build/profiles build/browser-results
node tools/browser_smoke.mjs --archive build/browser-fixtures/tldraw-v2 --profile build/profiles/v2 --output build/browser-results/v2.json --python python3.11 --expected-text 'Offline annotation'
```

Use new fixture, profile, and report directories for each run. Never commit real
recordings, browser profiles, or reports containing private recording content.

## Storage and isolation

Download networking is implemented in `network.py`. All production download
entry points prepare one immutable policy, and resource connections use pinned
numeric addresses. Do not call `urlopen`, install a default opener, use global
proxy settings, or re-resolve hosts in a resource worker. Internal synthetic
fixtures explicitly pass their exact `approved_origin`; GUI API fixtures also
pass the displayed `approved_reason`. This keeps tests from implicitly disabling
the production network policy.

Network unit/integration tests use synthetic DNS, local HTTP/IPv6 servers, and
a local HTTPS certificate. The TLS integration test uses the installed
`openssl` executable to generate an ephemeral test key and certificate; if it is
not available that test is reported as skipped. OpenSSL is a validation tool,
not an application dependency. Never use production credentials in fixtures.

The browser application binds only to loopback. All API reads and writes require
the launch capability; `/api/session` returns the library path only to an
authenticated caller and never returns a capability. Writes also require the
expected Host, exact Origin, JSON content type, and bounded Content-Length with
no Transfer-Encoding. The bootstrap fragment is removed from browser history and
stored in origin/port-scoped sessionStorage for reloads. No authentication cookie
is used. The API accepts recording identifiers rather than arbitrary paths.
Each player runs on a separate local origin with its own 256-bit capability.
The public `/` shell bootstraps the capability from the URL fragment into
sessionStorage, clears the fragment, and sets a capability-prefixed base for
recording data. GUI playback serves the application's verified player bundle
from a separate root and only selected recording data under the prefix; V1
embedded player/runtime/launchers are ignored. Download/export defaults remain
schema 1 until SH-05/SH-09, and the trusted ZIP/folder opener is still pending.
The legacy archive `play.py` remains a self-contained executable path, not the
trusted opener. `download --data-only` is an experimental CLI producer for
schema 2; `pack` preserves the source schema. The GUI labels data-only
recordings and does not export them from the library yet. The CLI writes an
owner-private access file and never prints the capability; the browser smoke
reads that file and redacts the capability from reports. Playback servers use
per-tab heartbeat/release leases, expire after 120 seconds without activity,
allow a 5-second release grace and are limited to four live servers. Recording
HTML/CSS is served inert, executable recording types are refused, and data uses
a `script-src 'none'` CSP. Notes/chat/reply sanitization, safe links and
SVG/TLdraw URL/style policy are implemented in `tools/player-overrides`;
captions/polls/media fixtures, Trusted Types and the cross-browser matrix remain
future SH-06b2 work.

Both listeners limit concurrent connections to 32 and the accept backlog to 16.
Request headers and authenticated command bodies have absolute 10-second
deadlines. Media response duration is not subject to that request deadline, but
stalled socket reads/writes time out after 10 seconds of inactivity. The
services speak HTTP/1.0, so there is no persistent keep-alive connection to
expire between requests. Responses omit the `Server` header, and unexpected
handler failures produce a fixed diagnostic without tracebacks or local paths.
Handler threads are daemons; `server_close()` returns promptly while an active
media stream or blocked handler finishes or is terminated with the process.

GUI playback creation coalesces concurrent requests for the same recording and
allows at most two concurrent inventory verifications. A request that cannot
acquire a verification slot within five seconds returns HTTP 503 with
`Retry-After: 1` and the localized `playbackBusy` key. Loopback clients share
one address, so the service does not claim per-client rate limiting or failure
isolation; that policy remains tied to SH-02/SH-06.

The bundled player is verified before extraction. Cache entries are checked
against the trusted bundle on reuse; unexpected cache contents are preserved
when repairing an entry. Cache and download locks are owned by the operating
system and are released automatically when a process exits, including after
an abrupt termination. Lock files themselves can remain on disk harmlessly.

The current controls do not resolve every local-process, archive-authenticity,
SSRF, or resource-exhaustion risk. Treat the [security assessment](security-audit.md)
and [security hardening plan](security-hardening-plan.md) as required context for
changes to archives, networking, local APIs, playback, storage, runtimes, or
packaging. Security-sensitive work must add abuse-case tests and receive an
independent read-only review before completion.

## Interface translations

`resources/i18n.js` contains the English, Spanish, and Portuguese catalogs.
Language selection follows `navigator.languages` in preference order, then
`navigator.language`, with English as the fallback. Regional tags share their
base-language catalog. Text, placeholders, and accessibility labels in the HTML
use `data-i18n` attributes; dynamic messages use catalog keys.

The API retains its existing text fields and adds `message_key`, `error_key`,
and optional parameters. This allows each browser tab to translate responses
independently. Original recording content and diagnostic details are not machine
translated. Keep all catalogs' keys and placeholders aligned; the JavaScript
tests enforce that contract and cover language changes, visible notices,
shutdown behavior, and the locale passed to the player.
