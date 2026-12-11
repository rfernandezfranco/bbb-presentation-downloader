# Validation


## Player content sanitization

Date: 2026-12-03. Linux, CPython 3.11.13, Node.js 22.23.2, Google Chrome and
FFmpeg.

- Full Python suite: **217 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**.
- The player bundle was rebuilt from the pinned upstream revision with ten
  maintained overrides. The source archive contains the sanitizer, content
  policy, modified components and override manifest; `BUNDLE_PIN`,
  `player-lock.json`, `player-bundle.json` and `player.json` agree on revision,
  adaptation and overrides digest; bundle/pin also agree on size and SHA-256.
- `tests/test_player_overrides.py` verifies override hashes, base revision,
  metadata agreement and source-archive contents. Python tests cover the
  manifest, pin and source provenance; no Python test claims to execute browser
  sanitization.
- A synthetic `sanitized` browser fixture includes notes/chat style injection,
  `onerror`, `javascript:` links, a data image and a safe external link. Chrome
  opened notes and chat through the generated player and verified:
  no style/script/img/form/iframe/object/embed nodes, no style or `on*`
  attributes in sanitized content, no `javascript:` href, safe external links with
  `target="_blank"`/`rel="noopener noreferrer"`, unchanged player visibility,
  zero external requests, zero exceptions/security errors and no XSS sentinel.
- Reply uses the same shared sanitizer and is verified by source/bundle
  inspection, but the browser fixture does not yet include a reply event.
- Existing SVG, TLdraw v1 and TLdraw v2 browser fixtures passed in successful
  runs with the rebuilt player, including media, seeking, screenshare
  synchronization and zero external requests. Chrome on this host was flaky:
  repeated attempts also timed out at CDP navigation, including for fixtures
  that passed before, so these are manual results rather than a stable CI
  signal.

Not covered in the notes/chat slice: Trusted Types enforcement (the pinned
React/video.js/TLdraw graph has many direct `innerHTML` sinks), SVG/TLdraw
style/URL policy, malicious captions/polls/media fixtures, Firefox/Safari, real
BBB 2.3–4.0, cross-origin isolation, player rebuild reproducibility and
player/application signatures. Delivery 13 subsequently added SVG/TLdraw
URL/style policy; the remaining matrix and Trusted Types stay pending. SH-06
remains Partial.





## Reproducible player build

Date: 2026-12-04. Linux, CPython 3.11.13, Node.js 22.23.2 and npm 10.9.8.

- Full Python suite: **219 tests passed**, with no skips.
- Two clean local rebuilds from the pinned upstream revision and overrides
  produced byte-identical `sources/bbb-playback.tar`, `player.zip` and
  `player-bundle.json`. The source tar was
  `c9805123ce9ea5104168ac42097dfb834ded098442792e15683289c3640afef0`,
  the player ZIP
  `52c48a852e71a5e57f634406460f5ae8c4d3654a419a09e85f2d7b9f08c08ddc`
  and the ZIP is 12,264,811 bytes.
- The build exports tracked blobs from the pinned Git commit, verifies upstream
  `package.json` and both package locks, checks the exact toolchain, uses an
  allowlisted environment with isolated HOME/cache/npm userconfig, and writes
  canonical tar/PAX entries and a stored ZIP with fixed metadata.
- Tests cover deterministic source archives, canonical tar metadata, executable
  modes and deterministic stored player ZIPs.

- The independent rebuild workflow `.github/workflows/player-rebuild.yml` ran
  on GitHub Actions (run `47417909877`, commit
  `d55ad46b89d8a2759991e98d9ea258b0f207a4fa`). Rebuild A, rebuild B and the
  compare job passed. Both variants produced source tar
  `c9805123ce9ea5104168ac42097dfb834ded098442792e15683289c3640afef0`,
  player ZIP `52c48a852e71a5e57f634406460f5ae8c4d3654a419a09e85f2d7b9f08c08ddc`
  and metadata `cda0cd055ec99441d05f224c64f00ed67ee158d3bf4dfa5374627e2f88a470f8`.
  The main CI workflow run `47417909810` passed on the same commit.

Not covered: cross-platform Node/filesystem behavior and a production release.
Delivery 18 later completed the build-only SCA remediation and rebuilt the
player; its independent CI run is recorded below. SH-09 remains Partial.

## Build-chain SCA remediation

Date: 2026-12-04. Linux, CPython 3.11.13, Node.js 22.23.2 and npm 10.9.8.

- Full Python suite: **221 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**.
- The reviewed `tools/player-package.json` is now applied before `npm ci`.
  Upstream package metadata is still verified against
  `upstream_package_json_sha256`; the applied manifest and regenerated lock are
  pinned by `package_json_sha256` and `package_lock_sha256`. The build-only
  overrides update `webpack-dev-middleware` to 7.4.6, `websocket-driver` to
  0.8.3 and `node-forge` to 1.4.4 while retaining the compatible
  `webpack-dev-server` 4.15.2 development server.
- `npm audit --package-lock-only --omit=dev` is clean. The full build-chain audit
  has 0 critical, 0 high, 0 low and 3 moderate findings, all in the retained
  development-server chain. Exact owner/expiry records in
  `tools/sca-exceptions.json` cover those three moderate findings; no exception
  suppresses a critical, high or low finding.
- Two clean local rebuilds produced byte-identical source tar
  `44e6c18d4e709d6e05f5b2c415d5d5bb8a49bce3d469759ad5233d99dc8b3423`,
  player ZIP
  `8fcf9f556f04c389475848ef3768777c8651e64352bf88d9ef643e9ec308ac80`
  (12,555,655 bytes) and metadata
  `52d21f4bd78cf3e618e1a9dcf55c719214f2c823e3afc7dce0344f2de99e45fa`.
  The reviewed package manifest is
  `8936f941f165090553dfa61c4e62210383f86bd365a86ace473e876d2b702037`
  and the lock is
  `ebe3fd1b50fc9427025330c5ebd993ed0671cb27968b45571b6eb212834d20b9`.
  The archive also carries the unchanged upstream package metadata and packaging
  verifies its pinned hash. SH-09e later changed the embedded builder bytes and
  re-pinned the player; current hashes are in the Cross-platform player rebuild
  section.
- `BUNDLE_PIN`, `player-bundle.json`, application packaging, provenance and the
  rebuild verifier agree on the new player. A polling-mode `npm start` smoke test
  served the development page successfully; the host's inotify limit still
  emitted watcher warnings, so the build path remains the verified path.
- GitHub Actions run `47839266651` on commit
  `5c299139be2e5a76f8ec2abafface25da3ffe40f` passed rebuild (a), rebuild (b) and
  compare. Both variants produced source
  `44e6c18d4e709d6e05f5b2c415d5d5bb8a49bce3d469759ad5233d99dc8b3423`,
  player ZIP
  `8fcf9f556f04c389475848ef3768777c8651e64352bf88d9ef643e9ec308ac80` and
  metadata
  `52d21f4bd78cf3e618e1a9dcf55c719214f2c823e3afc7dce0344f2de99e45fa`.
  The main CI run `47839266843` passed on the same commit.

Not covered: cross-platform Node/filesystem behavior and a production release.
SH-09 remains Partial.

## Cross-platform player rebuild

Date: 2026-12-07. Linux, CPython 3.11.13, Node.js 22.23.2 and npm 10.9.8.

- Full Python suite: **227 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**.
- The builder now resolves `npm`/`npm.cmd`, preserves only the required Windows
  system environment, isolates HOME/TEMP/cache, writes generated files as LF
  bytes, rejects unsafe paths/case collisions, and relies on `.gitattributes`
  for LF checkout of embedded text files.
- The new `.github/workflows/player-platforms.yml` matrix covers Ubuntu 24.04,
  macOS 15 Intel x64 and Windows 2022 with exact Node/npm versions, read-only
  permissions and no cache. Linux uses Python 3.11.13; the other runners use
  3.11.9 because 3.11.13 is unavailable, with a narrow patch-level allowance.
  `tools/verify_player_platforms.py` requires the source tar, runtime assets and
  manifest fields (except Python patch level) to match the reviewed Linux bundle
  and records only platform-specific dependency-license additions/removals.
  Generated `.env.production` values use a fixed order, removing the observed
  macOS/Linux webpack hash difference.
- Two clean Linux rebuilds produced byte-identical source tar
  `c598507f5f2cceb2d1a78842ff4aebf5a073187f7fcc3f6eed13644a41ca8da5`,
  player ZIP
  `72aefadec88ff3dd0fe07b9ae2cd0a09bc45a2eefe4cb4af989f554a2e886153`
  (12,557,965 bytes) and metadata
  `9fe7648c2bfbd5c1281995cb93aa588a55a6a3484d457bfcd0944ecd4af05da9`.
  The existing strict verifier and the new platform verifier passed locally.
