# Development and distribution

These instructions are for maintainers. Application users can open the supplied
launcher; the player is already included and no build tools are required.

## Run and test

The Python runtime has no third-party dependencies. The full development test
suite also requires Node.js >=22 for dependency-free JavaScript contract tests:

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

The printed local URL can be opened in a browser. `BBB_PLAYER_CACHE` can override
the player cache for isolated tests. Otherwise the cache follows the platform's
standard user cache directory; no repository folder is required.

## Package the application

```bash
python3 tools/package_app.py
```

This creates `dist/BBB-Presentation-Downloader.pyz` and
`dist/BBB-Presentation-Downloader.zip`. The ZIP includes launchers, a short
user guide, and the license. It is a local build; nothing is published.
The zipapp includes the application code, interface, player bundle, and license.
No installation, extraction of source repositories, or player compilation is
performed when a user opens it.

The packager preserves existing distributions. To rebuild, choose a new output
directory with `--output-dir` or remove only your own previous build artifacts.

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
preserves the upstream checkout. `tools/bundle_player.py` regenerates the tracked
`resources/player.zip` and `resources/player-bundle.json`; do not edit these
generated assets by hand. Fixed ZIP timestamps and ordering make bundling the
same player files reproducible. Both the player source and third-party notices
are included in the bundle. Re-run application packaging after changing it.

## Browser checks

Synthetic playback fixtures use the included player by default. Generating
their media requires local FFmpeg; the smoke test requires Node.js >=22 and Chrome:

```bash
python3 -m tests.make_browser_fixtures --output build/browser-fixtures
mkdir -p build/profiles build/browser-results
node tools/browser_smoke.mjs --archive build/browser-fixtures/tldraw-v2 --profile build/profiles/v2 --output build/browser-results/v2.json --expected-text 'Offline annotation'
```

Use new fixture, profile, and report directories for each run. Never commit real
recordings, browser profiles, or reports containing private recording content.

## Storage and isolation

The browser application binds only to loopback. Mutating requests require the
expected Host, exact Origin, JSON content type, and a session token. The API
accepts recording identifiers rather than arbitrary filesystem paths. Each
player runs on a separate local origin from the application's privileged API.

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
