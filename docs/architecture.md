# Architecture and product contract

## Goal

Preserve the playback experience of a published BBB recording in a portable
archive, independent of the original server and Scalelite.
The required scope includes recordings generated with BBB 2.3, 2.4, 2.5,
2.6, 2.7, 3.0, and 4.0. Required features are those available in the original
recording: audio, cameras, screen sharing, slides, whiteboard, cursor,
zoom, chat, notes, captions, polls, and playback controls.

The tool does not reconstruct unpublished data or provide live meeting
features. MP4 export may be added later; the interactive archive preserves
separate resources.

## Workflow

The primary entry point is a local browser application launched by `start.py`,
the platform launchers, or the portable zipapp. Users paste a URL and save,
watch, or export recordings. The CLI remains available for advanced use.

1. `recording.py` parses the URL, preserves installation prefixes, and determines
   the publication endpoint. The server version may be unknown.
2. `transfer.py` downloads to partial files, validates ranges/ETags, and finalizes
   files by renaming them. `network.py` supplies the per-download network policy:
   pinned validated addresses, verified TLS, no proxies, and same-origin redirects.
3. `recording.py` parses documents with size limits and discovers required
   references. External references are reported without their URLs.
4. `archive.py` checks dependencies, detects missing media, includes a standalone
   build, and generates the manifest.
5. `server.py` serves only the recording inventory over loopback, with HEAD,
   ranges, MIME types, and a policy that prevents remote connections.
6. `cli.py` provides downloads, information, verification, playback, and ZIP packaging.
7. `player.py` verifies and extracts the included player into a user cache.
   No repository checkout, build tools, or network access is needed for this step.
8. `app.py` provides the browser interface and managed library. Its API is bound
   to loopback and playback uses a separate origin and capability for each open
   recording.

## Archive format (schema 1)

```text
archive/
  manifest.json
  LICENSE
  play.py
  Play.bat, Play.command, Play.sh
  runtime/bbb_presentation_downloader/*.py
  recording/
    metadata.xml, shapes.svg, ...
    presentation/, video/, deskshare/, ...
    index.html, static/, offline-assets/
    player.json
    licenses/, sources/
```

Downloaded resources are preserved without modification. Collisions with player
files are prevented. `sources/` contains the modified application and its lockfile;
`licenses/` preserves third-party notices. The runtime allows the archive to be
moved to another computer with Python without installing the project.

Downloads use `.transfer/`, `.download-state.json`, and `.download.lock` outside the served tree.
These working files and the append-only .download-ownership.jsonl journal are
not included in the ZIP. Generated assets are staged under .transfer, journaled
with a complete hash, and atomically published before being added to the final
inventory.

The manifest records the schema, ID, download date, version supported by metadata
when available, exact player, files/sizes/hashes, capabilities, absent resources,
and issues. Its integrity does not provide a signature of authenticity.
Functional verification and the inventory are separate states.

Schema-1 manifests are validated before use: bounded reads (32 MiB), at most
100,000 inventory/list entries, typed metadata, timezone-aware creation dates,
valid hashes and sizes, approved inventory namespaces, duplicate-key rejection,
and Unicode-normalized/case-folded path conflict checks. These are manifest read
limits, not aggregate download budgets. Invalid archives are rejected or omitted
from the library without adopting their contents.

The GUI launch capability is delivered in a fragment through an owner-private
temporary HTML access file. The browser launcher receives only its file URI.
The GUI stores the capability in sessionStorage for that origin and port, clears
the fragment, and authenticates all API reads and writes via a header. No public
endpoint discloses the capability.

Each standalone playback server has a distinct 256-bit capability. The public
player shell at `/` runs a synchronous bootstrap that moves the capability from
the URL fragment to origin/port-scoped sessionStorage, clears the fragment, and
sets a capability-prefixed base for recording data. Inventory entries marked
`kind == "player"` are also served publicly at `/`; recording-kind entries and
archive runtime assets require the prefix. The classifier trusts the archive
manifest's `kind`; malicious relabeling remains an SH-01 archive-trust issue.
The CLI writes an owner-private access file and prints only the base URL and
file path. Playback lifecycle and content are described below.