- GitHub Actions run `47927811467` on commit
  `b2d9f7581c0ce63e5bb877c27d17aee23f8815b8` passed Linux, macOS 15 Intel and
  Windows 2022. All platforms produced source
  `c598507f5f2cceb2d1a78842ff4aebf5a073187f7fcc3f6eed13644a41ca8da5`.
  Linux matched the reviewed ZIP `72aefade...` (12,557,965 bytes); Windows
  produced `2efe44c5...` (12,557,964 bytes) and macOS `abed0db6...`
  (12,559,249 bytes), with only the expected macOS `fsevents/LICENSE` addition.
  Runtime assets and manifests matched the reviewed Linux bundle; Python 3.11.9
  patch differences were accepted on macOS/Windows. Main CI run `47927811541`
  and the Linux A/B `Player rebuild` run `47927811716` passed.

Not covered: production release approval/retention and application execution on
macOS/Windows. SH-09 remains Partial.

## Experimental GUI ZIP import

Date: 2026-12-08. Linux, CPython 3.11.13, Node.js 22.23.2 and npm 10.9.8.

- Full Python suite: **233 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- `POST /api/import` requires the existing launch token, exact Host/Origin and
  same-site Fetch Metadata, accepts only a raw `application/zip` body with an
  exact bounded `Content-Length`, and streams to an owner-only hidden temporary
  file. A 15-minute upload deadline, the standard 32 GiB cap and the 512 MiB
  free-space reserve apply.
- Valid V1 and V2 ZIPs import through the existing validated importer as new
  data-only library entries. Embedded launchers/player code are ignored, the
  application player is used for playback, and repeated imports create distinct
  entries (no deduplication). Download/export defaults remain schema 1.
- Tests cover authentication and framing rejection, oversized and invalid
  packages, temporary/staging cleanup, cancellation, library refresh, localized
  upload/import messages, the accessible file control and the explicit
  non-authenticity warning.
- Chrome was not required for this slice. Imported V1/V2 packages are not
  authenticated; the sender/package trust boundary remains open.

Not covered: GUI folder/native picker, trusted/authenticated opener, migration,
real BBB 2.3–4.0, historical player profiles, default data-only activation,
Firefox/Safari and Windows/macOS filesystem semantics. SH-01 remains Partial.

## POSIX rooted write publication

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **236 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- `StorageRoot` anchors an existing directory with no-follow POSIX directory
  flags and performs relative create/replace/link/unlink/JSON-write operations
  with `dir_fd` where supported. A root path renamed and replaced by a symlink
  cannot redirect writes; the symlink target remains untouched.
- Writable opens reject FIFOs, non-regular files and files with multiple hard
  links before truncation or append. Tests verify an external hardlinked inode
  is not modified.
- `pack` creates and verifies its temporary ZIP through the anchored target
  directory, publishes with no-overwrite `linkat`, removes the temporary entry
  and syncs the directory. Existing export verification and no-overwrite tests
  pass. A same-directory writer can still swap the temporary name between
  verification and link, and in-flight same-inode mutation remains outside this
  slice.

Not covered: Windows ACL/junction/reparse-point behavior, macOS validation,
archive/import write call-site migration, shared/exclusive playback/import locks,
full in-place writer policy, weak/removable/network filesystem detection,
power-loss injection at every boundary and orphan cleanup. SH-07 remains Partial.

## Rooted transfer publication

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **236 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- `Transfer` holds a `StorageRoot` for the output parent and writes transfer
  state, partial files, receipts and final recording files through relative
  rooted operations. Part data is flushed/fsynced and hashed before the
  completion receipt and before publication; the target parent is synced by the
  rooted rename.
- Existing range/resume/retry and cancellation tests pass. `StorageRoot` also
  gained rooted stat/read/digest/chmod/temp-directory/cross-root-replace/
  directory-publication/cleanup primitives with a path fallback.
- Archive state/journal/manifest/generated writes and importer staging remain on
  the older path helpers. No Windows/macOS or weak-filesystem claim is made.

Not covered: Windows ACL/junction/reparse-point behavior, macOS validation,
archive/import write migration, shared/exclusive locks, in-place writer policy,
network/removable filesystems, power-loss injection and orphan cleanup. SH-07
remains Partial.

## Rooted importer and archive metadata

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **236 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- Importer operations create private `.import-*` staging through a held
  `StorageRoot`, write staged data and the normalized manifest through rooted
  operations, publish with a no-overwrite rooted directory rename and clean up
  with no-follow `remove_tree`.
- Archive downloads use a held `StorageRoot` for the initial/final
  `.download-state.json` snapshots, ownership-journal truncation and initial
  manifest rewrite. Existing range/resume, receipt-before-publication,
  cancellation and recovery tests pass.
- Archive generated player/runtime/launcher/license stages and final manifest
  writes remain path-based; those, shared locks, Windows/macOS behavior and weak
  filesystems are not covered by this slice.

Not covered: Windows ACL/junction/reparse-point behavior, macOS validation,
archive generated/final-manifest migration, shared/exclusive locks, in-place
writer policy, weak/removable/network filesystems, power-loss injection and
orphan cleanup. SH-07 remains Partial.

## Rooted archive generated and final publication

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **236 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- Generated player/runtime/launcher/license files are written to rooted stages,
  fsynced, hashed and journaled before rooted publication. Generated-file
  collision and inventory checks use the held archive root; recording/data-only
  inventory reads remain path-based.
- Final schema-1 and schema-2 manifests use rooted JSON temporary/replace
  publication. Existing generated-asset cancellation and journal recovery tests
  pass after updating the cancellation seam to the rooted inventory helper.
- Data-only symlink/out-of-contract cleanup remains path-based in this slice;
  shared locks, Windows/macOS behavior and weak filesystems remain uncovered.

Not covered: Windows ACL/junction/reparse-point behavior, macOS validation,
data-only cleanup migration, shared/exclusive locks, in-place writer policy,
weak/removable/network filesystems, power-loss injection and orphan cleanup.
SH-07 remains Partial.

## Rooted shared/exclusive locks

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **237 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- POSIX `file_lock` supports shared and exclusive modes; two shared holders
  coexist and an exclusive lock is refused while a shared lock is held.
  `file_lock_beneath` acquires the lock through a held `StorageRoot`, checks the
  locked inode after acquisition, and uses the rooted no-follow/hardlink-safe
  open.
- Archive downloads and importer publication use rooted exclusive locks. The
  archive contention test and rooted double-exclusive test pass; no importer
  contention test is claimed.
- Playback, export/verify-to-pack and other read-side shared-lock integration is
  not implemented; playback still relies on verified identities/hashes and its
  own lifecycle. Windows shared locks/ACL/junction, data-only cleanup, weak
  filesystems and in-place writers remain pending.

Not covered: playback shared-lock lifetime, Windows ACL/junction/reparse-point
behavior, macOS validation, data-only cleanup migration, weak/removable/network
filesystems, in-place writer policy and power-loss injection. SH-07 remains
Partial.

## Read-side shared locks

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **238 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- Downloaded archives use `.download.lock` as a per-recording barrier: writers
  hold it exclusively, while verify/pack and GUI/CLI playback hold it shared.
  `file_lock_beneath(..., shared=True, create=False)` opens an existing lock
  read-only; lockless imported snapshots remain readable without creating files.
  A missing lock with `.download-state.json` fails closed.
- `verify`/`pack` hold the shared lock across manifest snapshot, source
  verification and ZIP publication. GUI playback retains it until the playback
  server closes (the server close callback releases it); CLI playback retains it
  through `serve`. Windows currently uses a lockless read-side fallback because
  shared byte-range locks are not implemented there.
- Tests cover exclusive contention against verify/pack, shared/exclusive lock
  primitives and the existing archive/playback lifecycle. Windows shared-lock
  behavior, data-only cleanup, weak filesystems, in-place writers and crash
  injection remain uncovered.

Not covered: Windows ACL/junction and shared-lock semantics, macOS validation,
data-only cleanup migration, weak/removable/network filesystems, in-place writer
policy and power-loss injection. SH-07 remains Partial.

## Rooted data-only cleanup

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **239 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- `StorageRoot.listdir`/`walk` enumerate through the held directory descriptor
  and report symlinks as leaves without descending them. `fsync_directory`
  syncs affected parent directories best-effort.
- Data-only cleanup removes symlinks, special files and out-of-contract files
  through rooted unlink, inventories allowed files through rooted digest, and
  validates output-root names/types. Affected directories are fsynced before the
  schema-2 manifest is written.
- Existing data-only cleanup, orphan inventory, resume and cancellation tests
  pass; a rooted walk symlink regression test was added.
- Windows/fallback traversal is not race-resistant; Windows ACL/junction, weak
  filesystems, in-place writers and power-loss injection remain uncovered.

Not covered: Windows ACL/junction/reparse-point behavior, macOS validation,
weak/removable/network filesystems, in-place writer policy, hardlink policy for
recording reads and power-loss injection at every boundary. SH-07 remains
Partial.

