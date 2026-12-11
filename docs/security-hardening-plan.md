# Security hardening plan

Plan created: 2026-12-01
Source assessment: [Security assessment](security-audit.md)

## Objective

Resolve the confirmed security findings without losing the product's core
promise: a non-technical user can save a BBB 2.3 through 4.0 recording, play it
offline, and share a clearly identified local copy. Security changes must keep
normal use simple and must not require Git, npm, a manually created workspace,
or a player build.

The recommended target is a trusted application that opens a data-only recording
package. A recording received from another person must never need to execute
Python, shell, batch, or JavaScript tooling outside the browser sandbox before
its data has been validated.

## Working rules

- Implement each independently deployable item as one logical change with its
  tests, documentation, changelog entry when user-visible, and commit.
- Start every behavior change with a regression or abuse-case test where
  practical.
- Preserve the current protections for Host, Origin, CSP, path confinement,
  symlinks, inventory verification, TLS, ranges, and exclusive exports.
- Treat recording servers, recording files, shared ZIPs, local HTTP clients,
  and build inputs as untrusted.
- Do not claim the plan complete while any P0 exit criterion is unmet.
- Record measured limits and compatibility evidence; do not choose thresholds
  solely from synthetic fixtures.
- Keep maintained project documentation in English and agent-only investigation
  material outside commits.

## Status overview

| Work item | Priority | Status | Depends on |
| --- | --- | --- | --- |
| SH-01 Data-only archive format and trusted opener | P0 | Partial: V2 read path, CLI data-only producer, CLI experimental importer, trusted app-player playback and experimental GUI ZIP/folder-path import using the validated importer; native folder picker, trusted/authenticated opener and default activation pending | Design/import: none; default activation: SH-05 and SH-09 |
| SH-02 Loopback capabilities and local-client isolation | P0 | Partial: GUI and playback capabilities; path-based lock helper now fails closed on denied opens; native cross-user harness, rooted lock ownership and access-file/library ownership checks pending | None |
| SH-03 SSRF-safe origin, DNS, redirect, and proxy policy | P0 | Implemented; platform coverage pending | None |
| SH-04 Aggregate budgets, cancellation, and free-space protection | P0 | Core implemented; broader coverage pending | Measurements from authorized samples |
| SH-05 Supported and packaged runtime policy | P0 | Partial: runtime branch gate | SH-01 format contract, not default activation |
| SH-07 Private storage and race-resistant filesystem access | P0 | Partial: POSIX/Linux scope hardened (private creation, verified reads/serve/export/import, durable metadata, rooted transfer/export/importer/archive publication and locks, single-link policy, crash work cleanup, rooted player-cache freshness verification). Residual scope explicitly deferred: weak/removable/network filesystem detection, full same-inode mutation, downstream path-based player reads, user-destination pack partials, power-loss injection, lock-scoped upload cleanup and legacy player staging. Windows ACL/junction and macOS are outside the current platform scope. SH-11 shared-storage detection remains blocked by the weak-filesystem item. | None |
| SH-09 Reproducible, signed, auditable supply chain | P0 | Partial: inventory, reproducible application packaging, app/player/assets SBOM, checksums, tracked player lock/dependencies, SCA gates, CI, keyless release attestation validated with test tag v0.0.0, local player rebuild reproducibility, independent CI rebuild validated for the pre-SH-09d and SH-09d pins, plus build-chain critical/high/low cleanup; a portable Linux/macOS/Windows workflow validated in run 47927811467; release approval/retention/final-review governance defined in Delivery 34; execution of that governance and the production release remain pending | SH-01 format contract and SH-05 package definition, not their activation |
| SH-06 Playback content and lifecycle hardening | P1 | Partial: lifecycle, headers, inert content, notes/chat sanitizer, SVG/TLdraw URL/style policy and override provenance; caption/poll/media parser/path fixtures and poll text-escaping browser coverage added; caption-track browser coverage and a Firefox smoke added; Trusted Types feasibility probed (blocked by pinned-player TrustedHTML violations), Safari and real BBB pending | SH-02 |
| SH-08 Strict schemas, canonical paths, and complexity limits | P1 | Partial: manifest validation; bounded caption/poll JSON shape validation, import/play document revalidation and canonical Unicode/case/bidi path identity, deterministic path/document fuzzing and ZIP alias tests added; broader schemas and XML/TLdraw bounds pending | SH-04 shared budget primitives |
| SH-10 Bounded local HTTP service | P2 | Partial: service hygiene and bounded playback verification; per-client rate/failure limits deferred | SH-02, SH-06 |
| SH-11 Privacy UX and operational guidance | P2 | Partial: localized guidance and ZIP warning; detection and retention pending | SH-01, SH-07 |
| SH-12 Hosted-edition architecture | Deferred | Not started | All local P0 items; separate authorization |

This table is the canonical durable status tracker. Update it only when an item
has implementation and validation evidence; do not use the changelog as a task
tracker.

## SH-07 residual deferral

Decision date: 2026-12-09. SH-07 is frozen at the POSIX/Linux-hardened state
recorded in Deliveries 10 and 21-32. The following residuals are accepted debt,
not silently completed work:

- Weak/removable/network filesystem detection and policy. SH-11 shared-storage
  detection and retention controls remain blocked by this item.
- Full same-inode mutation protection after a writer has opened a file.
- Downstream path-based player reads (`player_inventory`, `player_hashes`) and
  application path reacquisition outside rooted operations.
- User-destination pack partials and recovery.
- Power-loss/durability injection and real SIGKILL evidence beyond simulated
  crash leftovers.
- Lock-scoped upload cleanup and legacy/other-SHA player staging cleanup.

Windows ACL/junction and macOS coverage are outside the current platform scope.
This deferral does not mark SH-07 complete and does not authorize a production
release. Any release decision must either accept these residuals explicitly or
schedule them as release blockers. The critical path can proceed on SH-01,
SH-09, and SH-05 without closing them.

## Effort-ordered view

This derived, non-canonical view orders the remaining work by estimated
implementation effort. The status overview above remains the canonical tracker.
Sizes are relative estimates for the remaining work only (S: days, M: one to
two weeks, L: several weeks, XL: months) and exclude ongoing operational cost.
SH-12 is excluded because it requires a separate architecture and authorization.

| Order | Work item | Effort | Remaining scope |
| --- | --- | --- | --- |
| 1 | SH-11 Privacy UX and operational guidance (remaining) | M | Shared or synchronized storage detection and safe retention or deletion controls after SH-07; localized guidance and the visible ZIP warning shipped in Delivery 3. |
| 2 | SH-10 Bounded local HTTP service (remaining) | M | Per-client rate and failure policy remains deferred because loopback peers share one address; service hygiene, shutdown, fingerprinting, and bounded playback verification shipped in Delivery 4. |
| 3 | SH-03 Platform coverage | M | The network policy is implemented; validate real Windows/macOS behavior and proxy-required environments. |
| 4 | SH-04 Broader coverage | M | Budgets and cancellation exist; add legitimate large samples, real low-space filesystems, abrupt termination, and native platform checks. |
| 5 | SH-06 Playback content and lifecycle hardening (remaining) | L | Notes/chat sanitizer, SVG/TLdraw URL/style policy, caption/poll/media parser/path fixtures, poll text-escaping and caption-track browser coverage, malformed-media rejection and a Firefox smoke shipped in Deliveries 12-13 and 37-42; Trusted Types, Safari, real BBB and reproducible player rebuild remain. |
| 6 | SH-08 Strict schemas, canonical paths, and parser limits | M/L | Complete schemas, canonical Unicode/case/bidi identity, XML/JSON/TLdraw bounds, and fuzzing. |
| 7 | SH-02 Playback capability (remaining) | M | Capability, handoff, data isolation, private CLI access file, idle/release lifecycle and a four-player limit shipped in Deliveries 5-6; native Linux cross-user probes shipped in Delivery 36; Windows/macOS native checks and full browser recovery remain. |
| 8 | SH-07 Private storage and race-resistant filesystem access | L/XL | Windows ACLs/junctions, in-place writer semantics, weak-filesystem detection and broader crash injection; POSIX verified reads/serve/export/import, durable metadata, rooted transfer/export/importer/archive publication, rooted shared/exclusive locks, rooted data-only cleanup, read-side single-link enforcement, archive crash-temporary recovery and rooted player/upload/launch writes, crash work cleanup and rooted player-cache freshness verification shipped in Deliveries 10 and 21-32. |
| 9 | SH-01 Data-only archive format and trusted opener (remaining) | XL | native folder picker, trusted/authenticated opener, migration/UX, BBB matrix and independent review; V2 read path, app-player playback, CLI producer/importer and experimental GUI ZIP/folder-path import shipped in Deliveries 7-9, 20 and 33. |
| 10 | SH-09 Reproducible and attestable supply chain | XL | Application packaging/SBOM/checksums, dependency evidence, SCA gates and CI shipped; keyless attestation validated with v0.0.0; local player rebuild reproducibility validated in Delivery 16; independent CI rebuild validated in Delivery 17 (run 47417909877); build-chain critical/high/low findings remediated and independent CI validated in Delivery 18 (run 47839266651); portable builder and Linux/macOS/Windows CI validated in Delivery 19 (run 47927811467). Execution of the defined release governance/final review remains. |
| 11 | SH-05 Supported and packaged runtime | XL+ | Signed bundles for Windows/macOS/Linux and x64/ARM64, notarization, secure updates, clean-machine tests, and patch cadence. |

Notes:

- Items 1-2 are quick wins but remain P2; they do not unblock secure distribution.
- Delivery 3 completed the localized guidance and ZIP warning subset of SH-11;
  its remaining detection and retention scope depends on SH-07.
- The critical path is SH-01 + SH-02/SH-06 + SH-07 + SH-09 -> SH-05.
- SH-09 is the trust foundation consumed by SH-05; SH-01 default activation
  depends on both.
- Effort order is not execution order; the P0 release-blocking gate governs
  priority.

### Delivery 1: localized hardening, 2026-12-01

Implemented and regression-tested:

- Schema-1 manifest type, inventory namespace, byte/cardinality, duplicate JSON
  key, digest/size, date, and canonical path checks before consumption.
- Explicit source/resource release inventory and recording runtime inventory;
  independent application pin for the included player bundle.
- CPython 3.11–3.15 branch gate with conservative support expiry and automatic
  POSIX interpreter selection. Host patch freshness remains the user's
  responsibility until a managed runtime is distributed.
- Owner-only POSIX creation for new library, cache, partial, runtime, manifest,
  and export files; existing permissions are preserved.
- Ten-second absolute request-header and command-body deadlines, at most 32
  active connections and a backlog of 16 on both local services. Media duration
  remains unrestricted by the request deadline.
- GUI API capability required for all GET/HEAD/POST routes, including session,
  status and library. The capability is absent from session responses, stdout,
  and browser process arguments. A private temporary HTML file transfers it in a
  fragment, and origin/port-scoped sessionStorage supports browser refresh.

