# BBB Presentation Downloader

Save a BigBlueButton recording and watch it offline, with its slides, audio,
screen sharing, and chat kept together. The official player is included.

**Compatibility target: BBB 2.3 through 4.0 inclusive. Full functional parity
across this range has not yet been verified.** See the
[compatibility matrix](docs/compatibility.md).

## Open the application

You need a **security-supported CPython 3.11–3.15 release**, with its latest
security update, and an updated web browser. If Python is not installed,
install it once from [python.org](https://www.python.org/downloads/).
Everything else is included: no Git, Node.js, npm, FFmpeg, or player build is
needed to use the application.

1. Extract `BBB-Presentation-Downloader.zip` into a folder of your choice.
2. Open the launcher for your computer:

   | Computer | Launcher |
   | --- | --- |
   | Windows | `Start.bat` |
   | macOS | `Start.command` |
   | Linux | `Start.sh` |

3. Your browser opens the application. Paste the recording link you normally
   use to watch a lesson, then choose **Save recording**.

The same launchers work from a source copy of this project. If your file manager
does not run the launcher, open a terminal in that folder and run
`python3 start.py` for a source copy, or
`python3 BBB-Presentation-Downloader.pyz` for the portable package.
Use the supported interpreter's command (for example `python3.11`) if your
computer's `python3` still points to an older installation. The POSIX launchers
automatically look for supported installed branches.

The launcher opens a temporary private access file which connects your browser
to the running application. If you use `--no-browser` or need to reopen the
interface, open the **Local access file** printed in the terminal. The plain
loopback URL alone does not grant access to your library. That file is removed
when the application exits; do not share it with others.

## Interface language

The interface automatically uses the first supported language in your browser's
preferences: **English, Spanish, or Portuguese**. Regional variants such as
`es-UY`, `pt-BR`, and `pt-PT` are recognized. English is the default when none of
the browser's preferred languages is supported.

Buttons, status messages, errors, and accessibility labels use the selected
language. **Watch** opens the player with that language too. Recording titles
and content keep their original text. The instructions below use English button
names. After changing your browser's language preferences, refresh the application
if it has not already updated automatically.

## Watch and share

Saved recordings appear in the **Library**, below the save form:

- Each recording shows the conference start date and time in your browser's
  local time zone, including the zone, and the playable duration (`M:SS` or
  `H:MM:SS`). These come from the saved recording metadata, so existing copies
  work without another download. Missing or invalid values are marked unavailable.
- **Watch** opens the local player in a separate tab. Once a recording has been
  saved completely, playback does not need Internet access. A playback tab keeps
  its local server alive while active; it stops after about two minutes without
  activity or when the tab closes. Click **Watch** again to reopen it. At most
  four playback servers can be open at once.
- **Create ZIP** prepares a legacy copy to share, including the player and
  launchers. Data-only recordings are labeled and cannot be exported from this
  screen yet.
- **Open recordings folder** opens the folder containing your recordings and ZIPs.

Recording ZIP names include the room name and conference start time in the
computer's local time zone, for example
`My room - 2022-11-15_08-30-41-0300.zip`. The final `-0300` is the UTC offset at
the conference start. File names are made safe for common operating systems;
repeated exports add ` (2)`, ` (3)`, and so on without replacing existing files.
If the conference date is unavailable, the ZIP uses `date-unavailable` instead
of the backup creation date. The separate archive CLI keeps the output name you
explicitly supply.

ZIP names disclose the room, conference date, time, and UTC offset. Rename the
file before sharing if that metadata matters. The legacy ZIP format also
contains executable code and launchers; only share it with people you trust and
open only trusted copies. The in-app **Privacy and sharing** panel explains these
limits.

The start time identifies the conference session; it may precede the moment
recording was activated. Duration is the published playback duration, excluding
unrecorded gaps, rather than the total elapsed conference time.

Recordings are saved automatically in **Downloads / BBB Recordings**. The
application creates its folders and prepares the included player automatically.
Keep the application running while saving or watching. Choose **Exit app** when
finished; playback tabs also need the application to remain open.
Status updates are frequent during a download or ZIP creation and less frequent
while idle. Hiding the application tab pauses automatic status checks; work
continues on your computer, and the interface refreshes when you return.
**Exit app** also asks the browser to close the application tab. If the browser
blocks script-initiated closure, the stopped interface shows a message asking
you to close the tab manually.

If a download is interrupted, reopen the app and paste the same link. It reuses
verified files and resumes partial transfers when the server supports them.
Use **Cancel** to stop a download or ZIP creation; wait until cancellation
finishes before starting another operation. Your downloaded files are preserved.
An incomplete recording is clearly marked and cannot be played or exported
until the missing resources are saved.

Downloads and exports have size, resource-count, and time limits and keep at
least **512 MiB free** on disk. Standard operations allow up to **32 GiB**,
**10,000 recording resources**, and **24 hours**. After a limit is reached,
the GUI can offer a confirmed retry with larger, still bounded limits for that
operation only. Free up space before retrying a low-space failure. See the
[limit profiles and recovery behavior](docs/resource-limits.md) for exact
accounting, per-file limits, and remaining recovery limitations.

## Recording server connections

Public HTTPS recording servers work without an extra prompt. For an HTTP link
or a server on a private network or this computer, the interface shows the exact
server and asks for approval for that download only. Continue only if you
recognize the server. Retrying or resuming requires approval again.

Resources and redirects must stay on the original scheme, host, and port.
Metadata services, link-local addresses, and reserved or special-purpose ranges
are blocked even with approval. Environment and system proxy settings are not
used; networks that require a proxy are not supported by this download mode.
If a link redirects to another server, obtain its original HTTPS recording link
instead of approving an unrelated destination.

## Open a shared recording

> **Security warning:** the legacy recording ZIP format contains Python code and
> platform launchers. Open it only when you trust both the sender and the delivery
> channel. Manifest integrity detects changed files but does not authenticate the
> archive or make an untrusted ZIP safe to execute. A data-only replacement is
> tracked in the [security hardening plan](docs/security-hardening-plan.md).

Extract the recording ZIP and open `Play.bat` on Windows, `Play.command` on macOS,
or `Play.sh` on Linux. Recipients need only Python and a browser; they do not
need this project, the downloader application, or an Internet connection.

A terminal fallback is available from the extracted folder:

```bash
python3 play.py
```

Do not open the player's `index.html` directly: use the included launcher.
Standalone playback prints an owner-private local access file and opens it.
Share neither that file nor any URL containing its access fragment.

The application's **Watch** action uses its own bundled player and ignores the
legacy player code inside saved recordings. A trusted way to open a shared ZIP or
folder is not available yet; the standalone launchers above still execute code
embedded in the ZIP.

The optional CLI `download --data-only` creates an experimental data-only
recording that requires this application to watch. A shared ZIP or extracted
folder can be imported with the experimental CLI command:

```bash
python3 -m bbb_presentation_downloader import "My recording.zip"
```

The importer validates only allowlisted data, ignores embedded launchers/player
code and is **not** a trusted or authenticated opener. These CLI commands require
the source or installed package; the portable zipapp currently opens the
graphical interface only. The GUI import/upload and the default download/export
remain the legacy, self-contained format until the packaging and signing work is
complete.

## Limits and privacy

- Recording resources must be publicly accessible through an authorized link.
  Authenticated Moodle/Greenlight sessions are not yet supported.
- External videos and absolute/encoded resource references are not localized
  automatically. Missing required resources prevent a complete archive.
- Browser codec support matters. Native installers that remove the Python
  requirement are not yet provided.
- The application runs on your computer. The included player, fonts, scripts,
  and styles are prepared locally without contacting a build service.
- Recordings preserve their original content, which may include names, chat,
  links, voices, video, and institutional data. Review a copy before sharing it.
- The library may be in a shared, synchronized, or backed-up folder. The
  application cannot verify who can access it or whether cloud software copies
  it. See the in-app **Privacy and sharing** panel.
- The application does not delete completed recordings or exports automatically
  and does not enforce retention. It may remove unfinished partial downloads or a
  failed new ZIP. Use your file manager to remove copies, and check backups and
  synchronization services separately.
- New recording folders and files use owner-only creation permissions on POSIX.
  Existing permissions are preserved. Windows ACLs, shared drives, and cloud
  synchronization remain dependent on your storage configuration.

Integrity checks detect missing or changed files; they do not prove who created
the recording or that it is authentic. This version does not provide a verifiable
application signature or sender signature, and HTTPS protects the download
connection rather than later copies. The archive manifest records these states
separately. See [architecture](docs/architecture.md) and
[validation](docs/validation.md) for details and test coverage.

The current security assessment identifies important trust, local-access,
network, resource-limit, and distribution risks. Before using the application
for sensitive material or distributing it broadly, review the
[security findings](docs/security-audit.md) and the maintained
[hardening plan](docs/security-hardening-plan.md).

## Optional command line

The graphical application is the default when no command is supplied:

```bash
python3 -m bbb_presentation_downloader
```

A download needs only a recording URL. This example URL is fictional:

```bash
python3 -m bbb_presentation_downloader download 'https://bbb.example.org/playback/presentation/2.3/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-1600000000000'
```

The destination and player are selected automatically. Existing options remain
available for advanced use: `--output`, `--player-dir`, and `--resume`.
The `verify`, `info`, `play`, and `pack` commands remain available too.

The CLI requires an explicit origin for HTTP or internal servers, for example:

```bash
python3 -m bbb_presentation_downloader download 'http://bbb.internal:8080/presentation/example' --approve-origin 'http://bbb.internal:8080'
```

This authorizes only that origin for that invocation. It cannot override blocked
address ranges, cross-origin redirects, or TLS certificate verification.
For a trusted large recording, add --extended-limits to a download or pack
invocation to allow up to 128 GiB, 50,000 resources, and 48 hours for that
operation. The disk reserve and absolute hard limits remain enforced.

For development, player rebuilding, and distribution packaging, see
[contributing](docs/contributing.md). No development steps are required for
normal use. See [provenance and licenses](docs/upstream.md) for third-party
information. The project's own code uses MIT; dependencies retain their licenses.