## Read-side single-link policy

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **241 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- `open_regular`, `open_beneath` and `StorageRoot.open` reject files with
  `st_nlink != 1`; `file_identity` includes link count, and path-based
  `file_lock` rejects hardlinked lock leaves. Library metadata reads use the
  rooted bounded path with identity recheck.
- Verification, pack, import sources, playback and file hashing inherit the
  rejection. External hardlinked inodes remain unchanged in tests.
- Same-inode in-place writers, Windows ACL/junction, weak filesystems, crash
  injection and orphan cleanup remain uncovered.

Not covered: Windows/macOS filesystem semantics, weak/removable/network
filesystems, same-inode mutation after open, power-loss injection and orphan
cleanup. SH-07 remains Partial.

## Archive crash-temporary recovery

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **244 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- A completed archive with exact root crash temporaries resumes under the
  exclusive archive lock, removes the temporaries through `StorageRoot`, and
  verifies cleanly. Symlinked/near-miss names remain fail-closed.
- Broader orphan cleanup for transfer stages, importer/upload staging, pack
  temporaries and player cache remains pending; Windows/weak filesystems,
  in-place writers and power-loss injection are not covered.

SH-07 remains Partial.

## Rooted player, upload and launch writes

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **244 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- GUI upload temps are created and cleaned through a held/reopened rooted
  library; only a request-created temp is removed, and a swapped/symlinked root
  fails closed. Player-cache preparation uses a rooted lock, private temp
  directory, exclusive writes and rooted directory/file preservation; launch
  and access HTML files use rooted exclusive creation.
- Player-cache verification reads, same-inode writers, Windows/weak filesystems
  and broader crash/orphan cleanup remain uncovered.

Not covered: path-based cache verification under root swap, same-inode mutation,
Windows ACL/junction, weak filesystems and power-loss injection. SH-07 remains
Partial.

## Crash-safe application work cleanup

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **248 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- Archive `.transfer` JSON temps, generated stages and receipt-less parts are
  removed under `.download.lock`; receipts, paired parts and unknown names are
  preserved. Importer staging `.import-<16hex>` is cleaned under `.import.lock`.
  GUI startup removes exact `.import-upload-<16hex>.zip` orphans older than 24
  hours; recent files are preserved. Player
  preparation uses `preparing-<sha>-<token>` and cleans current-sha stages under
  the player lock.
- Tests cover cleanup and preservation for archive, importer, upload and player
  namespaces. User-destination pack partials, Windows/weak filesystems,
  same-inode writers, path-based player cache verification and power-loss
  injection remain uncovered.

SH-07 remains Partial.

## Rooted player matching and private-create cleanup

Date: 2026-12-08. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **252 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- Player freshness verification walks and hashes through the held cache root;
  a root rename/symlink swap cannot redirect it. Failed `open_private("xb")`
  post-create validation removes only the created regular single-link leaf.
- Tests cover root-swap verification and failed exclusive-create cleanup.
  Downstream path-based player inventory/hash reads, full same-inode mutation,
  Windows/weak filesystems and power-loss injection remain uncovered.

SH-07 remains Partial.

## GUI extracted-folder path import

Date: 2026-12-09. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **254 tests passed**, with no skips.
- Direct frontend and i18n runs: **34 contracts passed**.
- The authenticated `/api/import-folder` route imports an absolute extracted
  folder through the validated importer, rejects relative/missing/symlinked/
  inside-library paths, and preserves a same-named library entry. The GUI adds
  a localized folder-path input; this is not a native picker.
- Native folder picker, trusted/authenticated opener, Windows/macOS path
  semantics and default data-only activation remain uncovered.

SH-01 remains Partial.

## Production release governance

Date: 2026-12-09. Documentation-only SH-09f slice; no tag, release, deployment or
workflow was created.

- Defined approval roles, evidence-pack contents, SH-07 residual-risk acceptance,
  retention periods, final independent review and tag/publication preconditions
  in [release governance](release-governance.md).
- Targeted workflow contract tests: **7 passed** (`python3.11 -B -m unittest
  tests.test_workflows`).
- Clarified that `SHA256SUMS` covers four payload files and that repository
  settings are not enforced by the workflow.
- SH-09 remains Partial; executing the governance and completing a production
  release remain pending.

## Path-based lock denial

Date: 2026-12-09. Linux, CPython 3.11.13.

- Full Python suite: **255 tests passed**. Targeted locking suite: **5 tests
  passed**.
- A mocked denied open through the path-based `file_lock` helper raises the
  application's fail-closed `ArchiveError` instead of leaking `PermissionError`.
  Production lock paths already used the rooted helper's mapping.
- Native two-user API/playback/access-file probes were not executed because the
  environment has no passwordless privilege escalation for creating test users.
  SH-02 remains Partial.

## Native Linux cross-user isolation

Date: 2026-12-09. Linux, CPython 3.11.13, dedicated `bbb-iso-owner`/`bbb-iso-outsider` accounts.

- Full Python suite: **257 tests passed**. Native isolation suite: **2 tests
  passed** using the dedicated `bbb-iso-outsider` account via `sudo -n -u`.
- `bbb-iso-outsider` received 403 for API requests without a token, 404 for a
  guessed playback capability, could not read the owner's 0600 access file or
  0700 library, could not open the owner lock, and could not read the owner's
  `/proc` environment or descriptors. Owner API/playback positive controls
  passed.
- The suite skips when the dedicated accounts or passwordless `sudo -n -u` are
  unavailable. Windows/macOS native checks and full browser recovery remain
  uncovered.

SH-02 remains Partial.

## Caption, poll and media fixtures

Date: 2026-12-09. Linux, CPython 3.11.13 and Node.js 22.23.2.

- Full Python suite: **258 run: 256 passed, 2 skipped**. The two native
  cross-user tests skipped because the temporary test accounts were removed.
- Direct frontend and i18n runs: **34 contracts passed**.
- Added caption/poll/media parser and path-policy fixtures, including unsafe
  locales, redacted external references, VTT header handling and filename
  lookalikes.
- Browser rendering assertions, malicious media fixtures, Trusted Types,
  Firefox/Safari and real BBB remain uncovered.

SH-06 remains Partial.

## Poll and caption browser fixture

Date: 2026-12-10. Linux, Chrome headless, CPython 3.11.13.

- Generated the sanitized fixture and ran:
  `node tools/browser_smoke.mjs --archive ... --profile ... --output ... --python python3.11 --expect-content-policy --expect-sanitized`.
- Browser smoke passed: poll question rendered as escaped text (React text node),
  no injected elements/event attributes/sentinel, no external requests;
  existing notes/chat/presentation checks passed.
- A malicious-looking caption cue is present in the fixture; caption track
  activation and rendered-cue assertions were added later in Delivery 41. This
  section records the poll-only milestone. Trusted Types, Firefox/Safari and
  real BBB remain uncovered.

SH-06 remains Partial.

## Malformed media rejection and cleanup

Date: 2026-12-09. Linux, CPython 3.11.13.

- Full Python suite: **261 run: 259 passed, 2 skipped** (native cross-user
  accounts removed). Targeted archive tests passed for HTML/SVG disguised as
  WebM/MP4, an HTML body containing `ftyp`, empty WebM, a valid MP4 and an MP4
  with a leading free box. Invalid media leaves an incomplete download with no
  retained file; valid MP4 is accepted.
- Trusted Types, Firefox/Safari and real BBB remain uncovered.

SH-06 remains Partial.

## Caption track browser assertion

Date: 2026-12-10. Linux, Chrome headless, CPython 3.11.13.

- Generated the sanitized fixture and ran the browser smoke with
  `--expect-content-policy --expect-sanitized`.
- Browser smoke passed: the video.js `es` caption track was activated, its cue
  was parsed, and the rendered cue remained inert with no active elements,
  event attributes, sentinel or external requests.
- Trusted Types, Firefox/Safari and real BBB remain uncovered.

SH-06 remains Partial.

## Firefox browser smoke

Date: 2026-12-10. Linux, Firefox 136.0, geckodriver, CPython 3.11.13.

- Ran `node tools/browser_smoke_firefox.mjs --archive ... --profile ... --output ... --python python3.11`.
- Firefox smoke passed: standalone player loaded, poll text escaped, caption cue
  rendered inert, presentation visible, no sentinel and no external resource
  requests reported by `performance` timing (not a network trace; an
  auto-fetching external payload is still not exercised).
- Headless Firefox reported `mediaReady=0`; media decode was not used as a pass
  condition. Safari and real BBB remain uncovered.

SH-06 remains Partial.

## Trusted Types feasibility probe

Date: 2026-12-10. Linux, Chrome 151 headless, CPython 3.11.13.

- Ran the Chrome smoke with `--probe-trusted-types`. The probe injects
  `require-trusted-types-for 'script'` into the document response without
  changing production CSP.
- Enforcement reached the page: the smoke recorded **6 TrustedHTML assignment
  violations** on the synthetic fixture and playback did not reach the expected
  state. This is not a passing player result; it is evidence that strict Trusted
  Types needs player changes. A default-policy/allowlist route was not tested.
