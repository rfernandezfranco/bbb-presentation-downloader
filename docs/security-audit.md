# Security assessment

Assessment date: 2026-12-01
Reviewed revision: `62fa2ea4f4a3c0367dfde30003ba31629618fa81`

## Purpose and scope

This document records a white-box security assessment of the local browser
application, downloader, archive format, portable launchers, playback server,
bundled player, build tools, and documented distribution workflow. The review
covered source and tests, the generated player's recorded provenance and source
archive, selected public DOMPurify advisories relevant to its actual use, and the
upstream Python runtime lifecycle. It was not a complete dependency advisory
scan.

The assessment did not include destructive testing, a complete dependency
vulnerability scan, fuzzing, Windows or macOS execution, or a hostile-network
penetration test. Findings distinguish a confirmed code path from a conditional
risk or defense-in-depth recommendation. Severity is contextual rather than a
CVSS score.

The associated [security hardening plan](security-hardening-plan.md) is the
canonical execution plan for addressing these findings.

## Trust model

The application handles six materially different trust boundaries:

1. A recording URL and the BBB server that supplies it.
2. Recording documents, media, whiteboard data, chat, notes, and derived paths.
3. The browser interface and its privileged loopback API.
4. Other native processes or operating-system users that can reach loopback.
5. A recipient who extracts and opens a shared recording ZIP.
6. The maintainer build environment and the distributed application artifact.

The assets at risk are private recording content, local disk availability,
filesystem integrity, control of the running application, the recipient's user
account, and the authenticity of application and player code.

## Executive result

The current implementation has useful defenses against conventional web
attacks: loopback-only listeners, exact Host and Origin checks, a per-process
token for mutations, strict GUI CSP, a separate playback origin, path
confinement, symlink rejection, bounded individual documents, an inventory with
SHA-256 hashes, and no shell-based subprocess invocation.

Five issues require resolution before broad distribution in security-sensitive
environments:

| ID | Finding | Current local severity | Trigger |
| --- | --- | --- | --- |
| SEC-01 | Shared ZIPs execute code before any archive verification | Critical | Recipient runs a modified or untrusted ZIP |
| SEC-02 | Any native local client can obtain the API token and control the app | High; critical on shared machines | Another process or OS user reaches loopback |
| SEC-03 | Recording downloads can reach private services through direct URLs or redirects | High; critical if hosted | Malicious link, origin, redirect, DNS, or proxy |
| SEC-04 | Downloads have no aggregate resource, byte, time, or free-space budget | High | Malicious or defective recording origin |
| SEC-05 | End-of-life Python runtimes are accepted for security-sensitive parsing and networking | High when an unsupported runtime is used | User starts the app or archive with Python 3.8 |

