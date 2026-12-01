# Validation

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
unverified. Playback capabilities, SSRF restrictions, aggregate download budgets,
data-only archives, signed runtimes, and external release authentication remain
open in the [hardening plan](security-hardening-plan.md).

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