- Baseline without the probe passed. Full Python suite: **261 run: 259 passed,
  2 skipped**; frontend/i18n: **34 passed**.
- Decision: defer strict Trusted Types enforcement. Safari and real BBB remain
  uncovered.

SH-06 remains Partial.

## Bounded caption and poll JSON validation

Date: 2026-12-10. Linux, CPython 3.11.13.

- Full Python suite: **264 run: 262 passed, 2 skipped**.
- Added bounded JSON validation for caption and poll documents, including
  duplicate locale rejection, finite-number checks (including `1e309`) and
  answer shape checks. Full synthetic caption/poll fixtures are accepted.
- Delivery 45 adds importer/play revalidation; broader schemas, canonical
  Unicode/case/bidi identity, XML/TLdraw bounds and fuzzing remain uncovered.

SH-08 remains Partial.

## Import and playback document revalidation

Date: 2026-12-10. Linux, CPython 3.11.13.

- Full Python suite: **266 run: 264 passed, 2 skipped**.
- Import rejects a hash-consistent but structurally invalid declared document
  before publication. Playback rejects a tampered declared document after
  manifest hashes are updated to match.
- Broader schemas, canonical identity, fuzzing and XML/TLdraw bounds remain
  uncovered.

SH-08 remains Partial.

## Canonical path identity

Date: 2026-12-10. Linux, CPython 3.11.13.

- Full Python suite: **268 run: 266 passed, 2 skipped**.
- Added shared NFC/casefold path identity and bidi/C1 rejection; ZIP and folder
  imports reuse manifest alias checks. A ZIP with a malformed declared document
  is rejected without publication or staging residue.
- Broader exact schemas, fuzzing and XML/TLdraw bounds remain uncovered.

SH-08 remains Partial.

## Canonical fuzzing and ZIP aliases

Date: 2026-12-10. Linux, CPython 3.11.13.

- Full Python suite: **272 run: 270 passed, 2 skipped**.
- Seeded path/document fuzz cases and NFC/NFD/case ZIP aliases reject with
  `ArchiveError`, no published recording and no staging residue.
- Broader exact schemas and XML/TLdraw bounds remain uncovered.

SH-08 remains Partial.

## Release attestation workflow

Date: 2026-12-04. Linux, CPython 3.11.13, Node.js 22.23.2, and GitHub CLI.

- Full Python suite: **217 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**.
- `.github/workflows/release.yml` is triggered only by `v*` tags and has
  separate build, attestation and publication jobs. Build has read-only
  permissions and runs tests, a clean `--require-clean` build, SCA gates,
  dependency evidence and `--verify`; attestation alone receives OIDC and
  `attestations: write`; publication alone receives `contents: write` and uses
  `gh release create --verify-tag`.
- All actions are pinned by full commit SHA; the workflow checks the tag,
  `GITHUB_SHA`, and a clean worktree. `actions/attest-build-provenance` signs
  keyless provenance over the release files through GitHub OIDC/Sigstore; no
  signing key or long-lived secret is stored in the repository.
- The workflow was exercised with the test tag `v0.0.0` at commit
  `4d6cd84e97fc590a169fdd879f198fcf82087b48`. The build, attestation and
  publication jobs completed; every release and evidence asset was verified
  with `gh attestation verify` using repository, signer workflow, source tag,
  source digest and `--deny-self-hosted-runners`.
- Verification output confirmed SLSA provenance v1, the expected GitHub source
  repository/owner, `refs/tags/v0.0.0`, the release workflow SAN regex, the
  GitHub Actions OIDC issuer and GitHub-hosted runner policy for all nine
  assets. Artifact digests included: `pyz` `5ef4f9…0481`, `zip` `6e59c2…9b6f`,
  application SBOM `945c17…42da`, provenance `fea949…b001`, `SHA256SUMS`
  `fecc9c…cde9`, build dependency SBOM `9765a8…b550`, build SCA report
  `2772d1…f01f`, runtime dependency SBOM `9765a8…b550`, and runtime SCA report
  `4aca49…542f`.
- `(cd release-dist && sha256sum -c SHA256SUMS)` matched the four payload files,
  and `tools/package_app.py --verify release-dist` passed. The test release is
  evidence only; it is not a production release.

Not covered: production release approval/retention policy, remaining build-only
SCA exceptions/remediation, player rebuild reproducibility, Firefox/Safari/real
BBB and clean-machine release installation. SH-09 remains Partial.

## Dependency evidence and CI policy

Date: 2026-12-03. Linux, CPython 3.11.13, and Node.js 22.23.2. These are
pre-SH-09d results; current lock and audit results are in the Build-chain SCA
remediation section above.

- Full Python suite: **217 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**.
- The reviewed player package lock and package metadata are tracked and their
  hashes are recorded in `tools/player-lock.json`; packaging verifies the source
  archive, embedded lock and tracked lock before release evidence is generated.
- `tools/supply_chain.py` emits a deterministic SPDX inventory for all 1,769
  lock entries (including duplicate versions and build/optional scopes) with
  declared license expressions or `NOASSERTION`, npm purls and integrity
  comments. At that time the lock removed five prior findings and the full
  build-chain report had 1 critical, 3 high, 2 moderate and 1 low finding.
- SCA was fail-closed in CI: the runtime audit (`--omit=dev`) was clean; the
  full build-chain audit had 1 critical, 3 high, 2 moderate and 1 low finding
  after that lock update, all suppressed by exact build-only exceptions with
  owner and expiry (`tools/sca-exceptions.json`). Counts can vary with the npm
  advisory cache. Delivery 18 replaced these exceptions and the affected
  dependency graph.
- The CI workflow uses SHA-pinned actions, read-only permissions, fixed runner
  and tool lines, full Python/Node tests, two `--require-clean` package builds
  compared byte-for-byte, `--verify`, runtime/build SCA gates and dependency
  evidence. Workflow policy tests check action pinning, permissions, release
  job separation, tag checks, clean builds and the absence of
  `pull_request_target`/write-all/secrets inheritance.

Not covered in that earlier slice: a real tagged release and independent
verification of its attestation, key custody, then-remaining build-only SCA
remediation, player rebuild reproducibility, Firefox/Safari/real BBB and
clean-machine release installation. Delivery 15 subsequently validated a test
tag; production approval/retention and the remaining items still apply.
Delivery 18 later removed the build-only SCA exceptions, rebuilt the player and
passed independent CI for that pin. SH-09 remains Partial.

## SVG/TLdraw content policy

Date: 2026-12-03. Linux, CPython 3.11.13, Node.js 22.23.2, Google Chrome and
FFmpeg.

- Full Python suite: **217 tests passed**, with no skips.
- The player was rebuilt with the `sh06b2-content-policy-v1` overrides. The
  source tar, override manifest, player metadata, lock, bundle and application
  pin agree on revision, adaptation and override digest; bundle/pin also agree
  on size and SHA-256. `tests/test_player_overrides.py` hashes every declared
  override in the source archive.
- Resource URLs go through a positive allowlist before the standalone
  `NO_ROUTER` return. Internal documents, `presentation/` images and polls,
  `thumbnails/`, media, and `caption_<locale>.vtt` are accepted; schemes,
  protocol-relative/absolute paths, encoded/backslash traversal, query/fragment
  suffixes and unknown names are rejected. Annotation styles use a
  property/value allowlist; poll paints use the same color/length policy.
  TLdraw embed/bookmark/image/video/group and unknown shapes, plus URL/src/href/
  assetId/meta keys, are dropped before the renderer.
- Two synthetic fixtures mutate complete recordings directly after download and
  update manifest hashes: `content-unsafe-svg` replaces the annotation style
  with URL/position/display plus safe stroke properties; `content-unsafe-tldraw`
  injects an external
  TLdraw URL and embed shape. Chrome verified that no unsafe recording URL/style
  reached `#presentation`, no iframe or unsafe link appeared, and no external
  request occurred. Both fixtures retained a valid visible annotation after
  policy filtering.
- The existing notes/chat sanitizer fixture still passes. Normal SVG/TLdraw
  smoke runs were not a stable CI signal on this host: repeated Chrome attempts
  produced intermittent CDP navigation and media-playback timing failures.
  Results are therefore manual and do not claim Firefox/Safari.

Not covered: malicious captions/polls/media fixtures, Trusted Types, Firefox/
Safari, real BBB 2.3–4.0, cross-origin isolation, reply browser coverage and
byte-reproducible player rebuilds. SH-06 remains Partial.

## Reproducible application packaging and local supply-chain evidence

Date: 2026-12-03. Linux, CPython 3.11.13, and Node.js 22.23.2.

- Full Python suite: **199 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**.
- Two independent application builds produce byte-identical `.pyz`, launcher
  ZIP, SBOM, provenance and `SHA256SUMS`. ZIP entries are sorted, stored,
  timestamped `1980-01-01`, carry fixed Unix modes and exclude duplicate names.
- The launcher's embedded `.pyz` is byte-identical to the verified application
  `.pyz`; checksums cover
  `.pyz`, ZIP, SPDX SBOM and build record; verification rejects tampered
  artifacts and pre-existing output is preserved.