These subsets do not complete their parent work items. At that checkpoint,
playback still lacked a capability; SSRF policy, aggregate download budgets, cancellation, data-only ZIPs,
native signed runtimes, Windows ACL validation, filesystem race protection,
recording parser complexity limits, external signatures, SCA, and complete
player-dependency SBOM/reproducibility remain open.
The baseline assessment continues to describe its reviewed revision; use this
record and [validation evidence](validation.md#localized-security-hardening) for
the subsequent implementation state.

### Delivery 2a: download network policy, 2026-12-01

Implemented for GUI, CLI, direct downloads, resource retries, and resumption:

- Canonical HTTP(S) origins with no embedded credentials or ambiguous host syntax.
- Validation of every initial DNS answer and immutable numeric address pinning
  for the job. Reconnection and redirects do not re-resolve a hostname.
- Connected-peer checks, original-hostname TLS/SNI, and unchanged certificate
  verification, including for approved internal servers.
- Same-origin redirects only, with no environment or platform proxies.
- Per-download GUI approval for HTTP/private origins in English, Spanish, and
  Portuguese; the approval reason cannot silently expand after a DNS change.
- Explicit CLI `--approve-origin` authorization, never a global disable switch.
- Non-overridable link-local, metadata, multicast, unspecified, reserved, mapped,
  and conservative special-purpose/transition destination rules.

Linux unit, HTTP/HTTPS/IPv6 loopback, TLS, GUI, and distribution validation is
recorded in [network policy validation](validation.md#download-network-policy).
The network-policy implementation and independent review are complete for that
scope. Windows/macOS networking and the full real-recording compatibility matrix
remain unverified. OS resolver timeout behavior and arbitrary routing changes
are outside the pinning guarantee; SH-04 supplies aggregate deadlines.

### Delivery 2b: operation budgets and cancellation, 2026-12-01

Implemented with [documented profiles and recovery behavior](resource-limits.md):

- One shared budget for four workers, aggregate bytes and resource paths,
  dependency hops, references per document, per-file sizes, and elapsed time.
- Streaming checks for missing length headers, conservative resume/retry byte
  accounting, and a 512 MiB free-space reserve during payload and metadata writes.
- Authenticated job-specific cancellation, duplicate TCP handles that interrupt
  HTTP/TLS calls, a 30-second DNS wait, and at most four stranded resolver workers.
- Localized cancellation and explicit per-operation larger-profile approval,
  preserving absolute hard caps and never persisting a global exception.
- Generated assets staged and hash-journaled before publication; remote transfer
  receipts and generated-file journals support safe cancellation/resumption.
- Bounded streaming ZIP creation with stored members, real-name header reserve,
  and removal of failed/cancelled new exports.

Five existing authorized samples supplied size/count/depth measurements.
Synthetic boundary, concurrency, low-space, deadline, cancellation, recovery,
GUI and distribution checks cover the implemented behavior. Independent review
found and verified fixes for generated-file and JSON-temporary cancellation
windows, portable socket duplication, ZIP overhead accounting, and cached
resource size enforcement.

SH-04 remains marked core implemented rather than fully closed: additional large
legitimate recordings, real low-space filesystems, and native Windows/macOS
coverage are pending. Finer XML/JSON/event structural limits remain in SH-08.
Abrupt process death during a root JSON snapshot may still leave a temporary
file which safely prevents automatic resumption; full crash transactions remain
in SH-07. The overall P0 exit criteria remain unmet.

Playback capabilities and the other parent work items retain their current
open or partial status.

### Delivery 3: privacy and sharing guidance, 2026-12-01

Implemented as an advisory subset of SH-11:

- A localized **Privacy and sharing** panel and a visible ZIP metadata warning in
  the library interface, in English, Spanish, and Portuguese.
- Guidance covers sensitive recording content; shared, synchronized, or backed-up
  libraries; room/date/time metadata in ZIP names; the limits of local integrity
  checks; the absence of verifiable application and sender signatures; the
  executable legacy ZIP format; and the absence of automatic deletion of completed
  data or retention.
- The export action is associated with the visible warning for assistive
  technology. No new API, telemetry, remote content, or destructive operation was
  added.

SH-11 remains Partial. Detection of shared or synchronized storage and safe
retention or deletion controls remain pending; the former depends on the
filesystem and permission work in SH-07, and data-only sharing copy depends on
SH-01 and SH-09. [Privacy validation](validation.md#privacy-and-sharing-guidance)
records the executed checks and platform limits.

### Delivery 4: local HTTP service bounds, 2026-12-01

Implemented as a subset of SH-10:

- Omit the `Server` fingerprint from all local HTTP responses and replace
  unexpected handler tracebacks with a fixed diagnostic that contains no local
  paths.
- Keep the existing 32-connection, backlog-16, and 10-second header/body bounds;
  add slow-header, idle, flood, broken-pipe, and responsive-shutdown tests.
- Coalesce concurrent playback verification per recording and limit it to two
  concurrent slots, outside the state lock. Busy requests fail with HTTP 503,
  `Retry-After: 1`, and a localized `playbackBusy` key; `/api/status` remains
  responsive while verification is blocked.
- Reuse an already verified playback server without rehashing its inventory.
  This did not yet claim TOCTOU protection; the later SH-07b slice binds served
  data/player descriptors to verified identities. The player cache is hashed
  against the pinned bundle and the bootstrap index is checked before serving.
  Remaining SH-07 work covers
  writes, locks, Windows and weak filesystems. Library scans and
  per-client failure accounting remain outside this slice. An in-flight
  verification during application close remains a lifecycle edge case for SH-06.

SH-10 remains Partial. Per-client rate limiting and repeated-failure penalties
are not implemented because loopback clients share one address; a global bucket
would allow a local process to deny service to the user and could break polling
or media ranges. Those controls remain in SH-10; loopback peers share one
address. [Validation evidence](validation.md#local-http-service-bounds)
records the executed checks.

### Delivery 5: playback capability, 2026-12-01

Implemented as a subset of SH-02:

- Each playback server gets a distinct 256-bit capability. The page at `/` is a
  public player shell; a synchronous bootstrap reads `#access=`, moves the
  capability to origin/port-scoped sessionStorage, clears the fragment with
  `history.replaceState`, and sets `<base href="/<capability>/">`.
- Recording data and runtime assets are served only under the capability prefix.
  Inventory entries marked `kind == "player"` are also served publicly at `/` so
  the browser preload scanner cannot request them before the base exists.
  Recording-kind entries are never public, even under player-looking prefixes.
  `/CAP/index.html` is not served. Responses use `base-uri 'self'`,
  `no-referrer`, `no-store`, and no cookie; errors do not echo the capability.
  The classifier trusts the archive manifest's `kind`; malicious relabeling
  remains an SH-01 archive-trust issue.
- The CLI writes an owner-private access file and prints only the base URL and
  file path. The GUI returns the capability URL in the fragment from the
  authenticated `/api/play` response. The browser smoke reads the private access
  file and redacts the capability from its report.
- Tests cover bootstrap and data isolation, missing/wrong capability, the shared
  player/recording classifier, public assets, Range/HEAD, distinct per-server
  capabilities, access-file permissions, GUI fragment handoff, and refresh.
  Chrome playback passed for SVG, TLdraw v1, and TLdraw v2 with the final
  classifier.

SH-02 remains Partial. Idle expiration, explicit release, concurrent-player
limits, CORP/Fetch Metadata, and malicious HTML fixtures belong to SH-06.
Untrusted archive player HTML and authenticity remain SH-01; Windows ACL and
TOCTOU behavior remain SH-07. Firefox/Safari, tab duplication or restore, and
native local-attacker tests were not executed.
[Playback validation](validation.md#playback-capability) records the evidence.

### Delivery 6: playback lifecycle and content, 2026-12-02

Implemented as SH-06c:

- Playback servers use per-tab leases. The bootstrap sends a heartbeat every 20
  seconds and a release beacon on `pagehide`; a 5-second release grace absorbs
  refresh, and a 120-second inactivity fallback covers crashes, suspension and
  clients that never send a beacon. A reaper shuts down the listener; closed
  servers are pruned before reuse.
- The GUI limits live playback servers to four. A new player beyond the limit
  receives HTTP 503 with `Retry-After: 1` and a localized `playbackLimit` error.
- All playback responses include `Cross-Origin-Resource-Policy: same-origin`,
  `Cross-Origin-Opener-Policy: same-origin` and `X-Frame-Options: DENY`.
  Cross-site Fetch Metadata is rejected for recording data, player assets and
  activity, while the public `/` shell remains reachable for GUI and CLI
  navigation.
- Recording data uses a `script-src 'none'` CSP. Recording HTML/CSS is served as
  inert `text/plain` with `Content-Disposition: attachment`; recording
  JavaScript, module and WebAssembly files are refused. Player-kind assets keep
  the player CSP and normal MIME types.
- Tests cover headers, Fetch Metadata, activity/release, leases, idle expiration,
  the four-player limit, inert HTML, blocked executable recording files and data
  CSP. Chrome passed for SVG, TLdraw v1 and TLdraw v2 with refresh and no
  external/security errors.

SH-06 remains Partial. Delivery 12 addressed notes/chat sanitization and Delivery
13 added SVG/TLdraw URL/style policy; captions/polls/media fixtures, Trusted
Types, Firefox/Safari, real BBB and native platform coverage remain. SH-01
archive/player trust, remaining SH-07 filesystem work and SH-10 per-client rate
limiting remain open.

### Delivery 7: data-only playback read path, 2026-12-02

Implemented as SH-01a, the read path and trusted-player playback:

- Schema version 2 validation accepts only `recording/` data entries with
  `kind == "recording"`, an exporter version and a versioned data contract. It
  rejects player metadata, runtime, launchers, `index.html`, player assets and
  executable recording types. Schema 1 remains unchanged.
- V1 and V2 playback select only known recording data resources. V1 embedded
  player files, runtime, launchers and `recording/index.html` are ignored and
  never served; data hashes are verified. A V2 data contract outside the
  supported set fails explicitly with `unsupportedContract`.
- GUI playback serves the application's verified player bundle from a separate
  root and the selected recording data under the capability prefix. A modified
  or malicious V1 embedded player cannot replace the application player.
- Download and export defaults remain schema 1. The opt-in V2 producer, trusted
  ZIP/folder opener, migration UX and default activation remain pending behind
  the SH-05/SH-09 gate. Legacy archive launchers and `server.play()` remain the
  old self-contained path and are not the trusted opener.
- Tests cover V2 manifests, V1/V2 data selection, modified embedded V1 players,
  V2 playback, unsupported contracts and the multi-root server. The Chrome
  smoke for the new multi-root path could not be completed because the host's
  headless Chrome timed out at `Page.navigate` before any check, although `/`
  was served correctly over HTTP; the prior SH-06 smoke passed. The Python suite
  and Node contracts pass.

SH-01 remains Partial. It does not yet produce data-only packages by default,
does not provide a trusted GUI opener/upload flow, and does not authenticate the
archive or player bundle. V1 playback uses the current application player; a
historical player-profile catalog is not implemented. Those remain for the next
SH-01 slices and SH-05/SH-09. [Read-path validation](validation.md#data-only-playback-read-path)
records the evidence.

### Delivery 8: CLI data-only producer, 2026-12-02

Implemented as SH-01b, an experimental CLI opt-in:

- `download --data-only` produces schema 2 without installing or copying a
  player, runtime, launchers or LICENSE. The manifest records the exporter,
  supported data contract, observed capabilities and only recording data files.
- The download state records the format. Resuming a V1 output as V2 or V2 as V1
  fails without converting, deleting or relabeling the existing recording.
- Data-only downloads remove resources outside the recording-data allowlist,
  record an issue, mark the result incomplete and validate the V2 manifest before
  writing it; they never return a complete package with out-of-contract files.
  Allowed files already present are inventoried; a removal failure, unexpected
  root entry or symlink failure aborts without a complete manifest.
- `pack` preserves the source schema: V1 exports V1 and V2 exports V2. Data-only
  ZIPs contain only `manifest.json` and recording data; no executable types.
- The GUI lists data-only recordings with a localized label and refuses in-app
  ZIP export in both the button and `/api/export`. The download default remains
  V1, there is no GUI download opt-in, and no trusted opener is available yet.
- Tests cover download without player access, V2 pack membership, allowlist
  rejection, format-change resumption, CLI opt-in/default, library labeling and
  app-player playback. The full Python suite and Node contracts pass. A full
  Chrome run for the new V2 producer was not completed on this host; the GUI
  read path is covered by Python/Node and the independent basic browser check.

SH-01 remains Partial. The GUI opt-in, trusted GUI ZIP/folder opener, migration,
default data-only activation, historical player-profile catalog and real BBB
matrix remain pending. Download/export still default to V1 and legacy launchers
remain executable if run directly.

### Delivery 9: experimental CLI importer, 2026-12-02

Implemented as SH-01c, an experimental CLI action:

- `import PATH [--library-dir DIR]` accepts a recording ZIP or an extracted
  folder, validates its manifest and entries before publishing, and imports only
  allowlisted recording data. V1 packages are normalized to a schema-2 data-only
  library entry; embedded player, runtime, launchers, LICENSE and index files are
  ignored and never executed.
- ZIP import rejects traversal, aliases, duplicate canonical paths, symlinks,
  special files, encryption, unsupported compression, unsafe compression ratios,
  excessive entry counts or sizes, missing/extra data members, invalid hashes,
  unsupported V2 contracts and incomplete packages. It never uses `extractall`.
- Folder import rejects symbolic links anywhere in the source, copies only
  selected data with hashing, and verifies size/hash while copying.
- Imports use a private staging directory, a bounded `Budget`, free-space
  reserve, and atomic publication to a new random `Recording-<16 hex>`. Existing
  recordings are never overwritten; failures clean staging and leave no partial
  library entry.
- The GUI/upload opener, path picker, duplicate-import policy, historical player
  profiles and trusted signature are not implemented. The CLI action is
  experimental and does not authenticate the package.
- Tests cover V1 and V2 ZIP/folder import, V1 embedded code non-execution,
  traversal, symlink, duplicate, extra data, unsupported compression, incomplete
  and unsupported-contract cases, resource/path budgets, special manifests,
  generated V1 runtime startup, CLI forwarding and GUI playback of imported
  data. Encryption rejection is implemented but has no automated encrypted
  fixture. The full Python suite and Node contracts pass. Chrome is not required
  for this CLI-only slice.

SH-01 remains Partial. Delivery 20 later added experimental GUI ZIP import; a
trusted/authenticated opener, folder picker, migration, default data-only
activation, signatures/provenance (SH-05/SH-09), remaining TOCTOU/platform
hardening (SH-07) and the full BBB matrix remain pending.

### Delivery 10: verified consumption and durable metadata, 2026-12-02

Implemented as SH-07b, a bounded filesystem-integrity slice:

- Reads under a recording use descriptor-relative no-follow traversal on POSIX
  (`open_beneath`), reject non-regular files and support bounded revalidation.
  `file_hash` uses a safe final-component open; manifest loading, playback
  verification, import and server reads use `open_beneath`. Symlinked components
  and FIFOs fail closed instead of blocking.
- `load_manifest_snapshot` reads and validates the manifest bytes once. Export
  copies exactly those bytes, verifies every member while streaming, checks the
  completed stored ZIP, writes a unique temporary file, syncs it, publishes with
  a no-overwrite hard link and syncs the destination directory.
- Playback receives verified file identities and hashes. Each data or player
  request opens the live path safely, compares the descriptor identity, and
  verifies the hash only on the first access; replacements, symlinks and special
  files are rejected without rehashing every Range request.
- Import opens ZIP and folder sources safely, copies and hashes through the
  shared budget, syncs staged files and the normalized manifest, and publishes
  under a library lock. Metadata and journal writes use unique temporaries,
  `fsync` and directory sync; transfer receipts are durable before publication.
- Tests cover member replacement after verification, manifest snapshot use,
  final ZIP verification, player/data replacement, symlink and FIFO rejection,
  descriptor traversal, lock symlinks, import special files and durable JSON
  temporary cleanup. Windows/macOS and weak filesystem behavior are not claimed.

SH-07 remains Partial. Delivery 21 later added POSIX descriptor-rooted export
publication and hardlink-safe writable opens; Windows ACL/junction, remaining
write/import call sites, shared/exclusive playback/import locks, full in-place
writer semantics, weak/removable/network filesystems, and broader crash-injection
coverage remain for later SH-07 slices. SH-01/SH-05/SH-09 gate default activation
and trusted signatures.

### Delivery 11: reproducible packaging and local supply-chain evidence, 2026-12-03

Implemented as SH-09a, the application-packaging slice:

- Replace `zipapp.create_archive` and `ZipFile.write` with a deterministic writer:
  sorted ASCII names, fixed 1980 timestamps, fixed Unix modes, no directory
  entries, `ZIP_STORED`, a fixed shebang and fixed `__main__.py` bytes.
- Build both the `.pyz` and launcher ZIP in a private staging directory, verify
  the launcher's embedded `.pyz` is byte-identical to the verified application
  bytes, sync files and
  the directory, and publish by renaming a new output directory.
- Generate `SHA256SUMS`, an SPDX 2.3 SBOM and an unsigned local build record.
  The SBOM covers application files, the opaque player bundle and its pinned
  assets, and external CPython; player npm transitive dependencies are explicitly
  not enumerated. SCA/vulnerability scanning, signatures, trust anchors, key
  custody, CI and player rebuild reproducibility remain pending and are declared
  as such in the record.
- `--require-clean` compares every release input byte against its `HEAD` Git blob
  and rejects dirty or non-Git worktrees; local builds record commit/dirty state
  so they cannot be confused with an externally attested release.
- `--verify` checks the exact release directory, checksums, six-entry launcher
  inventory, embedded application bytes, SBOM file coverage and provenance hashes.
- Tests compare two builds byte-for-byte, inspect fixed ZIP metadata, verify
  checksums and the embedded application, reject tampered releases, preserve an
  existing output directory, clean failed staging, and reject hardlinked sources.

SH-09 remains Partial. The checksums/build record are local integrity evidence,
not authenticity. SCA, external signing/trust anchor, key custody, CI isolation,
player dependency SBOM/rebuild reproducibility, security policy and public
verification remain for later SH-09 work and gate SH-01/SH-05 activation.

### Delivery 12: player content sanitization, 2026-12-03

Implemented as SH-06b1, a bounded player-content slice:

- A maintained `tools/player-overrides` manifest applies full replacement files
  to the pinned upstream player before its build. The manifest records the base
  revision, adaptation name, base/result hashes, and is included in the source
  bundle. `build_player.py` rejects missing, extra, unsafe or hash-mismatched
  overrides; `player.json`, `player-lock.json`, `player-bundle.json` and
  `BUNDLE_PIN` now carry the adaptation name and overrides digest.
- Notes, chat text and reply text use one shared DOMPurify helper with an
  explicit HTML-only tag/attribute allowlist. Styles, classes, ids, SVG, forms,
  images, executable elements and unsafe URL protocols are removed. HTTP(S),
  mailto, fragment and root-relative links are kept with
  `rel="noopener noreferrer"` and `target="_blank"`; `javascript:` and other
  unsafe protocols lose their href.
- A malicious synthetic browser fixture covers notes/chat style injection,
  event handlers, images, `javascript:` links and safe external links. The
  browser smoke run checks the sanitized DOM, safe-link attributes, unchanged
  player visibility, zero external requests and no injected sentinel.
- Existing SVG, TLdraw v1 and TLdraw v2 smoke fixtures continue to pass, as
  does the distribution test.

SH-06 remains Partial. Trusted Types is not enabled because the pinned React,
video.js and TLdraw dependency graph has many direct `innerHTML` sinks; enabling
it without patching them would break playback. SVG/TLdraw style and URL
validation, malicious captions/polls/media fixtures, Firefox/Safari, real BBB
matrix, cross-origin isolation and byte-reproducible player rebuilds remain for
SH-06b2/SH-09. The player bundle is still opaque to the application pin; SH-01
and SH-05/09 signatures remain pending.

### Delivery 13: SVG/TLdraw content policy, 2026-12-03

Implemented as SH-06b2, a second bounded player-content slice:

- `buildFileURL` validates the resource name before its `NO_ROUTER` return and
  accepts only the reviewed internal documents plus relative
  `presentation/`, `thumbnails/`, media, and caption paths. Schemes, absolute or
  protocol-relative paths, encoded/backslash traversal, query/fragment suffixes
  and unknown paths fail closed. The standalone router-free bundle is the
  shipped path; router-mode media path canonicalization remains out of scope.
- SVG annotation styles use an explicit property/value allowlist for colors,
  widths, opacity, dash patterns and line caps/joins; URLs, custom properties,
  positioning and unknown properties are discarded. Poll rect paint values are
  validated too.
- TLdraw v1/v2 shapes are rebuilt through a positive sanitizer: embed/bookmark/
  image/video/group and unknown types are dropped; URL/src/href/assetId/meta
  keys are removed recursively; valid annotation types and numeric props keep
  their timeline slots. Components skip dropped shapes.
- `content-unsafe-svg` and `content-unsafe-tldraw` synthetic fixtures inject
  dangerous styles, external TLdraw URLs and embed shapes directly after
  download, update manifest hashes, and open through the real player. Chrome
  checks no unsafe recording URL/style reaches the presentation, no iframe or
  unsafe link appears, and no external request occurs; the TLdraw fixture also
  retains a valid annotation.
- The override manifest, player.json, lock, bundle, BUNDLE_PIN and source
  archive are updated together; package-time SBOM/provenance derive from that
  verified bundle. The source tar contains every override and its manifest.

SH-06 remains Partial. Trusted Types is not enabled because React, video.js and
TLdraw have many direct `innerHTML` sinks. Malicious captions/polls/media
fixtures, Firefox/Safari, real BBB matrix, cross-origin isolation, reply browser
coverage and byte-reproducible player rebuilds remain pending. SH-01 and
SH-05/09 signatures also remain.

### Delivery 14: dependency evidence and CI, 2026-12-03

Implemented as SH-09b1:

- Track `tools/player-package.json` and `tools/player-package-lock.json`; the
  player lock now records source-archive and package metadata hashes. Packaging
  verifies the source tar, embedded npm lock, tracked lock and tracked package
  metadata before generating release evidence.
- Generate a deterministic SPDX dependency inventory from the reviewed player
  lock (`tools/supply_chain.py`). It preserves install paths, duplicate package
  versions, declared licenses or `NOASSERTION`, npm purls and integrity comments.
- Normalize `npm audit --package-lock-only` output into a report with severity
  counts and advisory details. Runtime SCA is a clean fail-closed gate; the full
  build chain is fail-closed with exact build-only exceptions. The updated lock
  reduces the build-only set to 1 critical, 3 high, 2 moderate and 1 low, with
  owner/expiry-scoped exceptions for the remainder.
- Add a read-only GitHub Actions CI workflow with SHA-pinned actions, fixed
  Ubuntu/Python/Node lines, full Python/Node tests, two clean package builds,
  reproducibility comparison, `--verify`, dependency evidence, a clean runtime
  SCA gate and a full build-chain gate with exact exceptions.
- Add a public `SECURITY.md` with GitHub private vulnerability reporting and
  sensitive-data guidance. The repository is now public; release attestation
  uses the GitHub/Sigstore keyless identity.

SH-09 remains Partial. Signatures/trust anchor, key custody, residual build-only
SCA remediation, player rebuild reproducibility, release publication and
independent review of signed artifacts remain for SH-09b2. SH-01/SH-05
activation still depends on those items.

### Delivery 15: keyless release attestation, 2026-12-03

Implemented as SH-09b2:

- Added a tag-triggered release workflow with separate build, attestation and
  publication jobs. The build job has read-only permissions; the attestation job
  alone receives `id-token: write` and `attestations: write`; publication alone
  receives `contents: write` and uses `gh release create --verify-tag`.
- Release builds run full tests, a clean `--require-clean` package build, runtime
  and build-chain SCA gates, dependency evidence, and `--verify`. Actions are
  pinned by full commit SHA and the workflow rejects a dirty worktree or a tag
  that does not point at the checked-out commit.
- `actions/attest-build-provenance` uses GitHub OIDC and Sigstore for keyless
  build provenance over the application, launcher, SBOM, provenance and SCA
  evidence. `docs/release-verification.md` documents independent verification;
  no private key or long-lived signing secret is stored in the repository.
- The repository is public, so the GitHub/Sigstore trust anchor is externally
  verifiable; Private Vulnerability Reporting is enabled for `SECURITY.md`.
- The workflow was validated with test tag `v0.0.0` at commit
  `4d6cd84e97fc590a169fdd879f198fcf82087b48`: build, attestation and publication
  completed, all nine release/evidence assets passed `gh attestation verify`
  with the expected repository, workflow, tag, source digest, OIDC issuer and
  GitHub-hosted-runner policy, `SHA256SUMS` passed, and `--verify` succeeded.

SH-09 remains Partial until the remaining build-only SCA exceptions are
remediated or accepted again, and independent/cross-platform player rebuild
evidence is available. SH-01/SH-05 activation still depends on those items.

### Delivery 16: reproducible player build, 2026-12-04

Implemented as SH-09c, scoped to the pinned local toolchain:

- `build_player.py` exports tracked blobs from the pinned Git commit rather than
  reading the mutable worktree, verifies upstream `package.json` and both lock
  files, and checks the exact Node/npm/Python/zlib toolchain recorded in
  `player-lock.json`.
- Source archives are written from an explicit `(name, bytes, mode)` inventory
  with sorted names, fixed PAX/tar metadata (`mtime=0`, uid/gid 0, empty
  owner/group), canonical executable modes and gzip `mtime=0` with no filename.
  The player ZIP uses `ZIP_STORED` and fixed ZIP metadata.
- The build uses an allowlisted environment, isolated HOME/cache/userconfig,
  `CI=false`, fixed timezone/locale and non-empty dev dependencies.
- Two clean local builds produced identical source archives, `player.zip` and
  `player-bundle.json` (runtime tar
  `aa79d5c2c469f4618d075675ea22723465a65433e8119b13e942ef6419262cf4`;
  player ZIP `2b22fb887a77a8fb04f996b22273383758f3de6b15a83e7b9767b9ae7a8f1b21`).
  The player ZIP was larger because it is stored uncompressed
  (`player.zip` 10,347,792 bytes).
- New tests verify deterministic source archives, canonical tar metadata and
  deterministic stored ZIPs. Application packaging, `BUNDLE_PIN`,
  `player-bundle.json`, `player-lock.json` and the source archive hashes were
  updated together.

SH-09 remains Partial. Independent CI rebuilds are validated for that pin;
cross-platform toolchain evidence, production release approval/retention and a
new CI run for later player pins remain. SH-01/SH-05 activation still depends on
those items.

### Delivery 17: independent CI player rebuild, 2026-12-04

Implemented as SH-09c2 and validated by GitHub Actions run `47417909877`:

- Added `.github/workflows/player-rebuild.yml` with two matrix rebuild jobs on
  separate GitHub-hosted runners, exact Node 22.23.2/npm 10.9.8/Python 3.11.13,
  isolated work/HOME/cache paths, no shared actions cache and read-only
  permissions.
- Each job clones the pinned upstream commit, builds and bundles the player in
  a temporary directory, and runs the read-only
  `tools/verify_player_rebuild.py` against `player-lock.json`,
  `player-bundle.json`, `BUNDLE_PIN` and the embedded source archive.
- A compare job downloads both rebuilds and requires byte/identity equality and
  agreement with the reviewed pin. CI never writes pins or `resources/`.
- Run `47417909877` on commit `d55ad46b89d8a2759991e98d9ea258b0f207a4fa`
  succeeded for rebuild (a), rebuild (b) and compare. Both variants produced
  source tar `c9805123ce9ea5104168ac42097dfb834ded098442792e15683289c3640afef0`,
  player ZIP `52c48a852e71a5e57f634406460f5ae8c4d3654a419a09e85f2d7b9f08c08ddc`
  and metadata `cda0cd055ec99441d05f224c64f00ed67ee158d3bf4dfa5374627e2f88a470f8`.
  The main CI workflow run `47417909810` also passed on the same commit.
- Delivery 17 supersedes Delivery 16's gzip source archive and its pins: the
  source archive is now an uncompressed PAX tar, removing zlib from the
  reproducible boundary. The player ZIP remains stored. Current source tar hash
  is `c9805123ce9ea5104168ac42097dfb834ded098442792e15683289c3640afef0`,
  player ZIP hash
  `52c48a852e71a5e57f634406460f5ae8c4d3654a419a09e85f2d7b9f08c08ddc`
  and ZIP size 12,264,811 bytes. The suite increased to 219 tests.

SH-09c2 is complete. SH-09 remains Partial until cross-platform evidence is
collected and production release approval/retention is defined; Delivery 18
later reran independent CI for its rebuilt pin. SH-01/SH-05 activation still
depends on those items.


### Delivery 18: build-chain SCA remediation, 2026-12-04

Implemented as SH-09d:

- `tools/player-package.json` is now the reviewed build manifest applied before
  `npm ci`; the exported upstream package metadata is still verified against
  `upstream_package_json_sha256`, while the applied manifest is pinned by
  `package_json_sha256`.
- Build-only overrides update `webpack-dev-middleware` to 7.4.6,
  `websocket-driver` to 0.8.3 and `node-forge` to 1.4.4 while retaining
  `webpack-dev-server` 4.15.2 for `react-scripts start` compatibility; a
  polling-mode smoke test served the development page with host watcher warnings.
- The tracked player lock was regenerated to 1,797 entries. The runtime audit is
  clean; the full build-chain audit has 0 critical, 0 high, 0 low and 3 moderate
  findings (the retained development-server chain). Those three moderate
  findings have exact owner/expiry records in `tools/sca-exceptions.json`; no
  exception suppresses a critical/high/low finding.
- Two clean player rebuilds produced identical source tar
  `44e6c18d4e709d6e05f5b2c415d5d5bb8a49bce3d469759ad5233d99dc8b3423`,
  player ZIP
  `8fcf9f556f04c389475848ef3768777c8651e64352bf88d9ef643e9ec308ac80`
  (12,555,655 bytes) and metadata
  `52d21f4bd78cf3e618e1a9dcf55c719214f2c823e3afc7dce0344f2de99e45fa`.
  Applied package metadata is
  `8936f941f165090553dfa61c4e62210383f86bd365a86ace473e876d2b702037`
  and the lock is
  `ebe3fd1b50fc9427025330c5ebd993ed0671cb27968b45571b6eb212834d20b9`.
  The source archive also carries the unchanged upstream `package.json` as
  `upstream-package.json`; packaging verifies it against
  `upstream_package_json_sha256` in addition to the applied manifest.
  `BUNDLE_PIN`, resources, application packaging and provenance were updated.
- The suite increased to 221 tests. GitHub Actions run `47839266651` on commit
  `5c299139be2e5a76f8ec2abafface25da3ffe40f` passed rebuild (a), rebuild (b) and
  compare with the same source, ZIP and metadata hashes. The main CI run
  `47839266843` also passed.
- SH-09d is complete for its local and independent CI scope. SH-09 remains
  Partial until cross-platform evidence and production release
  approval/retention/final release review are complete.
SH-01/SH-05 activation still depends on those items.


### Delivery 19: cross-platform player rebuild workflow, 2026-12-07

Implemented as SH-09e and validated by GitHub Actions run `47927811467`:

- `tools/build_player.py` now resolves `npm`/`npm.cmd`, preserves the required
  Windows system environment while isolating HOME/TEMP/cache, uses LF byte I/O
  for generated and edited files, rejects unsafe/absolute/traversal paths and
  case-colliding Git-tree entries. `.gitattributes` enforces LF checkout for
  text files embedded in the source archive.
- `.github/workflows/player-platforms.yml` builds and verifies the pinned player
  on Ubuntu 24.04 (Python 3.11.13), macOS 15 Intel x64 and Windows 2022 (Python
  3.11.9), with exact Node/npm versions, read-only permissions, no cache and no
  pin writes. Python patch-level differences are accepted only on the
  non-Linux runners because 3.11.13 is unavailable there. The new
  `tools/verify_player_platforms.py` requires the source tar, runtime assets and
  manifest fields (except the Python patch level) to match the reviewed Linux
  bundle, and records only platform-specific dependency-license
  additions/removals. Generated `.env.production` values use a fixed order
  instead of inherited environment ordering, removing the macOS/Linux webpack
  hash difference.
- The portability changes alter the embedded builder files, so the player was
  rebuilt twice and re-pinned: source tar
  `c598507f5f2cceb2d1a78842ff4aebf5a073187f7fcc3f6eed13644a41ca8da5`,
  player ZIP
  `72aefadec88ff3dd0fe07b9ae2cd0a09bc45a2eefe4cb4af989f554a2e886153`
  (12,557,965 bytes) and metadata
  `9fe7648c2bfbd5c1281995cb93aa588a55a6a3484d457bfcd0944ecd4af05da9`.
  The suite increased to 227 tests.
- Run `47927811467` on commit `b2d9f7581c0ce63e5bb877c27d17aee23f8815b8`
  passed Linux, macOS 15 Intel and Windows 2022. All three produced the same
  source tar `c598507f...`; Linux produced the reviewed ZIP, Windows produced
  `2efe44c5...` (12,557,964 bytes, Python 3.11.9) and macOS produced
  `abed0db6...` (12,559,249 bytes, Python 3.11.9) with only the expected
  `fsevents/LICENSE` addition. Runtime assets matched the reviewed Linux bundle.
  The main CI run `47927811541` also passed.
- SH-09e is complete. SH-09 remains Partial only for production release
  approval/retention and final release review.


### Delivery 20: experimental GUI ZIP import, 2026-12-08

Implemented as SH-01d:

- Add authenticated `POST /api/import` for one raw `application/zip` body. It
  keeps the existing Host, exact Origin, Fetch Metadata and 256-bit token checks,
  rejects chunked/encoded/ambiguous framing and bodies over the standard 32 GiB
  cap, and streams at most 64 KiB blocks to a hidden owner-only temporary file.
- Upload and validation use one cancellable operation budget with the 512 MiB
  disk reserve and a 15-minute upload deadline. The existing validated importer
  runs in the normal background job, so `/api/status` and `/api/library` remain
  responsive; Cancel works during upload and import. Temporary and staging files
  are removed on success, failure and cancellation.
- Add an accessible **Import ZIP** file input and button. Imports create a new
  random library entry each time (no deduplication), normalize V1/V2 packages to
  schema-2 data-only entries, and use the application player. Embedded
  launchers/player code are ignored. The UI and docs explicitly state that
  structure/integrity are checked but the package and sender are not
  authenticated. Download/export still default to schema 1.
- Tests cover V1/V2 ZIP upload, auth/framing/size rejection, invalid package
  cleanup, cancellation, temporary-file privacy, library refresh, localized
  upload/import states and the authenticity warning. The suite is 233 Python
  tests and 34 Node contracts. Chrome is not required for this slice.

SH-01 remains Partial. The GUI folder/native picker, trusted/authenticated
opener, migration, historical player profiles, real BBB matrix and default
data-only activation remain pending; default activation stays gated by
SH-05/SH-09.


### Delivery 21: POSIX rooted write publication, 2026-12-08

Implemented as SH-07c:

- Add `StorageRoot`, an existing-directory anchor opened with no-follow POSIX
  directory flags. Relative writes, atomic JSON replacement, directory creation,
  rename/link publication, unlink and directory sync use `dir_fd` operations on
  supported POSIX systems; unsupported platforms keep an explicit best-effort
  path fallback and are not claimed as hardened.
- Writable opens now reject non-regular files and files with multiple hard links
  before truncation or append, preventing pre-planted FIFO/hardlink targets from
  being modified. Existing `O_NOFOLLOW`/`O_NONBLOCK` checks remain.
- `pack` now creates its temporary ZIP through the anchored target-directory
  handle, verifies it, publishes with no-overwrite `linkat`, removes the temporary
  entry and syncs the directory. Root replacement/swap cannot redirect the
  publication.
- Tests cover a root path renamed and replaced by a symlink while the descriptor
  remains anchored, hardlink write rejection without changing the external
  inode, existing export verification/no-overwrite behavior and cleanup. The
  suite is 236 Python tests and 34 Node contracts.

SH-07 remains Partial. Archive/import staging writes, shared/exclusive
playback/import locks, full in-place writer policy, weak/removable/network
filesystem detection, Windows ACL/junction support and broader crash injection
remain for later SH-07 slices.


### Delivery 22: rooted transfer publication, 2026-12-08

Implemented as SH-07d, partial scope:

- `Transfer` now opens a `StorageRoot` for the shared output parent and uses
  relative state/part paths. Transfer receipts and parts are written, synced,
  hashed and published through the rooted API; a completed receipt is durable
  before the part is renamed into `recording/`.
- State reads, target cache checks, part offsets, HTTP 416 cleanup and final
  publication no longer use path-based `Path.replace`/`fsync_file`/`open_private`.
  Existing range, resume and cancellation behavior is preserved.
- `StorageRoot` gained rooted `stat`, read, digest, chmod, parent creation,
  temporary directories, cross-root replacement, directory publication and
  no-follow recursive cleanup, with path fallback on unsupported platforms.
- Tests remain green at 236 Python and 34 Node contracts. Archive state/journal/
  manifest/generated writes and importer staging/publication still use the older
  path helpers; those migrations, shared locks, Windows and weak filesystems
  remain pending.

SH-07 remains Partial.


### Delivery 23: rooted importer and archive metadata, 2026-12-08

Implemented as SH-07e, partial scope:

- Import operations now hold one `StorageRoot(library)`, create `.import-*` staging
  with a private rooted `temp_directory`, write staged files and the normalized
  manifest through rooted primitives, publish with `rename_directory` without
  overwriting an existing target, and clean up with `remove_tree`.
- Archive downloads now hold a `StorageRoot(output)` inside the existing download
  lock for `.download-state.json`, the ownership journal and the initial
  manifest snapshot. The final state snapshot also uses the anchored root.
- Importer staging/publication and archive state/journal writes no longer use
  path-based `write_json`/`open_private`/`rename` on descriptor-capable POSIX.
  Existing receipt-before-publication, cancellation, no-overwrite and recovery
  behavior is preserved.
- Archive generated player/runtime/launcher/license stages and final manifest
  writes still use the older path helpers; those, shared locks, Windows/junction,
  weak filesystems and crash injection remain for later SH-07 work.
- Tests remain green at 236 Python and 34 Node contracts.

SH-07 remains Partial.


### Delivery 24: rooted archive generated and final publication, 2026-12-08

Implemented as SH-07f:

- Generated player/runtime/launcher/license stages now use the held archive
  `StorageRoot`: rooted parent creation, stage write/truncate, executable chmod,
  file fsync, rooted digest, journal append with fsync, then rooted rename into
  the final path. Generated-file collision and inventory hashes use rooted
  operations; recording/data-only inventory reads remain path-based.
- Final schema-1 and schema-2 manifests are written through the rooted JSON
  temporary/replace path. Data-only symlink and out-of-contract cleanup remain
  path-based in this slice.
- Journal-before-publication and resume/recovery ordering is preserved;
  cancellation before/after publication leaves only recoverable stages or a
  journal entry whose absent target is ignored.
- Tests remain green at 236 Python and 34 Node contracts. Data-only cleanup
  migration, shared locks, Windows/junction, weak filesystems and broader crash
  injection remain pending.

SH-07 remains Partial.


### Delivery 25: rooted shared/exclusive locks, 2026-12-08

Implemented as SH-07g, partial scope:

- `file_lock` now supports shared/exclusive modes on POSIX; Windows keeps an
  exclusive fallback. `file_lock_beneath` acquires the lock through a held
  `StorageRoot`, rejecting symlinked/hardlinked lock leaves through the rooted
  writable-open checks.
- Archive downloads and importer publication now use rooted exclusive locks
  (`.download.lock`, `.import.lock`) instead of path-based lock acquisition.
  Lock lifetime still covers the existing download/import critical sections.
- `file_lock_beneath` rechecks the lock inode after acquisition, and archive
  opens its `StorageRoot` under an outer `finally` so lock contention cannot leak
  a directory descriptor.
- Playback/export/verify shared-lock integration, data-only cleanup, Windows
  shared-lock behavior/ACL/junction, weak filesystems, in-place writers and
  broader crash injection remain pending.
- Tests remain green at 237 Python and 34 Node contracts.

SH-07 remains Partial.


### Delivery 26: read-side shared locks, 2026-12-08

Implemented as SH-07h:

- `file_lock_beneath(..., shared=True, create=False)` opens an existing lock
  read-only and acquires a POSIX shared lock. `archive_read_lock` uses the
  per-archive `.download.lock`; downloaded archives are shared-locked for
  verify/pack/playback, while lockless imported snapshots remain readable
  without creating files. A missing lock with `.download-state.json` fails
  closed.
- `verify` and `pack` hold a shared archive lock across manifest snapshot,
  source verification, ZIP creation and final verification. GUI playback holds
  it from verification until the playback server closes; CLI playback holds it
  through `serve`.
- Archive writers keep the exclusive `.download.lock`; imported recordings are
  lockless immutable snapshots in this slice. Read-only archives with an
  existing lock can be shared-locked. Windows uses a lockless read-side fallback
  until shared byte-range locks are implemented.
- Tests are green at 238 Python and 34 Node contracts. Windows shared-lock
  semantics, data-only cleanup migration, weak filesystems, in-place writers and
  crash injection remain pending.

SH-07 remains Partial.


### Delivery 27: rooted data-only cleanup, 2026-12-08

Implemented as SH-07i:

- Add rooted `listdir`, iterative no-follow `walk` and best-effort
  `fsync_directory` primitives to `StorageRoot`.
- Data-only cleanup now enumerates `recording/` through the held root, removes
  symlinks, special files and out-of-contract files with rooted unlink, records
  issues and affected parent directories, and inventories surviving allowed
  files through rooted digest. Output-root names and types are validated through
  the rooted listing.
- Affected directories are fsynced before the schema-2 manifest is written; the
  manifest uses the existing rooted JSON temporary/replace path. Path fallback
  remains best-effort and is not a Windows/weak-filesystem claim.
- Tests are green at 239 Python and 34 Node contracts. Windows ACL/junction,
  weak/removable/network filesystems, in-place writers and broader crash
  injection remain pending.

SH-07 remains Partial.


### Delivery 28: read-side single-link policy, 2026-12-08

Implemented as SH-07j:

- `open_regular`, `open_beneath` and `StorageRoot.open` now require regular
  files with exactly one hard link, extending the writable-open policy to reads.
  `file_identity` includes `st_nlink`, and path-based `file_lock` rejects
  hardlinked lock leaves.
- Library metadata loading uses `open_beneath` with a bounded read and identity
  recheck. Recording verification, export, import sources, playback and hashes
  inherit the single-link rejection.
- Tests cover read/lock hardlink rejection with unchanged external inodes and
  the existing write/publication policy. The suite is 240 Python tests and 34
  Node contracts.
- Same-inode in-place writers, Windows ACL/junction, weak filesystems, crash
  injection and orphan cleanup remain pending.

SH-07 remains Partial.


### Delivery 29: archive crash-temporary recovery, 2026-12-08

Implemented as SH-07k, partial scope:

- Exact `.download-state.json.<16hex>.tmp` and `manifest.json.<16hex>.tmp`
  root temporaries are recognized as crash work by resume preflight, cleaned
  under the exclusive archive lock through `StorageRoot`, and ignored by
  verification. Unknown files and symlinked/near-miss names remain fail-closed.
- The cleanup removes only regular single-link files, fsyncs the root and then
  proceeds with normal state/journal recovery.
- Tests cover a completed archive with injected root temporaries and a clean
  resumed download. Broader orphan cleanup (transfer stages, importer/upload
  staging, pack temps, player cache), Windows/weak filesystems, in-place writers
  and power-loss injection remain pending.
- The suite is 242 Python tests and 34 Node contracts.

SH-07 remains Partial.


### Delivery 30: rooted GUI upload temporary, 2026-12-08

Implemented as SH-07l, partial scope:

- GUI import uploads now create their hidden temporary through a held
  `StorageRoot` with exclusive private creation instead of `tempfile.mkstemp`.
  The existing upload framing, token/Origin/Host checks, budget, deadline and
  cleanup behavior are unchanged.
- Player cache preparation now uses `StorageRoot`, rooted lock, private
  temporary directory, exclusive writes and rooted directory publication.
  Launch/access HTML files use rooted exclusive creation. Upload success/failure
  cleanup reopens the library root and unlinks only the request-created temp;
  a swapped/symlinked root fails closed. Player target preservation now handles
  regular files and directories; cache verification reads remain path-based.
- The write policy is: new visible/transient files use exclusive `xb`; hidden
  resumable staging may use `wb`/`ab` under its lock; published files use
  temp/replace/rename. Same-inode mutation after open, broader crash/orphan
  cleanup, Windows and weak filesystems remain pending.
- Tests remain green at 244 Python and 34 Node contracts.


### Delivery 31: crash-safe application work cleanup, 2026-12-08

Implemented as SH-07m, completing the reopened Task 1 scope:

- Archive downloads clean exact `.transfer` JSON temps, generated stages and
  receipt-less parts under the exclusive `.download.lock`; receipts, paired
  resumable parts and unknown names are preserved.
- Importer holds `.import.lock` across stale `.import-<16hex>` cleanup, staging,
  copy, manifest and publication; only exact staging directories are removed.
- GUI startup removes exact `.import-upload-<16hex>.zip` files older than 24
  hours; recent/unknown names are preserved. Player preparation uses
  `preparing-<sha>-<token>` and cleans current-sha stages under the player lock.
- Tests cover cleanup and preservation for all four namespaces; the suite is
  248 Python tests and 34 Node contracts.
- Windows/weak filesystems, user-destination pack partials, same-inode writers,
  path-based player cache verification and power-loss injection remain pending.

SH-07 remains Partial.


### Delivery 32: in-place and path-based write residuals, 2026-12-08

Implemented as SH-07n:

- `ensure_player` freshness verification now walks and digests through the held
  `StorageRoot`, so a cache-root swap cannot redirect verification or repair.
  Target-preservation selection also uses the held root.
- `open_private("xb")` now removes the just-created leaf when post-create
  validation or `fdopen` fails, in both path and rooted implementations. Cleanup
  is identity-checked on a best-effort basis; a same-directory race remains.
- Regression tests cover root swap and failed exclusive-create cleanup. Existing
  publication checks continue to reject non-regular or multiply linked sources.
- Full same-inode mutation after open, downstream path-based player inventory/
  hash reads, Windows/weak filesystems, user-destination pack partials and
  power-loss injection remain pending.

SH-07 remains Partial.


### Delivery 33: GUI extracted-folder path import, 2026-12-09

Implemented as SH-01e:

- Add authenticated `POST /api/import-folder` with a JSON absolute-path body,
  existing Host/Origin/Fetch-Metadata/token checks, 4 KiB body bound and strict
  field/type validation. Paths must be absolute, existing directories, not
  symlinks, and outside the library in either direction.
- Reuse the validated folder importer and standard budgets; cancellation,
  staging cleanup and publication are unchanged. Import cleanup no longer
  unlinks a library entry whose name matches a selected source folder.
- Add a localized folder-path field/button to the GUI. This is an interim path
  input, not a native folder picker.
- Tests cover folder import, same-basename preservation, relative/missing/
  inside-library rejection and framing. The suite is 254 Python tests and 34
  Node contracts.
- Native folder picker, trusted/authenticated opener, migration and default
  data-only activation remain pending.

SH-01 remains Partial.


### Delivery 34: production release governance, 2026-12-09

Implemented as SH-09f:

- Add `docs/release-governance.md` defining roles, evidence pack, SH-07
  residual-risk acceptance, retention, independent final review and tag
  preconditions.
- Explicitly separate governance from release authorization: no tag, release,
  deployment, SH-01/SH-05 activation or workflow change is part of this slice.
- Clarify that `SHA256SUMS` covers four payload files and that the workflow
  cannot verify repository tag/immutable-release settings.
- SH-09 remains Partial until a production release executes this governance and
  the final review passes; `v0.0.0` remains non-production test evidence.



### Delivery 35: path-based lock denial, 2026-12-09

Implemented as SH-02a:

- The path-based `file_lock` helper now maps permission/OS errors opening a lock
  file to the existing fail-closed storage error instead of leaking a raw
  `PermissionError`. Production lock paths already use `file_lock_beneath`,
  which had this mapping.
- Regression test covers denied lock opens. Owner-only access-file creation and
  capability separation remain covered by existing tests.
- The native two-user harness, cross-user API/playback probes, lock-leaf owner
  checks, access-file ownership checks and private existing-root policy remain
  pending. The current
  environment has no passwordless privilege escalation for creating test users.

SH-02 remains Partial.


### Delivery 36: native Linux cross-user isolation, 2026-12-09

Implemented as SH-02b:

- Add `tests/test_native_isolation.py`, which runs an outsider account through
  `sudo -n -u` and probes the app API, playback server, access file, library,
  lock file and `/proc`.
- Verified the outsider receives 403 without the token, 404 for a guessed
  playback capability, cannot read the 0600 access file or 0700 library, cannot
  open the owner lock, and cannot read the owner's `/proc` environment or
  descriptors. The owner positive controls still succeed.
- The test skips when the dedicated accounts or passwordless switch are absent.
  Windows/macOS native checks and full browser recovery remain pending.

SH-02 remains Partial.


### Delivery 37: caption, poll and media fixture coverage, 2026-12-09

Implemented as SH-06c:

- Add parser/path regression coverage for caption locales and external URLs,
  poll local/external references, VTT header handling, and media/caption/poll
  filename policy.
- Extend content-policy fixtures to accept exact media and 64-character caption
  names while rejecting lookalikes, query/fragment/backslash paths and oversized
  caption names.
- This is fixture/unit coverage only. Poll/caption rendered-DOM assertions,
  malicious media browser fixtures, Trusted Types, Firefox/Safari and real BBB
  remain pending.

SH-06 remains Partial.


### Delivery 38: poll text-escaping browser check and caption fixture, 2026-12-09

Implemented as SH-06d:

- Add a synthetic poll with HTML-looking question text and a caption cue
  containing HTML-looking text to the sanitized browser fixture.
- Extend `tools/browser_smoke.mjs` to assert the poll question renders as
  escaped text with no injected elements/event attributes/sentinel and zero
  external requests.
- The browser smoke passed on Chrome with the generated sanitized archive.
- Caption track activation/rendering assertions remain pending because the
  current player smoke does not expose a loaded caption track; Trusted Types,
  Firefox/Safari and real BBB remain pending.

SH-06 remains Partial.


### Delivery 40: malformed media rejection, 2026-12-09

Implemented as SH-06e:

- Archive validation now parses the MP4 top-level box chain (allowing leading
  free/skip boxes), checks WebM EBML magic, removes invalid media, discards its
  ownership entry and reports the issue.
- Regression tests cover HTML/SVG disguised as WebM/MP4, an HTML body containing
  `ftyp`, empty WebM, a valid MP4 and an MP4 with a leading free box. Invalid
  downloads remain incomplete with no retained file.
- Browser caption activation, Trusted Types, Firefox/Safari and real BBB remain
  pending.

SH-06 remains Partial.


### Delivery 41: caption track browser assertion, 2026-12-09

Implemented as SH-06f:

- Browser smoke now resolves the video.js player, activates the `es` caption
  track and waits for parsed cues instead of inspecting the native `<video>`
  text-track list.
- The sanitized fixture's caption cue renders as inert text: no `<img>`/active
  elements, event attributes or sentinel, with zero external requests.
- Browser smoke passed on headless Chrome. Trusted Types, Firefox/Safari and real
  BBB remain pending.

SH-06 remains Partial.


### Delivery 42: Firefox browser smoke, 2026-12-09

Implemented as SH-06g:

- Add `tools/browser_smoke_firefox.mjs`, a raw W3C WebDriver smoke using
  Firefox/geckodriver against the sanitized fixture.
- It verifies poll text escaping, caption cue inertness, presentation visibility,
  sentinel absence and no resource-timing external requests. Media decode is
  reported separately (`mediaReady`) because headless Firefox returned 0.
- Chrome smoke remains unchanged. Safari and real BBB remain pending.

SH-06 remains Partial.


### Delivery 43: Trusted Types feasibility, 2026-12-09

Implemented as SH-06h as a non-production probe:

- Chrome smoke gained `--probe-trusted-types`, injecting
  `require-trusted-types-for 'script'` on the document response via CDP Fetch
  interception without changing production CSP.
- With strict enforcement, the pinned player stopped before playback and
  emitted six `TrustedHTML` assignment violations on the synthetic fixture.
  Strict Trusted Types is not viable for the current player bundle without
  player overrides/rebuild; a default-policy/allowlist route was not evaluated.
- Decision: defer production Trusted Types enforcement; keep the probe as
  evidence. Safari and real BBB remain pending.

SH-06 remains Partial.


### Delivery 44: bounded caption and poll JSON validation, 2026-12-09

Implemented as SH-08a:

- Add shared JSON depth/node/string bounds and reject NaN/Infinity
  (including positive overflow such as `1e309`).
- Validate `captions.json` as a bounded list of objects with unique safe locales
  and string `localeName`/`url`; validate `polls.json` as a bounded list with
  optional answer/type/timestamp/vote fields checked when present.
- Keep unknown fields for BBB compatibility; no exact-key schema yet.
- Tests cover valid full caption/poll fixtures, duplicate/invalid locales,
  malformed poll answers and non-finite values. Delivery 45 adds importer/play
  revalidation; exact-key schemas, canonical identity and fuzzing remain
  pending.

SH-08 remains Partial.


### Delivery 45: import and playback document revalidation, 2026-12-09

Implemented as SH-08b:

- Import now re-parses declared recording documents from private staging before
  publication, using the same bounded parser as download.
- Playback verification re-parses declared documents after hash/size checks;
  tampered or structurally invalid documents are rejected as not ready.
- Tests cover malformed-declared-document import and playback rejection.
- Broader schemas, canonical identity, fuzzing and XML/TLdraw bounds remain
  pending.

SH-08 remains Partial.


### Delivery 46: canonical path identity, 2026-12-09

Implemented as SH-08c:

- Centralize `path_identity` as NFC(casefold(NFC(name))) and use it in manifest
  and ZIP import alias checks.
- `safe_relative` now rejects C1 controls, surrogates and explicit bidi controls
  while retaining non-control Unicode paths (single-codepoint emoji included;
  ZWJ sequences remain outside the current manifest policy).
- Tests cover NFC/NFD identity, case aliases, bidi/C1 rejection and ZIP
  document revalidation.
- Broader exact schemas, parser fuzzing and XML/TLdraw bounds remain pending.

SH-08 remains Partial.


### Delivery 47: canonical fuzzing and ZIP aliases, 2026-12-09

Completes SH-08c:

- Add a seeded deterministic corpus for path safety/identity and document
  parser truncation/entity/NaN cases.
- Add ZIP fixtures with NFC/NFD and case aliases; imports reject without
  publishing or leaving staging.
- Broader exact schemas and XML/TLdraw bounds remain pending.

SH-08 remains Partial.

## Target architecture decisions

### Recording package version 2

The recommended package is data-only:

```text
recording-package/
  manifest.json
  recording/
    metadata.xml, shapes.svg, cursor.xml, ...
    presentation/, video/, deskshare/, ...
```

Version 2 must not contain `play.py`, `runtime/`, `Play.bat`, `Play.command`, or
`Play.sh`. It also must not carry `index.html`, application JavaScript, the
compiled player, player source, or player assets. The manifest records observed
source metadata, required capabilities, the exporter version, and a versioned
playback data-contract identifier without supplying player code or claiming an
unverified compatibility range. The trusted application opens either an
extracted package or the ZIP itself and supplies the player, local server, and
runtime.

Recording data can still contain active formats such as SVG and notes HTML.
They remain untrusted data, are accepted only at defined BBB paths and types,
and are rendered through the trusted player's restricted data-handling paths.
They are never treated as application code or a top-level executable document.

Legacy version 1 packages remain readable as data. The trusted application must
ignore their embedded launchers, runtime, and player bundle; validate their
manifest and paths; select only known recording data members; and use its own
trusted player. Existing version 1 ZIPs do not gain authenticity retroactively.

Manifest hashes continue to mean integrity only. Application release signatures
establish application provenance; sender or institutional signatures for a
recording package may be added separately and must use keys trusted outside the
package.

The data-contract identifier is derived from the validated resource schema and
observed capabilities, never from the playback URL, recording year, or an
invented BBB version. An unknown server version remains unknown. The application
maintains a release-controlled catalog mapping those contracts and capabilities
to bundled, trusted player profiles. Only mappings backed by compatibility
evidence may be added. A conservative fallback for an unknown server version is
allowed only when its actual resource contract matches a tested profile;
otherwise the package is reported as unsupported.

A future application must keep every still-supported historical profile bundled
locally, including any required SVG, TLdraw v1, or TLdraw v2 player variant. It
must never download a player merely to open an archived package and must never
execute one supplied by the package. The catalog is covered by the application's
external release signature and provenance from SH-09.

### Local capability model

The GUI has a 256-bit launch capability. Public static assets may load without
it, but every API response containing state or data requires it. The launcher
passes it in the URL fragment; trusted GUI JavaScript validates it, copies it to
origin-and-port-scoped `sessionStorage`, and immediately removes it from visible
history with `history.replaceState`. API requests send it in a custom header.
Refresh and language changes recover it from `sessionStorage`; exiting clears it.
No authentication cookie is used because cookies do not isolate loopback ports.
The capability is never returned by a public endpoint or persisted as a reusable
long-term browser secret.

Each playback server gets a separate 256-bit capability passed in a URL fragment.
The trusted player copies it to that playback origin's `sessionStorage`, clears
the fragment, and constructs an unguessable capability-prefixed base path for all
recording data. Fetch, image, media, caption, and other URLs use that base; nested
relative recording references must remain below the same prefix. Trusted static
player assets may load without it, but recording data may not. The player page
itself therefore has no capability in its visible path after bootstrap. The
playback capability is not the GUI capability, has no API privileges, and expires
on shutdown, idle timeout, or explicit release. `Referrer-Policy: no-referrer`,
logs, errors, and diagnostics must prevent disclosure. This requires a reviewed
local adaptation of the official player and tests for every resource-loading
path.

This model protects against port scanning and unauthenticated native HTTP
clients. It does not claim to defeat a process that can inspect the owning
user's browser memory or fully control that user's session. Abuse tests cover a
different loopback port, cross-site navigation, browser refresh, back/forward,
tab duplication, session restoration, playback resource variants, expiration,
and a second OS user.

### Network policy

HTTPS and same-origin resource retrieval are the default. The policy classifies
the initial origin and every resolved connection using canonical IPv4 and IPv6
addresses. Cross-origin redirects are rejected by default. Cleartext or private
initial origins require a specific user confirmation that names the origin and
applies only to that download.

Confirmation of one private origin does not authorize another origin, a
redirect, a changed port, or a public hostname that later resolves to a private
address. Validation must apply to the address actually used for the connection,
including proxy behavior, rather than only to a preliminary DNS lookup.
Environment proxy settings are disabled by default. A future explicit proxy mode
must identify and authorize the proxy separately and demonstrate that destination
and redirect policy cannot be bypassed by proxy-side DNS resolution.

## P0 work

### SH-01: data-only archives and trusted opening

Addresses: SEC-01.

Implementation:

1. Define manifest schema version 2 and document its trust semantics.
2. Stop copying runtime, platform launchers, and bundled player code/assets into
   newly saved library entries and exported recording ZIPs; record playback
   contract and capabilities as data instead.
3. Add trusted-application actions to open or import a recording ZIP and an
   extracted recording directory.
4. Validate all entries before extraction or serving: count, sizes, canonical
   paths, types, duplicates, symlinks, and aggregate extracted size.
5. Read version 1 archives as data while ignoring their executable runtime and
   bundled player and accepting only known recording data members.
6. Add clear UX for corrupted, unsupported, unsigned, and legacy packages.
7. Update sharing instructions so recipients obtain the application separately.
8. Implement the format and legacy importer before SH-05/SH-09 if useful, but do
   not switch the default export or call the opener trusted until the packaged
   runtime and externally verifiable application artifact are available.

Acceptance criteria:

- Opening a modified `play.py`, launcher, or runtime member from a legacy archive
  never executes it.
- A version 2 export contains no native, Python, or JavaScript application/player
  code; active recording formats are confined to approved data paths and uses.
- A newly saved local recording also contains data only; playback maps the
  application's verified player without copying it into the recording folder.
- An archive with traversal, aliases, symlinks, duplicate canonical paths, or an
  exceeded extraction budget is rejected before writing outside a controlled
  staging directory.
- Existing authorized version 1 recordings play through the trusted application
  without executing their embedded runtime or player code.
- Moving a version 2 ZIP and opening it with a separately installed application
  works offline.
- A package created by the previous supported application release opens offline
  in the new release using an evidence-backed catalog entry, or receives an
  explicit unsupported-contract error without fetching or executing package code.
- The offline cross-version matrix covers SVG, TLdraw v1, and TLdraw v2 contracts
  and every BBB 2.3–4.0 branch for which the project claims evidence. Unknown
  versions are selected only by a matching tested resource contract.

Validation:

- Unit tests for format versions, malicious ZIP entries, ignored legacy runtime,
  and integrity failures.
- Legacy tests in which the manifest relabels player or JavaScript as recording
  data, uses double extensions, case or Unicode aliases, lists unexpected HTML
  or script paths, omits members, or supplies duplicate canonical paths. Import
  decisions must not trust the manifest `kind` field.
- Distribution test using a package built independently from the recording.
- Windows, macOS, and Linux opening and path tests.
- Independent security review before changing the default export format.

Migration and rollback:

- Continue reading version 1; never generate it by default after the migration.
- If a temporary compatibility export remains, label it executable and unsafe
  for untrusted distribution. Do not silently downgrade version 2.

### SH-02: protect loopback APIs and playback with capabilities

Addresses: SEC-02 and part of SEC-07.

Implementation:

1. Remove the token from unauthenticated `/api/session` responses.
2. Require the launch capability for session, status, library, and every mutation.
3. Keep Host, exact Origin, Fetch Metadata, JSON, and body-size checks as
   independent layers.
4. Add a distinct capability path to every playback server.
5. Redact capabilities from logs, diagnostics, referrers, browser history, and
   persisted application state.
6. Implement and test the fragment-to-`sessionStorage` handoff, renewal, and
   cleanup without a public token endpoint or authentication cookie.
7. Define safe `--no-browser` handoff and recovery behavior without publishing a
   reusable token to other local users.
8. Document that loopback alone is not an authentication guarantee.
9. Before capability validation, apply short request-header/body deadlines and
   a basic bound on unauthenticated concurrent connections.

Acceptance criteria:

- A native client that only knows the port cannot read session, status, library,
  or playback content and cannot invoke any action.
- Wrong, missing, expired, GUI-for-playback, and playback-for-GUI capabilities
  all fail closed.
- Browser refresh and supported language changes retain normal operation without
  persisting the secret beyond the running session.
- Another service on a different loopback port cannot receive or reuse the
  browser credential, including through cookie scoping or forced navigation.
- Existing CSRF, Host, Origin, CSP, and isolation tests continue to pass.
- Slow or parallel unauthenticated clients cannot allocate unbounded request
  threads while attempting to discover a valid capability.

Validation:

- Tests that simulate a native local attacker with arbitrary headers.
- Cross-site browser tests, including missing Fetch Metadata.
- Multi-user or separately sandboxed process test on supported platforms.
- Capability-redaction review of stdout, errors, URLs, history, and reports.
- Back/forward, duplicated-tab, restored-session, and expired-session behavior.

### SH-03: SSRF-safe download networking

Addresses: SEC-03 and SEC-06.

Implementation:

1. Introduce a single network-policy component used by initial URLs, redirects,
   retries, and resumed transfers.
2. Canonicalize and classify IPv4, IPv6, IPv4-mapped IPv6, link-local, private,
   loopback, multicast, unspecified, NAT64, and metadata destinations.
3. Reject cross-origin redirects by default and validate every allowed redirect.
4. Bind validation to the actual connection address and TLS server name. The
   implemented approach freezes validated DNS answers per job and connects
   directly to those numeric endpoints instead of resolving again at each hop.
5. Disable environment proxies by default. Any future explicit proxy mode must
   authorize the proxy separately and prove that it cannot silently bypass
   destination policy.
6. Require HTTPS by default. Add a GUI and CLI confirmation mechanism for an
   explicitly chosen private or HTTP origin.
7. Ensure retries and resume cannot change the authorized origin or network
   class without new confirmation.

Acceptance criteria:

- Direct, redirected, DNS-rebound, proxy-routed, and IPv6 representations of
  prohibited destinations fail before an HTTP request reaches them.
- A confirmed internal BBB origin works, but cannot redirect to a different host
  or port.
- Public HTTPS BBB downloads and current authorized samples continue to work.
- TLS verification and HTTPS-to-HTTP downgrade rejection remain enabled.

Validation:

- Deterministic fake-resolver and fake-connection tests for all address classes.
- Redirect chains crossing scheme, host, port, and address class.
- DNS rebinding and proxy simulations without contacting real internal services.
- Browser UX tests for private and cleartext confirmation.

### SH-04: aggregate budgets, cancellation, and disk protection

Addresses: SEC-04 and complexity portions of SEC-11.

Implementation:

1. Measure file counts, total bytes, largest resources, dependency depth, and
   duration across authorized recordings and synthetic edge fixtures.
2. Define documented defaults for aggregate bytes, files, dependency depth,
   references per document, document structures, wall-clock duration, and
   concurrent requests. Keep an advanced override within an absolute hard cap.
3. Share one atomic budget across all worker threads and enforce it before and
   during streaming, including responses without `Content-Length`.
4. Preserve a documented free-space reserve and recheck it during transfer and
   ZIP creation.
5. Add a cancel operation that stops discovery and network reads, closes work
   promptly, and leaves a safe resumable state.
6. Replace per-resource full owned-list rewrites with bounded or incremental
   state management.
7. Bound export entry count, uncompressed size, and compression behavior.
8. Treat limits as a documented product contract, not as proof that every
   possible BBB 2.3–4.0 recording size is supported. Collect additional
   authorized large and long legitimate recordings before choosing defaults.
9. Make an override specific to one confirmed download, visibly preserve the
   absolute hard cap and free-space reserve, and never offer a global
   "disable limits" switch.

Acceptance criteria:

- Boundary tests stop at exactly the documented budget without overshoot beyond
  one bounded in-memory block.
- Fan-out, chain, slow-drip, missing-length, and highly compressible payloads
  cannot exhaust the configured disk or run indefinitely.
- Cancellation completes within a documented short interval and a later resume
  does not adopt unverified data.
- Defaults accept all authorized samples used to derive them and show a clear,
  actionable error when a legitimate larger recording needs an override.
- Compatibility documentation separates validated content formats from validated
  recording-size envelopes and does not extrapolate from the current five samples.

Validation:

- Fake-server tests for each budget independently and in combination.
- Concurrent budget accounting under four workers.
- Low-disk and ZIP expansion simulations.
- End-to-end cancel/resume browser test.

### SH-05: supported runtime and simple secure distribution

Addresses: SEC-05 and supports SEC-01/SEC-13.

Implementation:

1. Define a support policy based on active upstream security support, not syntax
   compatibility alone.
2. Reject end-of-life runtimes with a clear, localized message.
3. Deliver signed application packages containing a maintained runtime for
   Windows and macOS, plus a concrete self-contained and externally verifiable
   Linux package. P0 cannot complete while any documented end-user platform still
   requires the user to choose or maintain an unsupported Python runtime.
4. Record exact runtime, TLS, XML, ZIP, and browser versions in release evidence.
5. Define an update path for urgent runtime and bundled-player security fixes.
6. Define and test a browser support policy requiring a vendor-supported,
   security-updated browser for untrusted media, SVG, and player content.

Acceptance criteria:

- Python 3.8 and other end-of-life versions cannot silently run network and XML
  processing in a supported release.
- A non-technical user can install or open the supported application without
  choosing a Python version manually.
- Runtime security updates can be shipped without changing recording packages.
- Source users receive an explicit supported-version error and upgrade path.

Validation:

- Version-boundary tests and execution on each supported runtime/platform.
- Signed-package verification and clean-machine installation tests.
- Clean-machine installation and update tests on Windows, macOS, and Linux.
- Release checklist exercise for a simulated urgent dependency update.

## Additional P0 and P1 work

### SH-06: playback content and lifecycle hardening

Priority: P1.
Addresses: SEC-07 and SEC-08.

Implementation:

- Retain the playback capability from SH-02 and add idle expiration, explicit
  release, and a bounded number of concurrent players.
- Reject cross-site Fetch Metadata where compatible and send CORP, CSP,
  `nosniff`, `no-referrer`, and appropriate opener policy.
- Retain inventory-only serving, but distinguish trusted player code from
  recording data and reject unexpected executable dependency types.
- Prevent downloaded HTML from executing when directly navigated.
- Evaluate Trusted Types and stricter sanitized-content policies, including
  removal or scoping of styles and safe external-link behavior.
- Maintain current DOMPurify and browser security review with malicious notes,
  chat, SVG, TLdraw, captions, polls, links, images, and media fixtures.

Acceptance criteria:

- A page from another site cannot embed or read playback resources.
- A recording cannot introduce an executable script dependency or globally
  restyle the trusted player UI.
- Closing or abandoning playback releases its listener within the documented
  timeout.
- BBB 2.3 through 4.0 player capabilities remain covered by compatibility tests.

### SH-07: private storage and race-resistant filesystem access

Priority: P0.
Addresses: SEC-09 and SEC-10.

Implementation:

- Create new application-controlled directories and files with owner-only
  permissions and appropriate Windows ACLs.
- Do not silently alter permissions on an existing user-selected library;
  inspect and warn instead.
- Replace check-then-open sequences with descriptor-relative no-follow operations
  where supported, with a fail-closed platform abstraction elsewhere.
- Hold locks across verify-to-serve and verify-to-pack transitions.
- Hash bytes while adding them to an export and verify the completed archive.
- Make metadata snapshots recoverable after abrupt process death or power loss
  without adopting unknown files; test termination during JSON temporary writes,
  journal appends, and publication/rename boundaries.
- Use `fstat()` for served descriptors instead of a later path stat.
- Detect filesystems that cannot provide required private permissions, locking,
  canonical identity, or no-follow behavior, including removable and network
  filesystems; warn clearly or fail closed for sensitive operations.

Acceptance criteria:

- Supported platforms prevent new recording content from being readable by an
  unrelated local user under normal filesystem semantics.
- Symlink swaps and file replacement during download, playback, and export fail
  without reading or writing outside the library.
- Exported bytes match the manifest that accompanies them.
- FAT/exFAT, network-share, and other weak-semantics behavior is explicitly
  tested, rejected, or documented as unsupported rather than assumed safe.

### SH-08: strict schemas, canonical path identity, and parser limits

Priority: P1.
Addresses: SEC-11.

Implementation:

- Define complete manifest schemas for every supported version and reject
  unexpected types, missing invariants, excessive cardinality, and duplicate
  logical paths.
- Create a canonical path identity using platform-neutral normalization,
  Unicode normalization, case folding, and control/bidirectional-character
  policy before scheduling or writing.
- Bound XML depth/elements/attributes/text, JSON depth/nodes/strings, TLdraw
  shapes, events, messages, captions, and polls under the shared budget.
- Strengthen media and image type validation where it can be done without
  decoding untrusted media outside a sandbox.
- Fuzz URL, XML, JSON, HTML reference extraction, manifests, paths, Range, and
  player data ingestion.

Acceptance criteria:

- Malformed types cannot break library listing, sorting, verification, or error
  reporting.
- NFC/NFD, case-only, reserved, encoded, and bidirectional aliases cannot create
  two logical entries for one physical path.
- Parser work remains bounded for documents at the byte limit.

### SH-09: reproducible and attestable supply chain

Priority: P0.
Addresses: SEC-13.

Implementation:

- Package from an explicit tracked-file inventory and fail on unexpected source
  or resource files.
- Compare player revision, lockfile digest, asset integrities, inner metadata,
  and bundle digest against one canonical reviewed lock.
- Build in an isolated environment with no production secrets and restricted
  network access.
- Generate SPDX or CycloneDX SBOMs for application, runtime, player, and assets.
- Run vulnerability and license scans on every release and periodically between
  releases, with documented exception ownership and expiry.
- Make application and player builds reproducible and compare independent build
  digests.
- Sign release artifacts and publish checksums, provenance, and verification
  instructions over an authenticated channel.
- Add a security policy and private vulnerability reporting instructions.

SH-09 is a P0 trust foundation. The minimum clean-build inventory, dependency
scan, SBOM, externally verifiable signature, and provenance must exist before
SH-01 becomes the default sharing flow. Further reproducibility breadth and
continuous monitoring may continue after that gate, but cannot replace the P0
trust anchor.

Acceptance criteria:

- An untracked file placed under application source or resources cannot enter an
  artifact.
- A coordinated modification of player ZIP and adjacent metadata that does not
  match the canonical lock fails packaging.
- A clean independent build reproduces the reviewed artifact or records an
  explained, bounded source of nondeterminism.
- Users and automation can verify artifact signatures without trusting files
  inside the artifact itself.

## P2 work

### SH-10: bound the local HTTP services

Addresses: SEC-12.

- Set request-header, body-read, and idle connection deadlines.
- Bound active request threads and expensive verification operations.
- Limit the listener backlog and repeated failures per client.
- Suppress version fingerprinting and avoid tracebacks containing local paths.
- Preserve media Range behavior and responsive shutdown.

Acceptance criteria include slow-header, stalled-body, connection-flood,
concurrent-play, broken-pipe, and clean-shutdown tests.

SH-02 must deliver a P0 subset before authentication: short request-header and
body-read deadlines plus a basic bound on unauthenticated concurrent
connections. SH-10 completes broader rate, queue, fingerprinting, and expensive
operation controls.

### SH-11: privacy UX and operational guidance

Addresses: SEC-09 and residual user risk.

- Explain that recordings may contain names, chat, links, voices, video, and
  institutional data.
- Warn when the chosen library appears shared or synchronized.
- Explain that room/date/time ZIP names disclose metadata.
- Distinguish integrity, application signature, recording authenticity, and
  sender trust in user-facing language.
- Provide safe cleanup and retention controls without deleting data implicitly.

All new text must be available in English, Spanish, and Portuguese and covered
by translation-key tests.

## Deferred hosted edition

### SH-12: separate hosted-service architecture

Addresses the deployment warning in the assessment. This is not an incremental
bind-address change and is not authorized by this plan alone.

A future hosted edition requires its own threat model and at least:

- Authenticated users, authorization, session management, and CSRF protection.
- Tenant-isolated storage and cryptographic object identifiers.
- Quotas, worker queues, cancellation, retention, and audit logs.
- Restricted egress and the full SH-03 network policy at the hosting boundary.
- TLS termination, production HTTP infrastructure, rate limits, and monitoring.
- A local companion or browser filesystem workflow if downloads and library
  discovery must remain on the user's computer.
- A design for end-to-end privacy and deletion of server-side temporary data.

Do not expose the current loopback server through a reverse proxy.

## Cross-cutting validation matrix

Every completed work item must identify and run the applicable checks:

| Area | Minimum evidence |
| --- | --- |
| Python behavior | Targeted unit tests, then the full suite |
| Browser contract | Node contract tests and real-browser smoke test |
| Local attack surface | Native HTTP client abuse tests, not browser-only tests |
| Filesystems | Linux plus actual Windows and macOS behavior |
| Recording compatibility | Synthetic SVG/TLdraw v1/TLdraw v2 and authorized real samples |
| Package compatibility | Legacy version 1 read path and version 2 export/open |
| Network policy | Fake DNS, redirect, proxy, IPv4, IPv6, and rebinding cases |
| Resource budgets | Boundary, concurrency, low-space, cancellation, and resume |
| Supply chain | SBOM, SCA, reproducibility, signature, and clean-build evidence |
| Review | Independent read-only review for each P0 item and security-sensitive P1 item |

No real private recording should be copied into Git, logs, screenshots, reports,
or test fixtures. Use authorized samples read-only and record only non-sensitive
technical evidence.

## P0 release-blocking gate

No new broadly distributed build may claim the priority findings resolved until:

- New shared recordings are data-only and legacy embedded code is never run.
- Ports alone provide no access to API state, actions, or playback content.
- Unauthenticated slow or concurrent connections are bounded before capability
  validation, even though the broader SH-10 service work remains open.
- Direct, redirected, rebound, and proxied SSRF cases are controlled while an
  explicitly confirmed internal BBB remains usable.
- Downloads and exports have enforced aggregate budgets, free-space protection,
  and cancellation.
- Supported distributions use a security-supported runtime with a practical
  update path for non-technical users.
- New private recording data is owner-only by default, and verified content
  cannot be swapped between validation and playback or export.
- Application artifacts are built from an explicit inventory, scanned, given an
  SBOM, reproducible or have bounded documented nondeterminism, and signed by a
  trust anchor that is not contained only inside the artifact.
- Full tests, required platform checks, compatibility samples, documentation,
  release evidence, and independent review have no unresolved blocking finding.

Completing P0 does not mark P1 or P2 complete and does not by itself establish
suitability for every sensitive environment. Before distribution, open P1/P2
items must be assessed against the intended threat model. Any accepted residual
risk must be documented with an owner, rationale, affected environments,
mitigation, and review date.
