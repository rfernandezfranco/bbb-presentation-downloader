# Resource limits and recovery

Downloads, ZIP exports and GUI package imports share a cancellable operation
budget. These limits protect a local computer from a defective or malicious
recording. They are a product contract, not evidence of full BBB 2.3–4.0
compatibility.

## Profiles

| Limit | Standard | Explicit larger operation |
| --- | --- | --- |
| Aggregate payload bytes | 32 GiB | 128 GiB |
| Distinct recording resource paths, including missing candidates | 10,000 | 50,000 |
| Dependency hops from an initial resource | 16 | 32 |
| Reference occurrences per document, including duplicates | 5,000 | 20,000 |
| Elapsed operation time | 24 hours | 48 hours |
| Individual downloaded media file (.mp4, .webm) | 16 GiB | 64 GiB |
| Individual downloaded non-document asset | 64 MiB | 256 MiB |
| Individual recording document | 16 MiB | 16 MiB |
| Free disk reserve | 512 MiB | 512 MiB |
| Concurrent resource transfers | 4 | 4 |

The GUI offers **Retry with larger limits** after an expandable limit stops a
job started in that tab. Confirmation names the larger size, count, and time
limits. It applies only to that retry. Network-origin approval is requested
again when applicable. A new operation always starts with standard limits.
GUI ZIP import uses the standard profile, a 15-minute upload deadline, a 32 GiB
upload cap, and the same 512 MiB reserve; it does not offer an extended import
profile. Uploaded bytes and extracted staging can both consume space; the
extraction budget is governed by declared uncompressed sizes (up to the standard
32 GiB aggregate), not by the compressed upload size.
The CLI equivalent is --extended-limits on download or pack; there is no
global preference or unlimited profile. Space, document, metadata, and unsafe
path failures cannot be bypassed by the larger profile.

New recording paths also have a maximum of 1,024 UTF-8 bytes, 32 path components,
and 8 MiB of aggregate distinct path names. Canonical case/Unicode conflicts and
file/directory collisions are rejected. Repeated references reuse a scheduled
resource rather than creating another transfer; discovery checks new nodes
before putting them into a bounded four-resource batch.

Player/runtime assets are locally supplied code. Player bounds are at most
10,000 player files, 64 MiB per file, and 256 MiB total. They do not consume the
remote resource count. State/manifest JSON is capped at 32 MiB, transfer receipts
reads at 128 KiB, and the generated-file ownership journal at 64 MiB. These bounds do
not replace the finer recording-structure validation tracked in SH-08.

## Byte accounting and disk reserve

On a fresh download, the payload counter charges bytes written from the network.
Four workers serialize accounting, the free-space check, and each write/flush;
responses without Content-Length obey the same limit. Length headers allow
early refusal but never replace streaming checks.

A resumed job first charges the existing archive footprint, including verified
files, partial transfers, state, and player/runtime assets. It then charges all
new remote bytes written, including bytes retried or rewritten. This conservative
counter can exceed the final recording's size. A previous larger-limit download
does not exempt a cached resource from this job's file-size limit.

Trusted player/runtime and metadata writes check free space too. Before each
write, at least 512 MiB must remain free after the proposed block. ZIP creation
also reserves space for headers, UTF-8 names, and the central directory.
External processes and filesystem allocation/accounting can change free space
between checks; this is cooperative protection, not a filesystem quota.

ZIP export checks the declared aggregate size before hashing, verifies the
inventory with cancellation checks, and streams 64 KiB blocks. It counts all
exported payload, including player/runtime and manifest data. Members use
ZIP_STORED, avoiding expensive recompression and highly compressed expansion
bombs created by this exporter. ZIPs may be larger than older exports.
Working files and recovery journals are excluded. Existing outputs are never
overwritten; a failed or cancelled new ZIP is removed. Data-only cleanup walks
the recording tree through the rooted no-follow API, removes symlinks/special
files/out-of-contract files, inventories allowed files and fsyncs affected
directories before writing the schema-2 manifest; fallback traversal is
best-effort and does not claim weak-filesystem durability. Recording/library
recording-data reads through the storage primitives and lock leaves require
regular single-link files; hardlinked sources are rejected rather than adopted
when observed by those checks. Some legacy state/journal/receipt reads remain
outside this rule, and link races are not fully excluded.
Its total entry cap is the recording resource allowance plus 10,000 player
entries, the current runtime module count, and five launcher/license entries.
This check includes every entry regardless of its schema-1 kind label.

## Cancellation and recovery

**Cancel** is available during downloads and exports. The authenticated command
includes the displayed operation's identifier, so a stale tab cannot cancel a
different job. The GUI remains busy with **Cancelling…** until the worker
acknowledges it. Downloaded files and valid partials remain available; paste the
same recording link to retry. Partial resumption still requires a compatible
strong validator, a known original total, and server range support. If the
original response omitted its length, the interrupted resource restarts in full;
other verified files are still reused.

Cancellation and the absolute deadline shut down duplicate TCP socket handles,
interrupting connect, headers, body reads, and TLS handshakes. The duplicate is
created with the portable socket API before TLS wrapping. Reads/writes use
64 KiB blocks and hashing checks between 1 MiB blocks. Synthetic stalled-network
tests require acknowledgment within 1.5 seconds. Slow local storage or an OS call
outside Python's control can delay acknowledgment; this is not a hard real-time
guarantee.

DNS resolution uses at most four daemon resolver workers process-wide. A lookup
or wait for resolver capacity ends after 30 seconds, or earlier when its operation
stops. The OS resolver itself cannot be killed safely; a stranded call retains
one of those four slots until it returns. Approval/DNS preflight happens before
the GUI publishes a job, so **Cancel** becomes available after that preflight.

Remote resources have hash-checked transfer receipts. Generated assets are
written into the work area, hashed, recorded in an append-only ownership journal,
then atomically published. Recovery accepts an unlisted final file only when its
receipt/journal hash and size match. Unknown or modified unowned files are
preserved and cause refusal rather than being silently adopted.
Handled JSON-write errors remove their own unique `name.<random>.tmp` file.

Exact root JSON crash temporaries are recognized and removed under the archive
lock on the next download; unknown or near-miss names remain fail-closed. Exact archive `.transfer`, importer staging and current-sha player preparation
crash work is cleaned under its owning lock; GUI upload orphans older than 24
hours are cleaned at startup. User-destination pack
temporaries, full power-loss recovery and race-resistant transactions remain part
of SH-07.

## Evidence and limits of coverage

Five previously authorized local samples were measured without fetching or
changing their content:

- 13–15 recording files and 110,857,718–327,553,917 recording bytes per sample.
- Largest recording file: 238,320,609 bytes; deepest path: five components.
- 1,918–1,920 files per archive including player/runtime assets.
- 58 root XML/SVG/JSON documents: largest 13,533 bytes, at most 359 parsed nodes,
  nesting depth six, and 11 attributes on one XML element.

The standard profile exceeds these measured sizes/counts/depths. The samples do
not establish a production envelope for very large, long, or annotation-heavy
meetings, nor identify every originating BBB version. Additional authorized
large recordings, parser structure limits, native Windows/macOS cancellation,
and low-space filesystems need broader validation. See [validation](validation.md)
and the [security hardening plan](security-hardening-plan.md).