- The SBOM covers all 31 application archive files, the opaque pinned player
  bundle and its five asset packages, and external CPython. It explicitly records
  that player npm transitive dependencies are not enumerated.
- The build record is deterministic and declares `signature: none`,
  `trust_anchor: none`, `sca: not-run`, `ci: not-run` and pending player rebuild.
  `--require-clean` verifies every release input against its Git `HEAD` blob
  (including `assume-unchanged` changes) and is available for release builds;
  local dirty builds record their state.
- Verification rejects nested extra files, symlinks and launcher members outside
  the exact six-entry inventory. Failed staging is removed, hardlinked application
  sources are rejected, and the existing distribution test passes offline with
  an empty `PATH`.

Not covered in that earlier slice: external signing/trust anchor, key custody,
dependency vulnerability/license SCA, CI isolation, player rebuild
reproducibility, complete player-build dependency SBOM, cross-platform
filesystem/build reproducibility, security policy and public verification. Delivery 14 subsequently added a tracked dependency inventory, runtime/build
SCA gates and CI; Delivery 15 added and validated keyless release attestations with test tag
`v0.0.0`. Production release approval/retention, player rebuild reproducibility
and residual build-only remediation remain. Local checksums/provenance alone do
not establish authenticity.
SH-09 remains Partial.

## Verified consumption and durable metadata

Date: 2026-12-02. Linux, CPython 3.11.13, and Node.js 22.23.2.

- Full Python suite: **191 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**.
- `open_beneath` traverses POSIX directory descriptors with `O_NOFOLLOW`, opens
  leaves non-blocking, and rejects symlinked components, FIFOs and non-regular
  files. Tests cover descriptor traversal and special files; `load_manifest` on
  a FIFO is exercised in a subprocess with a timeout.
- `pack` uses one validated manifest snapshot, hashes every member while writing,
  writes the snapshot bytes as `manifest.json`, verifies the completed stored ZIP,
  and publishes a synced unique temporary with a no-overwrite hard link. Tests
  mutate a member after verification, replace the on-disk manifest after the
  snapshot, force a final verification failure, and assert no destination or
  temporary survives a failed export. `pack` no longer requires the source tree
  to be writable; shared cross-process locks remain SH-07.
- Playback data and player assets are bound to verified identities/hashes. Tests
  cover the GUI snapshot branch with a real `os.replace` inode replacement, the
  hash fallback branch, missing expected hashes, a tampered bootstrap index, and
  data/player replacement with symlinks and FIFOs; requests return 404 without
  serving external or changed bytes and without blocking a handler. Hashes are
  checked on first access, not per Range. The player cache is checked against the
  pinned bundle before use.
- Import opens ZIP/folder sources through the descriptor-safe readers, copies and
  hashes under the shared budget, syncs staged files and the normalized manifest,
  and publishes under a library lock with existing-target refusal. JSON metadata
  uses unique synced temporaries; transfer receipts and ownership journal
  entries are synced before publication.
- Tests cover import special files, existing-target refusal, synced temporary
  cleanup, lock symlink rejection, pinned player-cache hashes, final ZIP
  verification failure and the full suite above.

Not covered: native Windows ACL/reparse-point/junction semantics, descriptor-
relative write paths, shared/exclusive playback and import locks, hardlink and
in-place writer races, weak/removable/network filesystems, power-loss injection
at every filesystem boundary, and real cross-user contention. An actor with write
access to the same user's library can still modify data in place while a
descriptor is open; the implementation detects replacement/identity changes and
fails closed for covered paths but does not claim authenticity (SH-05/SH-09).
Directory sync is best-effort on platforms/filesystems that do not support it.
SH-07 remains Partial.

## Experimental CLI importer

Date: 2026-12-02. Linux, CPython 3.11.13, and Node.js 22.23.2.

- Full Python suite: **172 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**.
- V1 and V2 ZIPs and extracted folders import only allowlisted data; V1 is
  normalized to schema 2 and its embedded player/runtime/launchers/LICENSE/index
  are not copied or executed. An imported V1 recording plays through the GUI
  application player.
- ZIP validation rejects traversal, symbolic links, duplicate canonical names,
  extra data outside the manifest, unsupported compression methods, unsafe
  compression ratios, excessive sizes/counts, invalid hashes, incomplete
  packages and unsupported V2 contracts. Automated tests cover traversal,
  symlink, duplicate, extra data, unsupported method, resource/path budgets,
  hash mismatch, manifest metadata errors, incomplete and unsupported contracts.
  Encryption and ratio/size limits are implemented and were checked manually;
  encryption has no automated fixture because the standard library cannot create
  one.
- Folder import rejects symbolic links and special manifests, and copies data
  with size/hash verification. The shared budget enforces resource count and
  path length/depth. Staging is private, entries are published atomically under a
  new random identifier, and failures leave no `Recording-*` or `.import-*`
  residue. Generated V1 runtimes are tested to include the importer module and
  start without a `ModuleNotFoundError`.
- The importer is CLI-only and experimental; GUI upload/path selection, trusted
  signatures and migration policy are not covered. Chrome is not required for
  this CLI-only slice.

Not covered at that time: GUI ZIP upload or folder picker, duplicate-import/dedup
policy, historical player profiles, real BBB 2.3–4.0 archives, Firefox/Safari,
Windows/macOS symlink/ACL semantics and archive authenticity. Delivery 20 later
added experimental GUI ZIP import; folder picker, dedup, authenticity and the
other items remain pending. SH-01 remains Partial.

## Data-only CLI producer

Date: 2026-12-02. Linux, CPython 3.11.13, and Node.js 22.23.2.

- Full Python suite: **161 tests passed**, with no skips.
- Direct frontend and i18n runs: **31 contracts passed**, including data-only
  library labels and the disabled export action.
- `download --data-only` does not call `ensure_player`, does not write a player,
  runtime, launchers or LICENSE, and produces a valid schema-2 manifest with
  `exporter_version` and `data_contract`.
- V2 packing contains only `manifest.json` and recording data; V1 packing
  remains V1. Files outside the recording-data allowlist are removed and recorded
  as an issue; the V2 result is incomplete rather than complete. Allowed data
  files already present are added to the inventory. Failure to remove an
  out-of-contract file, an unexpected root entry, or a symlink removal failure
  aborts without writing a complete manifest. V1-to-V2 and V2-to-V1 resume
  attempts fail without converting or relabeling the existing output.
- CLI tests confirm `--data-only` is opt-in and the default remains V1. GUI tests
  confirm data-only recordings are labeled, in-app ZIP export is refused by both
  the button and `/api/export`, and playback continues through the application
  player.
- A full Chrome run for the new V2 producer was not completed on this host; the
  GUI read path was independently loaded for V1/V2 in Chrome before this
  producer change, and the current data-only library behavior is covered by
  Python/Node contracts.

Not covered: GUI download opt-in, trusted ZIP/folder opener, migration,
default data-only activation, real BBB 2.3–4.0, historical player profiles,
Firefox/Safari and native platforms. Download/export still default to V1 and
legacy launchers remain executable if run directly. SH-01 remains Partial.

## Data-only playback read path

Date: 2026-12-02. Linux, CPython 3.11.13, Node.js 22.23.2, and Google Chrome
151.0.7922.108.

- Full Python suite: **154 tests passed**, with no skips.
- Direct frontend and i18n runs: **30 contracts passed**, including the
  localized `unsupportedContract` key.
- Manifest tests accept schema-2 data-only packages and reject player metadata,
  runtime/launchers, `index.html`, player assets, executable data types, and
  unexpected data paths such as `presentation/*.py` or `.exe`. Schema 1 remains
  readable.
- Playback tests demonstrate that a coherent modified V1 embedded player is
  ignored, a modified selected data file is rejected, V2 data-only packages play
  through the application player, data outside the known recording allowlist is
  not served, and an unsupported V2 contract fails with `unsupportedContract`.
- Server tests cover separate data/player roots, player-over-data precedence,
  public player assets, capability-only data, HTML/JS inertness, the legacy
  launcher rejecting schema 2, and the existing lifecycle/header contracts.
- The Chrome smoke for this new multi-root path could not be completed on this
  host: headless Chrome timed out at `Page.navigate` before any check even
  though `/` was served correctly over HTTP. The prior playback-surface smoke
  passed for SVG/TLdraw v1/v2; no final browser claim is made for the new GUI
  read path.

Not covered: the opt-in V2 producer/export, trusted ZIP/folder opener,
migration UX, default data-only activation, archive/player signatures, a real
BBB 2.3–4.0 matrix, Firefox/Safari and native platforms. V1 recordings use the
current application player; recordings that require a different historical
player profile are not mapped by a catalog yet and may fail. Download/export
still produce schema 1 by default and legacy archive launchers remain executable
if run directly. SH-01 remains Partial.

## Playback lifecycle and content