## Decisions and current limitations

- The core uses the Python standard library; FFmpeg is not required to download
  or play original media.
- The official player is pinned by commit and lockfile; JavaScript is not
  downloaded from a BBB instance. The build includes local assets for both whiteboards.
- The compiled player, matching sources, fonts, and notices are distributed in
  `resources/player.zip`, with its SHA-256 in `resources/player-bundle.json`.
  Bundling is a maintainer step; ordinary usage never builds the player.
- The default library is `Downloads/BBB Recordings`; the application creates it.
  Cache files use the platform's standard cache location. No agent workspace
  participates in application storage or startup.
- File locks use OS locking rather than the presence of a marker file, allowing
  automatic retry after an interrupted process without manual cleanup.
- Detection is based on capabilities. A file's presence does not establish that
  it contains events; manifest capabilities describe detected resources.
- No transformations are applied to hide incompatibilities. If a single build
  does not cover the real recording matrix, documented profiles will be added.
- Federated authentication, normalization of absolute URLs and external videos,
  batch downloads, and native executables without Python are pending.
- The format and browser matrix must be tested with forward/backward seeks,
  speed changes, and transitions between presentation and screen sharing,
  including annotations from different generations.

## Download network policy

Before creating download files, the application resolves the initial origin,
validates every returned IPv4/IPv6 address (at most 16 answers), and freezes the
approved numeric endpoints for that job. Every connection uses those endpoints
directly and checks the connected peer, without resolving the hostname again.
Retries, redirects, and resumed resource transfers reuse the same immutable
policy. A new download or resumed job prepares a new policy and approval.

Public HTTPS is the default. RFC1918, IPv6 ULA, loopback, and cleartext HTTP need
per-download authorization of the canonical scheme/host/port. GUI approval also
includes the reason shown to the user; an HTTP-only approval cannot silently
expand to internal-network access if DNS changes before confirmation. The CLI
uses `--approve-origin` as explicit authorization for the exact initial origin.
No approval is stored in an archive, receipt, or permanent preference.