The default local architecture did not reveal a direct remote-web path to
arbitrary code execution, filesystem traversal, XXE, shell injection, or GUI
XSS. Hosting the current service would materially change that conclusion; see
[Hosted deployment](#hosted-deployment).

## Priority findings

### SEC-01: executable shared archives have no external trust anchor

Status: confirmed design vulnerability.
Severity: critical when the archive or distribution path is not already trusted.

The documented recipient workflow runs `Play.bat`, `Play.command`, `Play.sh`, or
`play.py` from the extracted recording. Each archive contains `play.py` and a
copy of the Python runtime modules under `runtime/`. `play.py` adds that runtime
to `sys.path` and imports it before playback reaches `verify()`.

An attacker who can modify a shared ZIP can therefore modify a launcher,
`play.py`, or any imported module and execute code with the recipient's
permissions. Updating `manifest.json` does not require a secret. Even moving
verification earlier would not establish authenticity when the verifier and
the expected hashes travel in the same untrusted ZIP.

The present documentation correctly says that manifest integrity is not a
signature, but the normal user flow still instructs recipients to execute the
archive. The safe target architecture is a data-only recording package opened
by an independently obtained, trusted application. If portable executable
archives remain available, their signature must be verified against a trust
anchor outside the archive.

### SEC-02: loopback is not a local-user authentication boundary

Status: confirmed vulnerability.
Severity: high; critical where multiple users or sandboxed local applications
share the host.

`GET /api/session` returns both the API token and the library path without prior
authentication. `GET /api/status` and `GET /api/library` are also unauthenticated.
The token, exact Origin, and Host checks substantially reduce browser CSRF and
DNS-rebinding exposure, but a native HTTP client can read the token and forge all
required headers.

After learning recording IDs, the client can start downloads and exports, open
the file manager, stop the application, create playback servers, and read
recording resources. Playback servers check Host but require no secret. TCP
loopback is generally reachable by other local operating-system users, not only
the user who owns the server process.

All data-bearing API routes need an unguessable launch capability that is never
returned by a public endpoint. Every playback server also needs a distinct,
short-lived capability. Strong isolation between operating-system users may
ultimately require native IPC or a platform wrapper with peer credentials.

### SEC-03: unrestricted recording origins and cross-origin redirects permit SSRF

Status: confirmed code path; exploitation requires user action, a compromised
origin, or a local API attacker.
Severity: high locally and critical in a hosted service.

The URL parser accepts any HTTP or HTTPS host whose path resembles a BBB
presentation. It does not reject loopback, private, link-local, multicast,
unspecified, or cloud metadata destinations. Redirect handling rejects
credentials, non-HTTP(S) schemes, and HTTPS-to-HTTP downgrade, but permits a
change of host and does not reclassify the destination network.

Consequences include blind internal service probing, state-changing internal GET
requests, and preservation of internal responses in the local library. DNS
rebinding and environment-controlled proxies are additional paths around a
validation that only inspects the initial URL.

Private BBB installations are legitimate, so a blanket private-address ban
would break an intended use case. The safe policy is same-origin HTTPS by
default, validation of every resolved connection and redirect, and explicit
user confirmation for an initial private or cleartext origin. A confirmed
private origin must not authorize silent redirection to a different origin.

### SEC-04: aggregate download work is unbounded

Status: confirmed availability vulnerability.
Severity: high.

Individual documents are limited to 16 MiB and all other resources to 64 GiB,
but the recording as a whole has no limit on bytes, files, dependency depth,
references per document, elapsed time, or required free space. Resources without
`Content-Length` are accepted until their per-file streaming limit is reached.

A malicious document can repeatedly introduce unique relative dependencies.
Five initially probed media resources can themselves approach hundreds of GiB
under the present per-file limit. Slow responses can keep a job alive
indefinitely, and the supported GUI shutdown path refuses to exit while a job is
running. Rewriting the growing owned-file list after each successful resource
adds superlinear work to high-file-count recordings.

The downloader needs aggregate budgets enforced during streaming, a free-space
reserve, bounded discovery, a wall-clock deadline, and a user-visible cancel
operation. Export policy must also prevent creating highly compressed archives
that surprise recipients with extreme extracted sizes.

### SEC-05: unsupported Python versions are accepted

Status: confirmed operational risk; no specific runtime exploit was established.
Severity: high for deployments that actually use an end-of-life interpreter.

The application and recording launchers accept Python 3.8. Python 3.8 reached
end of life on 2024-10-07 and receives no further upstream security fixes. The
documented validation environment uses Python 3.8.10, older than the final 3.8
security release. XML, TLS, ZIP, URL, and HTTP processing all rely on that host
runtime.

The supported-runtime policy must require a currently supported CPython branch
and current security patch level. A bundled and signed runtime is preferable for
non-technical users because a version floor alone cannot ensure that the host
installation has current security patches.

## Additional findings

### SEC-06: cleartext recording origins

Status: confirmed risk.
Severity: medium.

`http://` recording URLs are accepted. A network attacker can modify recording
documents or media, after which the local manifest faithfully records the
attacker's bytes. HTTPS should be the default; cleartext use should require an
explicit warning and confirmation.

### SEC-07: playback capability, embedding, and lifetime

Status: confirmed missing defense; full cross-origin exfiltration was not
demonstrated.
Severity: medium.

Playback servers have no capability URL, do not reject cross-site Fetch Metadata,
and do not send `Cross-Origin-Resource-Policy: same-origin`. They remain alive
until the entire application exits, even after the playback tab closes. A local
client can repeatedly invoke playback, causing full inventory verification and
additional listeners. Predictable recording paths also enable cross-origin
embedding and side-channel attempts once a port is discovered.

Playback should use per-instance capabilities, same-origin resource policy,
cross-site request rejection, concurrency limits, and idle or tab-lifetime
expiration.

### SEC-08: trusted player code and untrusted recording data share an origin

Status: defense-in-depth concern; no direct XSS chain was confirmed.
Severity: medium.

The player CSP allows scripts from its own origin. Dependency discovery accepts
any safe relative path, not only a strict list of BBB resource types. Player
files cannot be overwritten by a case-sensitive exact collision, but other
downloaded executable-looking resources can be inventoried and served on the
same origin.

The bundled player sanitizes notes, chat text and replies using a shared
DOMPurify 3.4.18 helper with an explicit HTML-only allowlist, no styles/classes/
ids/images/forms/SVG and a safe HTTP(S)/mailto/fragment/root-relative/HTTP(S)/mailto link policy. The selected
advisories reviewed for applicability included `GHSA-p98j-92pf-mc4p`, `GHSA-cg2g-xh64-v4q7`,
`GHSA-mrv2-3pqr-j5jr`, `GHSA-qm7q-q8h9-jg8q`, and
`GHSA-hrxw-jjj6-2g2j`; their relevant exploit conditions use `IN_PLACE`,
`SAFE_FOR_TEMPLATES`, hooks, DOM-output modes, or affected versions that did not
match this plain string-output use. This is a configuration-specific conclusion,
not a complete SCA result. DOMPurify remains a critical dependency and must be
monitored. Recording media, SVG and TLdraw data are still attacker-controlled
browser input. Player-side URL allowlists discard external/encoded paths, SVG
annotation styles use a property/value allowlist, and TLdraw URL/embed/asset
shapes are removed. Trusted Types, captions/polls/media regression fixtures and
a stronger code/data origin boundary remain SH-06b2/future work.

Restrict dependency types, prevent downloaded HTML from becoming an executable
document, add malicious-content regression tests for captions/polls/media, and
evaluate a stronger code/data origin boundary and Trusted Types. Notes/chat
styling, SVG/TLdraw URL-style policy and external-link behavior are now covered
by player fixtures.

### SEC-09: private-data permissions depend on the host defaults

Status: confirmed environment-dependent risk.
Severity: medium on shared systems.

Most recording directories, partial files, finalized resources, and exports use
default creation permissions. On POSIX, permissive `umask` or parent ACLs may
make conference content readable by other local users. The default Downloads
location may also be synchronized by unrelated cloud software, and ZIP file
names reveal room name, date, time, and UTC offset.

New private data should use owner-only permissions where the platform supports
them, without silently changing permissions on existing user-selected folders.
The interface should explain the privacy and synchronization implications.

### SEC-10: path checks and integrity verification have TOCTOU windows

Status: confirmed local race class.
Severity: medium where another actor can modify the library or cache concurrently.

Path confinement and symlink checks are performed before later opens, writes,
stats, renames, or serving. A local actor can replace a component between check
and use. `pack()` verifies files and then reopens them for the ZIP; playback
verifies files and serves them later. This can make exported or served content
differ from the bytes that were verified.

Sensitive operations need directory-relative, no-follow opens; descriptor-based
metadata checks; locks spanning verification and consumption; hashing while
copying; and final output verification.

### SEC-11: schema, complexity, and path identity are insufficiently bounded

Status: confirmed robustness gap.
Severity: medium to low, primarily availability and integrity.

Manifest validation is shallow for non-file fields and cardinality. XML and JSON
have a byte limit but no element, nesting, shape, event, or string-count limits.
Media validation checks only a short signature. A crafted but bounded document
can still amplify memory or browser work.

Path validation rejects traversal, encoded aliases, platform separators, and
Windows reserved components, but it does not enforce uniqueness under Unicode
normalization and case folding. Distinct remote names can refer to one physical
file on common Windows and macOS filesystems. Bidirectional controls can also
produce misleading displayed names.

Define full schemas and cardinality limits, canonicalize an identity key before
any write, reject aliases, and fuzz parsers and player inputs.

### SEC-12: local HTTP concurrency is not bounded

Status: confirmed missing resource control.
Severity: low to medium locally; unacceptable if publicly exposed.

Both listeners use `ThreadingHTTPServer` without per-connection read deadlines,
thread limits, or rate limits. A local client can hold slow requests or trigger
concurrent expensive verification. Python documents `http.server` as unsuitable
for production because it implements only basic security checks.

Add socket deadlines, connection and expensive-operation semaphores, bounded
request queues, and predictable error behavior.

### SEC-13: release provenance and packaging need stronger controls

Status: process and supply-chain risk; no concrete dependency exploit was
established.
Severity: medium to high.

Positive controls include a pinned player commit, a recorded package-lock hash,
integrity-pinned asset tarballs, `npm ci --ignore-scripts`, inclusion of source
and notices, and SHA-256 verification of the bundled player before extraction.

Remaining risks include:

- SH-09a/b1 publishes local checksums, SPDX evidence, a dependency inventory and
  an unsigned build record. SH-09b2 adds keyless GitHub/Sigstore release
  attestations in a tag workflow; test tag `v0.0.0` was independent-verified,
  but locally generated artifacts remain local evidence, not authenticity. SCA gates cover
  runtime and build chains; the current build chain has no critical, high or low
  findings and three moderate development-server-only findings below the high
  gate.
- Runtime bundle checks establish internal consistency, not authenticity against
  an independently trusted expected digest.
- Application packaging now uses an explicit reviewed inventory and deterministic
  writer; a clean Git worktree is required for release builds, while local builds
  record dirty state.
- Build tooling executes installed JavaScript tooling while inheriting most of
  the maintainer environment.
- A tracked player lock, dependency inventory, fail-closed runtime/build SCA
  gates and independent CI rebuild evidence now exist, including Linux, macOS
  and Windows platform rebuilds (macOS/Windows use a Python patch-level
  allowance). Release governance is defined in [release governance](release-governance.md); executing it and completing final review remain.

Builds should run in an isolated environment without secrets, package only an
explicit tracked inventory, generate an SBOM, run periodic SCA, reproduce and
compare artifacts, and publish signatures and provenance.

## Hosted deployment

The current application is not a web-hosted multi-user service. It binds to
loopback and its Host checks intentionally reject ordinary remote hosts. Merely
changing the bind address or placing it behind a reverse proxy would create
critical vulnerabilities:

- A single global state and token with no user authentication or tenant isolation.
- Server-side access to a shared library and filesystem.
- Remote control of folder opening and service shutdown.
- SSRF from the hosting network, including infrastructure metadata endpoints.
- Unbounded server disk, network, worker, and connection consumption.
- Public exposure of a standard-library development-oriented HTTP server.

A hosted edition requires a separate architecture with authentication,
authorization, tenant-isolated storage, queues, quotas, restricted egress,
auditing, TLS, and a local companion or browser filesystem workflow if files must
remain on the user's computer. The current server must not be made public as a
shortcut.

## Controls that were effective

The review found no direct bypass in the following controls:

- Loopback-only binding and exact Host allowlists.
- Exact Origin, JSON content type, small command bodies, and constant-time token
  comparison for mutations.
- Strict GUI CSP, `frame-ancestors 'none'`, `nosniff`, and `no-referrer`.
- Text-only insertion of recording titles, paths, issues, and translated values
  in the privileged GUI.
- Separate origins for privileged GUI and recording playback.
- Rejection of XML internal DTDs and entities, plus document byte limits.
- Rejection of path traversal, encoded separators, unsafe platform components,
  symlinks, and files outside the inventory.
- Default TLS certificate validation and rejection of HTTPS-to-HTTP redirects.
- Range and ETag validation for resumed transfers.
- Exclusive ZIP creation without overwriting an existing export.
- Argument-list subprocess execution without a shell.
- Bounded, hashed extraction of the included player bundle.

These controls should be retained and covered by regressions during remediation.

## Validation and evidence limits

The security review included static inspection of application, transfer,
archive, playback, player, launcher, and build paths. The exact bundled player
metadata and selected source paths were inspected without modifying the bundle.
An independent read-only review confirmed the four primary code/design findings
and the main defense-in-depth recommendations. The unsupported-runtime finding
was established separately from the documented version policy and upstream
Python lifecycle.

Executed checks:

- `node --test tests/frontend.test.cjs tests/i18n.test.cjs`: passed.
- Twenty-one targeted Python tests not requiring sockets: passed.
- The complete Python suite was attempted, but this review environment denied
  creation of loopback sockets. Thirty-six socket-dependent tests ended with
  `PermissionError`, and the distribution test consequently had no server URL.
  These environment failures are not evidence of an application regression.

Not completed:

- Dynamic exploitation, hostile-network testing, or DNS-rebinding simulation.
- Parser, media, or player fuzzing.
- Windows and macOS permission, path identity, and locking behavior.
- A complete online audit of all locked JavaScript dependencies.
- Verification of release signatures, because none are currently produced.

## Reassessment triggers

Repeat the security review after changing archive execution, local API
capabilities, URL/redirect policy, aggregate download limits, player origin or
CSP, parser dependencies, supported Python versions, packaging, or deployment
model. A hosted edition requires a new threat model rather than an incremental
update to this one.

## External references

- [OWASP Server Side Request Forgery Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)
- [Python version support status](https://devguide.python.org/versions/)
- [Python 3.8 release schedule and end-of-life notice](https://peps.python.org/pep-0569/)
- [Python `http.server` security warning](https://docs.python.org/3/library/http.server.html)
- [DOMPurify published security advisories](https://github.com/cure53/DOMPurify/security/advisories)
- [DOMPurify `IN_PLACE` detached-node advisory](https://github.com/advisories/GHSA-p98j-92pf-mc4p)
- [DOMPurify `SAFE_FOR_TEMPLATES` shadow-root advisory](https://github.com/advisories/GHSA-cg2g-xh64-v4q7)
- [DOMPurify `IN_PLACE` hook-removal advisory](https://github.com/advisories/GHSA-mrv2-3pqr-j5jr)