Date: 2026-12-02. Linux, CPython 3.11.13, Node.js 22.23.2, and Google Chrome
151.0.7922.108.

- Full Python suite: **148 tests passed**, with no skips.
- Direct frontend and i18n runs: **30 contracts passed**, including the
  localized `playbackLimit` key.
- Server tests cover CORP/COOP/XFO and Fetch Metadata on the shell, bootstrap,
  data, assets and errors; cross-site rejection for data/assets/bootstrap/errors;
  activity heartbeat, release, cross-site rejection and multiple leases;
  heartbeat cancellation of release grace; idle expiration; and a
  wrong-capability or cross-origin activity request.
- Content tests cover inert recording HTML/CSS (including `.shtml`, non-ASCII
  filenames and disposition), blocked recording JavaScript/module/WebAssembly
  types, public player JavaScript, and the `script-src 'none'` data CSP for HTML
  and SVG.
- App tests assert the default four-player limit, exercise it with a smaller
  override returning HTTP 503 `playbackLimit` with `Retry-After`, and verify
  reuse after an idle server closes and is pruned.
- Chrome passed for SVG, TLdraw v1 and TLdraw v2 with the new headers, data CSP,
  heartbeat bootstrap and refresh. It reported zero external requests, failed
  resources, loading failures, or security errors.
- Idle and release are exercised with injected sub-second timeouts in Python; a
  browser was not left idle for the production 120 seconds, and tab-close
  release was verified through the endpoint and the refresh/release beacon path,
  not a long-running Chrome idle wait.

Not covered in that earlier delivery: strict DOMPurify configuration, global
style or external-link scoping, Trusted Types, malicious notes/chat/SVG/TLdraw/
captions/polls/media fixtures, Firefox/Safari, real BBB 2.3–4.0, Windows/macOS
ACLs, a real local attacker, and archive/player authenticity. Delivery 12
subsequently added the notes/chat sanitizer and safe-link policy; SVG/TLdraw
style and URL policy, Trusted Types, other malicious fixtures and the browser
matrix remain SH-06b2/SH-06. SH-06 remains Partial.

## Playback capability

Date: 2026-12-01; revalidated 2026-12-02. Linux, CPython 3.11.13, Node.js
22.23.2, and Google Chrome 151.0.7922.108.

- Full Python suite: **139 tests passed**, with no skips.
- Direct frontend and i18n runs: **30 contracts passed**.
- Server tests cover a public `/` shell without the capability, a public
  bootstrap script, exact-capability data access, missing and wrong credentials,
  non-ASCII capability paths, public player-kind assets with and without the
  prefix, the shared `playback_public_assets` classifier, the CLI `play()`
  selecting only player-kind assets, distinct capabilities per server, Range/HEAD,
  traversal and symlink rejection, path-free errors, private access-file
  permissions, and a real media disconnect.
- App tests cover a fragment-bearing `/api/play` URL, a capability distinct from
  the GUI launch capability, data refusal without the prefix, bootstrap and data
  access with it, a recording file under `offline-assets/` remaining private,
  two recordings receiving different capabilities, and reuse of an existing
  playback.
- Chrome loaded SVG, TLdraw v1, and TLdraw v2 synthetic archives through the
  private access file with the final public/private classifier. The smoke
  verified that the fragment was cleared, the capability was in playback-origin
  sessionStorage, refresh restored it, `document.baseURI` used the capability
  prefix, and media, screenshare, seeks, SVG/TLdraw annotations, and fonts
  rendered with zero external requests, failed resources, or security errors.
  The browser run was repeated successfully after the host recovered from disk
  exhaustion and an unrelated memory-leaking process.
- The CLI printed only the base URL and access-file path; the access file was
  owner-only on POSIX. Capabilities were redacted from smoke failures and
  security diagnostics.

Not covered here: idle expiration, release, concurrent-player limits and
CORP/Fetch Metadata are covered by the playback lifecycle validation above.
Malicious player or recording content, Firefox/Safari, Windows/macOS ACL
behavior, tab duplication or session restore, and a real local attacker remain
open. The capability appears in data URLs and the DOM base, so it is visible
to browser developer tools; a local native client that only knows the port
cannot obtain it. The public/private classification trusts the archive
manifest's `kind`; a malicious unauthenticated archive could relabel recording
data as player. That remains an SH-01 archive-trust issue; app and CLI use the
same classifier. SH-02 remains Partial.

## Local HTTP service bounds

Date: 2026-12-01. Linux, CPython 3.11.13, and Node.js 22.23.2.

- Full Python suite: **127 tests passed**, with no skips.
- Direct frontend and i18n runs: **30 contracts passed**, including the
  localized `playbackBusy` key.
- HTTP service tests cover slow-header and slow-body drip against the absolute
  deadline, idle connections, connection flood with capacity recovery, a real
  media client disconnect during streaming, a blocked handler during
  `server_close()`, omission of the `Server` header on success and error
  responses, and sanitized unexpected-handler output with no traceback or local
  path.
- Playback tests cover reuse without rehashing, single-flight for concurrent
  requests for the same recording, `/api/status` remaining responsive while
  verification is blocked, waiter timeout, error propagation to waiters, and
  exhaustion of the verification slots returning HTTP 503 with `Retry-After: 1`
  and `playbackBusy`.
- No browser run was required for this backend-only change; the localized error
  key is covered by the JavaScript contracts.

Reusing an existing playback server avoids repeated hashing; the later SH-07b
slice binds served data/player descriptors to verified identities and pins the
player cache. Library scanning and
per-client rate limiting are outside this slice. Exact kernel backlog behavior,
Windows/macOS execution, real local-attacker contention, and a long-running
media reader after listener shutdown were not exercised. Handler threads are
daemons and may finish asynchronously after `server_close()`; process exit
terminates them. An in-flight playback verification during application close
remains a lifecycle edge case for SH-06.

## Privacy and sharing guidance

Date: 2026-12-01. Linux, CPython 3.11.13, Node.js 22.23.2, and Google Chrome
151.0.7922.108.

- Full Python suite: **114 tests passed**, with no skips.
- Direct frontend and i18n runs: **29 contracts passed**. New contracts require
  privacy keys in all three languages with matching placeholders, require every
  privacy key to be referenced by the interface, verify the native
  `details`/`summary` structure, and verify that generated ZIP actions reference
  the visible metadata warning.
- Headless Chrome loaded the application through its private access file. The
  privacy panel rendered as a native `details` element with eight guidance
  items, and the visible ZIP hint was present in Spanish, the browser's selected
  language. There were no JavaScript exceptions, CSP or log errors, external
  requests, or horizontal overflow at 1440, 390, and 320 pixels with the panel
  open. Screenshots were temporary and are not repository artifacts.
- The change adds no API, backend, telemetry, remote-content, shared-storage
  detection, or completed-data deletion behavior.

English and Portuguese wording and placeholders are covered by translation
contracts, including representative checks that translated privacy guidance
differs from English; those languages did not receive a separate real-browser
rendering run. Shared or synchronized folder detection, safe deletion, and
retention controls remain unimplemented, and Windows/macOS behavior was not
executed. SH-11 remains Partial.

## Operation budgets and cancellation

Date: 2026-12-01. Linux, CPython 3.11.13, Node.js 22.23.2, and Chrome.
The [resource contract](resource-limits.md) records the exact profiles, sample
measurements, accounting rules, and remaining limitations.

- Full Python suite: **113 tests passed** with no skips, including a packaged
  app running outside the repository without build tools.
- Direct frontend and i18n runs: **27 contracts passed**. They cover scoped
  cancellation, worker acknowledgment, URL preservation, approval/refusal of
  one-operation larger limits, tab ownership, and all three languages.
- Shared four-worker byte accounting, disk-reserve failure, dependency chains,
  404 candidate counts, duplicate references, metadata bounds, and conservative
  resume accounting were checked with synthetic fixtures and small limits.
- Actual blocked HTTP headers, missing-length bodies, and a TLS handshake
  interrupted on cancellation; a stalled body interrupted on the absolute
  deadline. The tests require completion within 1.5 seconds. Eight stuck DNS
  attempts returned under their operation deadlines with at most four resolver
  workers. Socket-monitor tests prohibit OS file-descriptor duplication.
- Cancellation before the first generated-file write, during initial state and
  manifest snapshots, and after generated-file publication preserved resumable
  state. Receipt/journal recovery refuses modified unowned content.
- Export tests cover aggregate limits, stored members, private permissions,
  working-file exclusion, total entries regardless of their manifest kind labels,
  and removal of cancelled new ZIPs.

After the full suite, the final total-entry cap was verified with **15 targeted
tests passed** (operation limits, distribution, and CLI), including the new
kind-label regression. The reviewer independently passed that regression too.
Python syntax for 47 source/test/tool files, 22 local Markdown links, JavaScript
syntax, and diff whitespace were checked. The refreshed zipapp's 28-file
application inventory matches source bytes, includes the limits module, and
excludes agent/skill artifacts; the launcher ZIP embeds that exact application.

