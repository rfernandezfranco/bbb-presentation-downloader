# Changelog

Notable changes are recorded following Keep a Changelog.

## [Unreleased]

### Security

- Add a maintained player override pipeline and rebuild the pinned player with a
  shared strict notes/chat/reply sanitizer, safe external-link policy,
  SVG/TLdraw URL/style validation and malicious browser fixtures. Record
  adaptation/override hashes in the player metadata and application pin.
  SVG/TLdraw URL/style policy and unsafe SVG/TLdraw fixtures are covered;
  captions/polls/media fixtures, Trusted Types, Safari/full browser matrix, real BBB and
  independent/cross-platform player rebuild evidence remain pending.
- Add deterministic application packaging with a byte-reproducible zipapp and
  launcher ZIP, SHA-256 release checksums, an SPDX SBOM for the application and
  opaque player bundle, and an unsigned local build record. Add tracked player
  dependency locks, SPDX dependency evidence, runtime/build SCA gates with
  owner/expiry exceptions, SHA-pinned CI and a keyless GitHub/Sigstore release
  attestation workflow. A test tag `v0.0.0` produced and independently verified
  attestations for all release/evidence assets. A separate player dependency
  SBOM covers the locked npm graph; key custody and cross-platform player
  rebuild evidence remain pending. Add an independent two-variant CI
  player rebuild workflow with a compare job, a read-only rebuild verifier and
  an uncompressed source tar with re-pinned hashes; the workflow passed its
  first GitHub run (47417909877).
- Add reviewed build-only dependency overrides and apply the tracked player
  package metadata before `npm ci`. The full build-chain audit now has no
  critical, high or low findings and three moderate development-server-only
  findings with exact owner/expiry exceptions. Rebuild and re-pin the player;
  independent CI passed for that pin (run 47839266651).
- Make the player builder portable (npm resolution, Windows environment, LF
  byte I/O, path/case safety), re-pin the rebuilt player and add a Linux/macOS/
  Windows rebuild workflow with a bounded cross-platform verifier. macOS/Windows
  use Python 3.11.9 with a patch-level allowance; generated environment values
  use a fixed order to keep webpack output stable. The cross-platform workflow
  passed on Linux, macOS 15 Intel and Windows 2022 (run 47927811467).
- Add an experimental GUI ZIP import action using the validated data-only
  importer: authenticated bounded raw upload, private temporary storage,
  background validation, cancellation, localized/accessibility states and
  no-authenticity warning. Imports create new library entries and download/export
  defaults remain unchanged.
- Add POSIX anchored filesystem writes for export publication and hardlink-safe
  writable opens: `StorageRoot` uses no-follow directory descriptors for
  create/replace/link/unlink/JSON operations, and `pack` publishes through a
  held target-directory handle. Windows ACL/junction support, remaining write
  call sites and shared locks remain pending.
- Migrate transfer state, partial files and final recording publication to the
  rooted POSIX write API, preserving receipt-before-publication ordering,
  range/resume behavior and cancellation. Archive/import staging, shared locks,
  Windows and weak filesystems remain pending.
- Migrate importer staging/publication and archive state/journal/initial
  manifest writes to the rooted POSIX write API, preserving no-overwrite import
  publication, cancellation and recovery. Archive generated/final-manifest
  writes, shared locks, Windows and weak filesystems remain pending.
- Publish generated archive player/runtime/launcher/license files and final
  schema-1/schema-2 manifests through the rooted POSIX storage API, preserving
  stage fsync, journal-before-publication and cancellation recovery. Data-only
  cleanup, shared locks, Windows and weak filesystems remain pending.
- Add shared/exclusive POSIX lock support and rooted lock acquisition for archive
  downloads and importer publication. Playback/export/verify shared-lock
  integration, data-only cleanup, Windows and weak filesystems remain pending.
- Add shared read-side archive locks for verify/pack and GUI/CLI playback,
  including read-only existing lock opens and lockless immutable imports.
  Windows shared-lock semantics, data-only cleanup and weak filesystems remain
  pending.
- Migrate data-only cleanup to rooted no-follow enumeration, deletion,
  inventory and affected-directory fsync before the schema-2 manifest. Windows
  ACL/junction, weak filesystems, in-place writers and power-loss injection
  remain pending.
- Extend the hardlink-safe writable policy to reads and locks: recording
  verification, export, import sources, playback and hashes reject multiply
  linked files; library metadata reads use rooted bounded reads. Same-inode
  in-place writers, Windows and weak filesystems remain pending.