Link-local, metadata, multicast, unspecified, reserved, documentation, shared,
and selected special-purpose/transition ranges are excluded even with approval.
IPv4-mapped IPv6 is classified by its embedded address. `network.py` includes
conservative explicit exclusions alongside the runtime IP classification; some
special-purpose ranges with global reachability are intentionally excluded.
The exclusion list is based on the IANA
[IPv4](https://www.iana.org/assignments/iana-ipv4-special-registry/) and
[IPv6](https://www.iana.org/assignments/iana-ipv6-special-registry/) registries and
must be reviewed with runtime/network-policy changes.

All resource requests and redirect hops must match the canonical initial origin.
Proxy handlers are explicitly disabled. HTTPS connects to the pinned numeric IP
while validating certificates and sending SNI for the original hostname. The
policy does not disable certificate verification for internal servers.

DNS uses the operating system resolver through at most four daemon workers.
Waiting for capacity or a result is bounded to 30 seconds and observes the
operation budget. The OS call itself cannot be killed safely; stranded resolvers
retain capacity until they return. Network pinning does not protect against
arbitrary routing changes outside the process.

## Operation budgets and cancellation

The limits module supplies one budget per download/export, shared by four
transfer workers. Standard limits are 32 GiB, 10,000 distinct recording resource
paths, 16 dependency hops, 5,000 references per document, and 24 hours. A larger
profile requires explicit approval for that operation; hard caps and a 512 MiB
free-space reserve remain enforced. See [the complete contract](resource-limits.md)
for byte accounting, per-file limits, recovery, and evidence.

Accounting, reserve checks, and payload writes/flushes are serialized across
workers. Streaming and hashing observe cancellation and the deadline. A duplicate
TCP handle survives urllib response ownership and TLS wrapping, allowing shutdown
to interrupt blocked network calls. Resource discovery uses batches of at most
four tasks. Metadata ownership uses transfer receipts and a bounded append-only
journal instead of rewriting the entire list for every resource.

On supported POSIX systems, application-owned directory writes can use
`StorageRoot`, which holds a no-follow directory descriptor and performs
relative create/replace/link/unlink/stat/digest/JSON operations with `dir_fd`.
Writable opens reject non-regular and multiply linked files before
truncation/append; `pack` uses this root for its temporary ZIP and no-overwrite
publication, and `Transfer` uses it for state/parts/receipts and final recording
publication. Importer staging/publication, archive state/journal/initial manifest,
generated/final-manifest publication and data-only cleanup now use the rooted
API on descriptor-capable POSIX. Recording-data reads through the storage primitives require regular single-link
files; some legacy state/journal/receipt path reads remain outside this rule.
Path/rooted locks reject hardlinked lock leaves. Player-cache preparation and launch/access files also use rooted exclusive
creation. Windows fallback, weak filesystem detection, same-inode writers and
crash injection remain SH-07 work. Archive downloads use the exclusive `.download.lock`; verify, pack, GUI and CLI
playback take the same lock shared on descriptor-capable POSIX. Imported
snapshots are lockless immutable archives, and missing writer markers with
download state fail closed. Windows/fallback shared-lock semantics, data-only
cleanup, weak filesystems and in-place writers remain open.

The authenticated cancellation API identifies the current job; it cannot cancel
a later job from a stale tab. State remains running until the worker acknowledges
the stop. ZIP exports verify with budget checks, stream stored members, account
for directory/header overhead, and delete a new partial ZIP on failure.

## Local HTTP service bounds

Both loopback listeners accept at most 32 active connections with a backlog of
16. Request headers and authenticated command bodies have absolute ten-second
deadlines; media responses may continue beyond that deadline, subject only to
the socket inactivity timeout. The handlers use HTTP/1.0, so there is no
persistent keep-alive connection. Responses omit the `Server` header, and
unexpected handler failures emit a fixed diagnostic without tracebacks or local
paths. Handler threads are daemons, so closing a listener does not wait for a
slow media reader.

GUI playback creation coalesces concurrent requests for the same recording and
allows at most two concurrent inventory verifications. A request that cannot
obtain a verification slot returns HTTP 503 with a localized `playbackBusy`
error and `Retry-After: 1`. Reusing an existing server avoids repeated hashing.
SH-07b binds every served recording/player asset to the verified descriptor
identity (and hashes it on first access when no snapshot is supplied); path
replacement, symlinked components and special files fail closed. Native Windows
ACLs/junctions, shared playback/import locks, in-place writers and weak
filesystems remain open in SH-07.
Loopback peers share `127.0.0.1`; the application does not claim per-client rate
limiting or failure isolation. Those controls remain in SH-10; loopback peers
share one address.

Archives are exported from one validated manifest snapshot. Members are hashed
while written, the completed stored ZIP is reopened and checked, and publication
uses a synced unique temporary plus a no-overwrite link. Metadata, ownership
journal and transfer receipts use synced temporaries/append writes; see the
SH-07b validation evidence.

## Playback lifecycle and content

Each playback server carries per-tab leases. The bootstrap sends a heartbeat
every 20 seconds and a release beacon on `pagehide`; a 5-second release grace
absorbs refresh, while a 120-second inactivity fallback covers crashes,
suspension, and clients that never send a beacon. A reaper stops the listener,
and closed servers are pruned before reuse. The GUI limits live playback servers
to four and reports a localized `playbackLimit` error when the limit is reached.

Playback responses add CORP, COOP, and frame denial. Cross-site Fetch Metadata
is rejected for recording data, player assets, and activity, while the public
`/` shell remains reachable for GUI and CLI navigation. Recording data uses a
`script-src 'none'` CSP. Recording HTML/CSS is served inert and executable
recording JavaScript/WebAssembly is refused; player-kind assets retain the
player CSP and normal MIME types. Notes, chat and reply text use a strict
HTML-only sanitizer with safe link scoping. SVG annotation styles, recording
resource URLs and TLdraw URL-bearing shapes use explicit player-side policies;
dropped content cannot add external loads or unsafe links. Captions/polls/media
fixtures, Trusted Types and the cross-browser matrix remain SH-06b2.

## Playback data path and trust

The GUI reads schema-1 and schema-2 manifests, selects only known recording data
resources, verifies their hashes, and serves the application's verified player
bundle from a separate root. V1 embedded player, runtime, launchers and
`recording/index.html` are ignored and never served; V2 inventory must be
recording data and match a supported data contract. Download and export defaults
remain schema 1 until SH-05/SH-09. The GUI has an experimental **Import ZIP**
action for one ZIP: it streams the body to a private temporary file and runs the
same validated importer as `import PATH`; the GUI also accepts an absolute
path to an extracted folder through the authenticated import-folder route.
Imports are not authenticated, embedded launchers/player code are ignored, and
each import creates a new random library entry without deduplication. Legacy
archive launchers remain executable if a user runs them directly. V1 playback
always uses the current application player; a recording that requires a
different historical player profile is not mapped by a catalog yet and may fail.
`download --data-only` is an experimental CLI producer for the V2 read path.
The GUI labels data-only recordings, refuses in-app ZIP export in both the button
and `/api/export`, and keeps V1 as the default producer.

## Interface status updates

The browser schedules each status check after the preceding request completes:
one second during downloads or ZIP creation and 15 seconds otherwise. It pauses
scheduled checks while the tab is hidden and refreshes immediately when the tab
becomes visible or gains focus. Starting an operation also refreshes immediately;
an older pending check finishes before a fresh post-operation check runs.

Only one status request is active at a time. Failed checks increase the retry
delay progressively up to 30 seconds, with at least 15 seconds between idle
checks; a successful check restores the normal cadence. Shutdown cancels pending
timers, and visibility or focus events cannot restart checks after shutdown.

## Interface language

The browser interface includes local English, Spanish, and Portuguese catalogs.
It selects the first supported browser preference, recognizes regional variants,
and falls back to English. A `languagechange` event refreshes static text,
dynamic state, and visible notices. The player receives the selected language
through its existing `locale` query parameter.

API status and error responses preserve their text fields and expose optional
translation keys and parameters. Localization is handled per browser tab;
recording content and diagnostic details remain original. Translated strings
and parameters are inserted using text and attribute APIs, without HTML injection.

## Privacy and trust guidance

The interface includes localized guidance on local storage, sharing, and
authenticity. It states that recordings may contain sensitive content; the
library may be shared, synchronized, or backed up; ZIP names disclose room,
date, time, and UTC offset; and legacy ZIPs contain executable code. It
distinguishes local integrity checks from application signatures, recording
authenticity, and sender trust. It also states that the application does not
delete completed recordings or exports automatically or enforce retention,
although it may remove unfinished partial downloads or a failed new export.

This guidance is advisory. It does not detect shared or synchronized folders,
enforce filesystem ACLs, sign recordings or releases, provide a trusted opener or
default data-only export, or add deletion endpoints. Shared or synchronized storage detection
and safe retention or deletion controls remain part of SH-11 after the
filesystem work in SH-07; data-only sharing copy depends on SH-01, and
application signatures depend on SH-09.

## Acceptance criteria for full compatibility

- Evidence from authorized samples with a known version for every required branch.
- Preservation of all features available in each original sample.
- Playback with external requests blocked, no required resource failures,
  and comparison of visual state and timing against the original.
- Moving the package to another location and running it without the original repository.
- Clear identification of failures, incompatible media, and partial archives.
- Independent review and packaging/license validation before distributing
  a product version as compatible with the full range.