Chrome used a synthetic server and a deliberately small standard byte budget.
It cancelled an active read, retained the recording URL, retried, reached the
budget, approved larger limits plus fresh network consent, and completed the
download. A new export returned to standard limits and required its own larger
profile approval before succeeding. Watch opened isolated playback.
English, Spanish, and Portuguese states were captured at 1,440, 390, and 320
pixels without horizontal overflow; no JavaScript exceptions or CSP errors
were reported. The CDP harness timed out while navigating file-to-HTTP; the
successful run read the private launch file and navigated directly to its
authenticated URL. The launch mechanism itself is unchanged by this delivery.

The independent read-only reviewer ran **22 targeted Python tests**, the Node
contracts, and diff whitespace checks. No blocking findings remained after the
fixes. Its remaining recommendation about abrupt-termination JSON temporaries
is documented in the resource contract and SH-07; it is not represented as solved.
Native Windows/macOS, real disk exhaustion, power-loss transactions, larger
legitimate recordings, and detailed recording parser complexity remain pending.

## Download network policy

Date: 2026-12-01. Linux, CPython 3.11.13, Node.js 22.23.2, and Chrome were used.
The updated GUI and CLI use the same per-job network policy, including retries
and resumption. The implementation freezes validated numeric DNS answers instead
of resolving again on each connection or redirect.

Network regressions cover public HTTPS, RFC1918/ULA/loopback approval, exact
origin and approval reason, mixed DNS answers, private DNS changes after an
HTTP-only prompt, IPv4-mapped IPv6, special/transition exclusions, peer checks,
no second resolution, disabled environment proxies, and rejection of file/FTP/
data protocols before a built-in handler can run. Local HTTP tests verify that
same-origin redirects work and cross-port redirects make no target request.
An actual IPv6 loopback transfer passed without skipping on this host.

A temporary certificate generated by the installed OpenSSL executable was used
for real TLS handshakes. Untrusted certificates and a trusted certificate with
the wrong hostname failed before an HTTP request. A trusted certificate for the
original hostname succeeded while connecting to a pinned numeric IP; server-side
observations confirmed SNI. This test adds no application dependency.

Chrome exercised the private-file bootstrap, unauthenticated API denials,
refresh, language change, declining network approval with an unchanged library,
accepting approval, synthetic download, ZIP export, and isolated playback.
It reported two confirmation dialogs and no JavaScript exceptions or CSP errors.
The 24 dependency-free JavaScript contracts also passed, including localized
confirmation in English, Spanish, and Portuguese and cancellation without a
second download request.

Only `metadata.xml` from one previously authorized real BBB sample was fetched
over HTTPS with the new policy and parsed successfully. It was kept in a
temporary directory; no recording names or URLs were added to reports or Git.
This check is not a repeat of full playback or the BBB version matrix.

The independent reviewer ran targeted Python network, HTTP, TLS, and Range tests
and all JavaScript contracts. A recommendation to make special-purpose ranges
explicit was applied. The reviewer reported no remaining blocking or recommended
findings in the reviewed code. Full-suite and Chrome evidence belongs to the
implementer rather than an independent repeat.

Native Windows/macOS networking, proxy-required environments, full real-sample
revalidation, and arbitrary routing changes remain outside this evidence.
At this earlier checkpoint, per-job deadlines, aggregate budgets, cancellation,
and OS resolver timing were still open. The later delivery above adds bounded
waiting and cancellation without claiming it can kill an OS resolver call.

Final checks:

- `python3.11 -B -m unittest discover -v`: **93 tests passed**, with no skips.
- `node --test tests/frontend.test.cjs tests/i18n.test.cjs`: **24 contracts passed**.
- JavaScript syntax, Markdown local links/anchors, and diff whitespace passed.
- A fresh zipapp was packaged with the network module and compared against the
  current application inventory; no agent or skill artifacts were present.

## Localized security hardening

Date: 2026-12-01. The current security delivery was tested on Linux with
CPython 3.11.13, Node.js 22.23.2, and Chrome. Other accepted Python branches were
checked through version-policy unit tests, not executed on this machine. The
host's Python patch level is recorded as evidence, not certified as current.

- `python3.11 -B -m unittest discover -v`: **75 tests passed**, including the
  frontend wrapper and a packaged application running outside the repository.
- The direct Node frontend/i18n run passed **22 contract tests**, including
  fragment removal, sessionStorage reload, missing/malformed credentials, and
  authentication of every API call.
- New Python regressions cover API GET/HEAD/POST authorization, no public token
  endpoint, transfer framing rejection, private browser handoff without a token
  in browser arguments/stdout, incomplete headers, slow-drip bodies, connection
  capacity recovery, manifest types/aliases/duplicate keys/cardinality/byte
  limits, packaging inventory, coordinated player/metadata replacement, support
  expiry, and private data creation under permissive POSIX umask.
- The five authorized existing schema-1 manifests were read successfully without
  modifying their archives or claiming new functional compatibility evidence.
- Chrome opened the owner-private access HTML, cleared the bootstrap fragment,
  denied unauthenticated API reads, returned no token in authenticated session
  discovery, retained access after reload and language change, saved a synthetic
  recording, exported a ZIP, and opened isolated playback. No JavaScript
  exceptions or CSP errors were reported.
- JavaScript and POSIX launcher syntax, local Markdown links, and diff whitespace
  were checked separately.

Socket tests initially failed under the restricted sandbox; they passed with
loopback access authorized. Early Chrome automation attempts timed out while
activating the initial page, and one temporary-profile cleanup failed before
writing its report. The harness was changed to attach to a stable public GUI
page before navigating to the access file and to save results before cleanup;
the complete repeated flow passed. These harness failures were not attributed
to application behavior.

Independent review found a stream-variable shadowing regression and a capability
exposure through browser-launch arguments during development. Both were fixed
and regression-tested. The reviewer independently passed targeted Python and
Node checks. Native Windows/macOS execution, Windows ACLs, network/removable
filesystem semantics, full parser fuzzing, and multiple-OS-user testing remain
unverified. At that checkpoint, playback capabilities, SSRF restrictions,
aggregate download budgets, data-only archives, signed runtimes, and external
release authentication remained open in the [hardening plan](security-hardening-plan.md).

## Earlier validation history

Date: 2026-11-30. Observed environment: Linux, Python 3.8.10, Node.js 22.23.2,
npm 10.9.8, and Google Chrome 151.0.7922.108. These results are not extrapolated
to other operating systems, browsers, or codecs.

## Initial automated tests

`python3 -m unittest discover -v`: **35 tests passed**.

Coverage includes URL parsing, nested and derived dependencies, captions,
UTF-8/16/32 XML and rejected entities, integrity and inventory checks, absent
resources, missing screen sharing media, transfer recovery, changed ETags,
servers that ignore Range, truncated 206 responses without Content-Length,
unrelated files on resumption, and destination locking. Server tests cover
GET/HEAD, MIME types, ranges, unsafe paths, and disallowed Host headers.

The following checks also passed: `python3 -m compileall -q
bbb_presentation_downloader tools tests`, `node --check tools/browser_smoke.mjs`,
and the CLI help command.

## Player

The standalone player pinned in `tools/player-lock.json` was built using
`tools/build_player.py`. The build includes local assets and preserves the
source checkout. A second build produced the same JavaScript and CSS file names
and hashes. Upstream produced two `no-redeclare` warnings in
`src/utils/data/xml2json.js` and a bundle size warning. These were not suppressed,
and third-party code was not modified to hide them.

## Real recordings

The five authorized Scalelite samples were downloaded, and each inventory was
verified. Two declare versions 2.6.1 and 3.0.17; the remaining three retain an
unknown version. All five passed the basic Chrome smoke test:

- The launcher included in the package, executed from another directory.
- Primary media loading, playback/pause, and 1.5x speed.
- Forward and backward seeks, including screen sharing intervals.
- Presentation, visible images, and chat present.
- No JavaScript exceptions, unexpectedly failed HTTP resources, or external
  requests observed through network interception.

This initial smoke test did not yet record all CSP failures and
`Network.loadingFailed` events. Those checks were added later and exercised
with the fixtures described below. A complete audit of all five real recordings
is therefore not claimed.

## Synthetic whiteboards and screen sharing

`tests/make_browser_fixtures.py` generates 12-second media using local FFmpeg,
two slides, timed annotations, chat, notes, and captions.
It produces SVG, TLdraw v1 (2.6.1 metadata), and TLdraw v2 (4.0.0 metadata) variants.

All three passed the extended smoke test: the annotation was visible after a
backward seek, screen sharing was decoded and synchronized within 0.5 seconds
of the primary media, and there were no external requests, HTTP failures,
loading failures, or CSP errors. Screenshots of both TLdraw variants were
visually inspected.

The first SVG and TLdraw v1 runs timed out in CDP during `Page.navigate`.
Each was retried once without changing its data, and both passed.
Reports from both attempts are retained in local working directories outside Git;
the cause of those timeouts has not been determined.