- Recover exact archive root JSON crash temporaries under the exclusive archive
  lock, preserving unknown/near-miss files; exact crash temps are now ignored
  by verification and cleaned on the next download. Broader orphan cleanup, Windows and power-loss injection remain
  pending.
- Create GUI import upload temporaries through the rooted private storage API,
  preserving upload authentication, deadline, budget and cleanup behavior.
  Root player-cache preparation/publication, launch/access creation and upload
  cleanup; path-based cache verification, same-inode writers, Windows and weak
  filesystems remain pending.
- Verify player-cache freshness through the held storage root and remove
  failed exclusive-create leaves with identity-checked cleanup. Full same-inode mutation and downstream player reads remain
  pending.
- Fail closed in the path-based lock helper when a lock file cannot be opened,
  instead of leaking a raw permission error; production lock paths already used
  the rooted helper.
- Add a Trusted Types feasibility probe; strict enforcement on the synthetic
  fixture emits six TrustedHTML violations, so enforcement is deferred pending
  player changes.
- Add deterministic path/document fuzzing and NFC/NFD/case ZIP alias rejection.
- Centralize canonical Unicode path identity and reject bidi/C1 controls in
  recording paths.
- Revalidate declared recording documents during import and playback.
- Add bounded caption/poll JSON validation with duplicate-locale and finite-number
  checks.
- Add a Firefox WebDriver smoke for the sanitized fixture, covering poll
  escaping, caption inertness and external-request detection.
- Activate and assert the caption track in the Chrome browser smoke, including
  inert rendering of a malicious-looking cue.
- Remove invalid media files after WebM/MP4 header validation rejects disguised
  or empty content, and keep valid MP4 signatures accepted.
- Add a poll text-escaping browser-smoke assertion and a malicious-looking
  caption fixture; caption track activation is covered by the later smoke
  assertion.
- Add caption, poll and media parser/path fixtures covering unsafe locales,
  redacted external references and filename lookalikes; browser rendering and
  malicious-media fixtures remain pending.
- Add native Linux cross-user isolation tests for API/token, playback
  capability, access-file/library privacy, locks and `/proc` access.
- Define production release governance: approval roles, evidence pack, SH-07
  residual acceptance, retention, final review and tag preconditions. This does
  not authorize or create a release.
- Add an authenticated GUI folder-path import that reuses the validated folder
  importer, rejects unsafe/overlapping paths and preserves same-named library
  entries. A native folder picker and trusted opener remain pending.
- Clean exact crash-left work in archive `.transfer`, importer staging and
  current-sha player preparation under their owning locks; GUI upload orphans
  older than 24 hours are cleaned at startup. Receipts, resumable parts and
  unknown files are preserved. User-destination pack partials,
  Windows/weak filesystems and power-loss injection remain pending.
- Add localized in-app privacy and sharing guidance covering sensitive recording
  content, shared or synchronized folders, ZIP name metadata, local integrity
  versus signatures and authenticity, the executable legacy ZIP format, and
  manual cleanup. Associate ZIP actions with the visible metadata warning.
  Detection of shared storage and automatic retention remain pending.
- Omit the local HTTP `Server` fingerprint, replace unexpected handler
  tracebacks with a path-free diagnostic, and coalesce and bound playback
  verification with a localized busy response. Per-client rate limiting remains
  pending because loopback clients share one address.
- Add per-playback 256-bit capabilities with a fragment-to-sessionStorage
  bootstrap, capability-prefixed recording data and runtime assets, known public
  player assets, and owner-private CLI access files.
- Expire idle playback servers with per-tab heartbeat/release leases, cap live
  players at four, add CORP/COOP/Fetch Metadata, serve recording HTML/CSS inert,
  and refuse executable recording types. Notes, chat and reply sanitization,
  safe-link scoping and override provenance are covered by the later player
  content slice; captions/polls/media fixtures and Trusted Types remain pending.
- Add schema-2 data-only read validation and playback through the application's
  verified player bundle, ignoring legacy embedded player/runtime/launchers
  during Watch.
- Add an experimental CLI `download --data-only` producer, schema-preserving
  `pack`, format-change resume guards, data-only library labeling, and disabled
  in-app ZIP export for data-only recordings. Schema-1 download/export defaults,
  the GUI opt-in, the trusted opener and migration remain pending.