The TLdraw v2 fixture was also packaged as a ZIP and extracted into another
directory: integrity verification passed, and the ZIP contains no download
state or partial files. Its launcher passed the extended smoke test after the move.

To reproduce the tests, choose new output/profile directories:

```bash
python3 -m tests.make_browser_fixtures --output build/browser-fixtures
mkdir -p build/profiles build/browser-results
node tools/browser_smoke.mjs --archive build/browser-fixtures/svg --profile build/profiles/svg --output build/browser-results/svg.json --expected-selector '#presentation polyline'
node tools/browser_smoke.mjs --archive build/browser-fixtures/tldraw-v1 --profile build/profiles/v1 --output build/browser-results/v1.json --expected-text 'Offline annotation'
node tools/browser_smoke.mjs --archive build/browser-fixtures/tldraw-v2 --profile build/profiles/v2 --output build/browser-results/v2.json --expected-text 'Offline annotation'
```

The smoke test requires Node.js >=22 and Chrome to be available; it does not
install tools or disable the sandbox. Screenshots and reports contain material
from the recording and are saved only to the specified local destinations.

## Review and remaining work

An independent read-only review identified defects in resumption, XML parsing,
and the adoption of unrelated files. These were fixed and regression tests
were added; a second review left no blocking findings within that scope.
The reviewer also ran seven targeted regression tests, all of which passed.

Remaining work includes real samples with confirmed versions for BBB 2.3, 2.4,
2.5, 2.7, and 4.0; systematic comparison with the original player; comprehensive
checks of controls, search, zoom, notes, polls, and captions; and validation
on other browsers/operating systems. A loading and synchronization test does
not establish that every frame or feature is equivalent to the original recording.

## Simple-use workflow

The browser application and included-player distribution were validated on the
same Linux/Python environment described above.

- `python3 -m unittest discover -v`: **51 tests passed** in the current suite.
  New coverage includes automatic player/cache preparation, damaged cache repair,
  unsafe bundle paths, automatic destinations/resumption, the browser API, and
  rejection of foreign Hosts, cross-origin writes, missing tokens, and arbitrary paths.
- The process-lock regression terminates the process holding a lock and verifies
  that another process can acquire it without deleting the lock file.
- The distribution regression packages a fresh zipapp and executes it from a
  temporary directory outside the repository with an empty `PATH`. It uses the
  included player to download a synthetic recording, verifies its inventory,
  opens playback, creates a recording ZIP, and shuts down successfully. Git,
  Node.js, npm, and an existing player cache are not available to that process.
- Rebuilding `resources/player.zip` from the pinned standalone output produced
  identical bytes and SHA-256, without editing the generated bundle by hand.
- An independent read-only review confirmed the cache-lock fix, re-ran 22
  targeted locking/cache/archive tests, and passed the updated isolated
  distribution test. No blocking findings remained in the reviewed scope.
- Browser automation loaded the interface at desktop and mobile sizes, submitted
  a recording link through the form, waited for the recording to appear in the
  library, created a ZIP, and opened the isolated playback tab using **Watch**.
  The successful run reported no JavaScript exceptions, CSP errors, or external
  requests from the application interface. Screenshots were visually inspected.
- The first browser automation attempt timed out at CDP `Page.navigate`. One
  retry with a fresh profile passed; both reports are retained outside Git.
  The cause of that initial timeout remains undetermined.
- Python compilation checks, JavaScript syntax checks, POSIX launcher syntax
  checks, Markdown links, and the final diff were checked separately.

Windows and macOS launchers are supplied but were not executed on those systems.
The Windows `msvcrt` locking branch has not been exercised in this Linux run.
Python remains a runtime requirement; native executables without Python are not
part of this distribution. These usability checks do not extend the verified
BBB version matrix or establish full playback parity.

## Application tab shutdown

Three dependency-free JavaScript contract tests verify that **Exit app** waits
for shutdown confirmation, keeps polling after a rejected exit, and leaves
disabled controls with a readable message if tab closure is blocked. The
Python frontend wrapper and five application API tests also passed.

A headless Chrome check opened the application through a same-origin
`window.open()`, clicked **Exit app**, and confirmed that the application tab
closed while its controller tab remained open. Browser policy can prevent
scripts from closing manually opened tabs; in that case, the stopped application
asks the user to close the tab manually. See the
[browser API documentation](https://developer.mozilla.org/en-US/docs/Web/API/Window/close).

## Automatic interface language

`python3 -m unittest discover -v` passed **53 tests**, including the wrapper
that executes **11 JavaScript contract tests**. The JavaScript tests cover
ordered browser preferences, regional English/Spanish/Portuguese tags, English
fallback, aligned catalog keys and placeholders, text/placeholder/accessibility
translation, translated API states and errors, changing a visible notice's
language, and the locale sent to the player. Recording titles and diagnostic
details remain original. API tests also verify the local translation resource
and translation keys while retaining existing text fields.

Headless Chrome initially detected its actual `es-419` preference as Spanish.
Further browser checks exercised `en-US`, `es-UY`, `pt-BR`, `pt-PT`, and unsupported
`fr-FR` (English fallback). Static labels, API validation errors, original
recording titles, and Spanish/Portuguese player URLs were checked. The interface
reported no JavaScript exceptions or CSP errors. Spanish desktop and Portuguese
mobile screenshots were visually inspected; mobile recording actions were
adjusted to leave sufficient room for titles.

The read-only reviewer found no blocking issues. A recommendation to retranslate
already visible notices on a language change was implemented and verified with
a regression test. These checks do not extend the BBB version compatibility
matrix or constitute execution on Windows or macOS.

## Local interface redesign

The redesigned interface passed **53 Python tests**, including the frontend
wrapper, and **12 JavaScript contract tests**. The added contract checks running,
completed, incomplete, and error presentation states and the availability of
download and exit controls.

Desktop (1440px) and mobile (390px) captures were inspected, including Spanish
and Portuguese layouts and localized API errors. Chrome checks repeated browser
language selection, original recording titles, and the locale passed to playback,
with no JavaScript exceptions or CSP errors. An independent read-only reviewer
inspected the diff and captures, sampled text contrast, and found no material
issues. No external interface resources or application dependencies were added.

A browser interaction check verified native validation for an empty recording
link, saved a synthetic recording through the button, created its ZIP, and
opened isolated playback. It reported no JavaScript exceptions, CSP errors, or
external interface requests. The initial automation run waited for an English
message while the browser was still using Spanish; setting its test language
after page initialization corrected the harness, and the repeated flow passed.
The layout capture tool's empty-input click heuristic reported no action, but
the interaction check confirmed that the required field receives focus and
native validation instead. These checks do not extend playback compatibility.

## Conference timing and recording ZIP names

The final suite passed **58 Python tests**, including the frontend wrapper;
the direct JavaScript run passed **14 contract tests**. An independent read-only
review found no blocking or recommended changes, reran 12 targeted Python tests,
and separately confirmed New York winter/summer, Montevideo and Kathmandu
export offsets. Actual Windows and macOS execution remains unverified.

Library tests distinguish the conference's epoch-millisecond `start_time` from
the backup creation date and use `playback/duration` rather than elapsed
`end_time - start_time`. Missing, malformed, negative, excessively large and
independent missing fields are covered; zero is preserved as a valid value.
Frontend tests cover date/time and duration labels in English, Spanish and
Portuguese, language changes, invalid values, and unchanged recording titles.

Export tests check room/date/time/UTC-offset names, numbered duplicate exports,
missing dates, reserved Windows names, encoded paths, Unicode controls, and
long Unicode names. The archive format and explicitly named CLI outputs are
unchanged.

Chrome checks exercised three recordings sharing one title at 1440px, 390px and
320px in all three languages without horizontal overflow. Time zone emulation
confirmed that the same conference appears at 08:30:41 in America/Montevideo
and 11:30:41 in UTC. The GUI created a ZIP containing the room name and local
conference timestamp with its offset. Screenshots were inspected, with no
JavaScript exceptions or CSP errors. These checks used synthetic recordings;
existing authorized recordings were read only for metadata field inspection.

## Adaptive status checks

The full Python suite passed **58 tests**, including the frontend wrapper, and
the direct Node run passed **20 JavaScript contract tests**. Fake-time tests
cover 15-second idle and one-second active cadence, immediate operation updates,
hidden-tab pause/resume, serialized slow requests, fresh post-operation state,
failure backoff and recovery, and shutdown. Deferred-response regressions verify
that late library results cannot restore enabled controls and late bootstrap or
language-refresh errors cannot replace the shutdown message.

Headless Chrome observed no additional status calls during 11 seconds of idle
time and one after 15 seconds. Bringing another browser tab to the foreground
stopped status calls for 16 seconds; returning refreshed immediately. The same
run saved a synthetic recording, created its ZIP and opened playback, with no
JavaScript exceptions, CSP errors or external interface requests. The independent
reviewer's two shutdown findings were corrected and regression-tested; the
reviewer reran all 20 JavaScript tests and confirmed both fixes with no remaining
findings.