- Add an experimental CLI `import PATH` for recording ZIPs and extracted
  folders, with pre-extraction validation, allowlisted data-only normalization,
  private staging and atomic publication. GUI upload/path selection, trusted
  signatures and migration remain pending.
- Bind verified recording and player data to the descriptors served, exported or
  imported: hash bytes while copying, verify completed ZIPs, reject changed or
  symlinked members, use no-overwrite export publication, validate the player
  cache against its pinned bundle and make metadata, journal and
  transfer-receipt writes durable. Native Windows ACL/junction semantics, real
  no-replace import publication and full cross-process playback/import locks
  remain pending.
- Bound downloads and exports with shared byte/resource/time budgets, dependency
  and reference limits, a 512 MiB disk reserve, and one-operation larger profiles
  with absolute hard caps. Count existing data and new writes on resumption.
- Add authenticated job-specific cancellation in the GUI, interrupt stalled
  HTTP/TLS work, and bound DNS waits and stranded resolver workers.
- Stage generated files with incremental hash receipts for resumable cancellation;
  stream uncompressed recording ZIP members with reserve checks and remove
  cancelled or failed partial exports.
- Apply a per-download network policy with validated, pinned IP addresses,
  original-hostname TLS verification, same-origin redirects, and disabled proxies.
  HTTP and internal servers require explicit approval for each download in the
  GUI or CLI; metadata and blocked special-purpose addresses cannot be approved.
- Require a private launch capability for all graphical API reads and writes;
  session discovery no longer exposes it. Browser launch uses a private temporary
  access file, removes the bootstrap fragment, and preserves tab-local refresh.
- Bound local HTTP workers and request-header/body deadlines, reject ambiguous
  command framing, and use open-file metadata for media responses.
- Validate archive manifest metadata and inventory paths before use, rejecting
  duplicate JSON keys, malformed types, excessive lists, and path aliases.
- Package application and recording runtimes from explicit inventories and check
  the bundled player against an independent application pin.
- Create new recording data and exports with owner-only POSIX permissions while
  preserving existing permissions. Cross-platform ACL and filesystem race
  protection remain work in progress.
- Require security-supported CPython 3.11–3.15 branches, with conservative expiry;
  POSIX launchers select an available supported interpreter automatically.

### Added

- Conference start date, local time and zone, and playable duration in the
  recording library, localized in English, Spanish, and Portuguese, including
  existing downloaded copies and explicit unavailable values.
- Automatic browser-language selection for the web interface: English by default,
  with Spanish and Portuguese translations, regional variants, localized status
  messages and errors, accessibility labels, and matching player language.
- A local browser interface for saving, watching, and exporting recordings,
  with a managed library under Downloads and no manual workspace setup.
- An included, verified player bundle with automatic cache preparation and repair;
  application users no longer need Git, Node.js, npm, or a player build.
- A portable Python zipapp, application launchers, and playback launchers inside
  shared recording archives.
- Published recording downloads with resource discovery, SVG/TLdraw whiteboards,
  validated resumption, and a SHA-256 integrity manifest.
- Verification, packaging, and local HTTP playback with the official player
  included, media range support, and a portable Python runtime.
- A pinned player build with local fonts and third-party notices.
- Architecture, limitations, and a validation matrix for the BBB 2.3–4.0 target.

### Changed

- Status checks now run every 15 seconds while idle and every second during
  operations, pause in hidden tabs, refresh immediately on return or a new
  operation, and back off after connection failures without overlapping requests.
- Recording ZIPs exported from the GUI now include the room name, local
  conference date/time, and UTC offset, with safe file names and numbered copies
  to preserve existing exports.
- Redesigned the local interface around saving and finding recordings, with a
  compact application header, clearer library actions, responsive layouts,
  keyboard navigation, and distinct download states in all three languages.
- **Exit app** now closes the application tab after shutdown is confirmed,
  with a readable fallback when browser policy prevents closing the tab.
- Recording actions wrap onto their own row on small screens so translated
  buttons do not squeeze recording titles.
- Download destinations and player directories are now optional. A recording URL
  alone is enough; default downloads reuse their own interrupted work automatically.
- Cache and download locks are released by the operating system, so interrupted
  processes do not leave downloads blocked until files are removed manually.

### Fixed

- Late status or library responses after **Exit app** no longer replace the
  shutdown message or restore enabled recording actions.

Full functional compatibility across BBB 2.3–4.0 has not yet been verified.
