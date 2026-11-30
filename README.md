# BBB Presentation Downloader

A tool under development for archiving published BigBlueButton recordings
and playing them locally with the official player included in each archive.
Based on the download approach used by [bbb-dl](https://github.com/C0D3D3V/bbb-dl)
and on [bbb-playback](https://github.com/bigbluebutton/bbb-playback).

**Compatibility target: BBB 2.3 through 4.0 inclusive. Full functional parity
across this range has not yet been verified.** See the
[compatibility matrix](docs/compatibility.md) and the
[architecture](docs/architecture.md).

## Status and requirements

- CLI with downloads, HTTP resumption using validators, a SHA-256 inventory,
  verification, ZIP packaging, and local HTTP playback.
- Discovery of slides, thumbnails, nested references, chat, captions,
  SVG/TLdraw whiteboards, and player layout data.
- Python 3.8 or later, with no external packages needed to run the CLI or an archive.
- Building the player requires Git, Node.js >=22, and npm, as specified by the
  pinned upstream manifest. The build and initial download require Internet access.
- Archive recipients need Python and a browser that supports the recording's
  codecs. Executables that do not require Python and a graphical interface are pending.
- Public access to recording resources is required. Importing authenticated
  Moodle/Greenlight sessions has not yet been implemented.

## Build the player

Run these commands from the repository root. They clone public source code
and build locally; they do not publish or deploy anything. `.agent-work/` is
local and ephemeral; the build work and output directories must not already exist.

```bash
mkdir -p .agent-work/upstream
git clone --branch v5.5.0 --depth 1 https://github.com/bigbluebutton/bbb-playback.git .agent-work/upstream/bbb-playback
python3 tools/build_player.py --source .agent-work/upstream/bbb-playback --work-dir .agent-work/player-build --output .agent-work/player
```

The script verifies the upstream commit and lockfile, downloads assets with
pinned SHA-512 integrity values, and replaces remote TLdraw fonts with local
files. It includes the modified player source and third-party notices.
It does not modify the supplied checkout. To repeat the build, choose new
work/output directories or remove only your own build artifacts.

## Download and play

The following URL is fictional: replace it with an authorized recording URL.
URLs with the ID in the path or in `playback.html?meetingId=...` are supported.

```bash
python3 -m bbb_presentation_downloader download 'https://bbb.example.org/playback/presentation/2.3/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-1600000000000' --output recordings/lesson --player-dir .agent-work/player
python3 -m bbb_presentation_downloader verify recordings/lesson
python3 -m bbb_presentation_downloader info recordings/lesson
python3 -m bbb_presentation_downloader play recordings/lesson
python3 -m bbb_presentation_downloader pack recordings/lesson --output recordings/lesson.zip
```

If a download is interrupted, repeat the same command with `--resume`.
Verified files are reused; partial transfers continue only with a strong ETag
and a consistent range response. The program does not adopt existing
directories that do not belong to the same download.

To play a distributed copy, extract the ZIP and run:

```bash
python3 play.py
```

`play.py` includes the required runtime code and does not need this repository,
Node.js, or an installed copy of the downloader. It starts a server on
`127.0.0.1` and opens a browser. You can use `--no-browser` and `--port 8765`.
Stop it with Ctrl+C. Do not open `index.html` directly using `file://`.

## Integrity, offline operation, and limitations

`manifest.json` separates three concepts:

- `status=complete`: the required discovered resources were downloaded and the
  player was included. This does not certify functional parity.
- `compatibility=unverified`: neither a date nor a player URL path establishes
  the server version or a recording's compatibility.
- `offline_audit=unverified`: a browser audit is separate from hash verification.
  The local server blocks external connections.

Optional resources returning 404/410 are recorded as absent.
A 401/403 response, an invalid response, a missing dependency, or an external
video prevents the download from being marked complete. External links and
absolute/encoded references are not yet localized automatically. The program
preserves downloaded material and the report for diagnosis.

Verification checks bytes and the inventory; it does not establish the
source's authenticity. Material may contain chat, names, and private links.
Archives preserve the original files: review their contents before sharing.
The manifest and error messages do not include private source URLs.

## Development

```bash
python3 -m unittest discover -v
python3 -m compileall -q bbb_presentation_downloader tools
python3 -m bbb_presentation_downloader --help
```

Tests use synthetic data and HTTP over loopback. Real recordings, browser
profiles, downloaded source code, and working notes remain in `.agent-work/`,
excluded through `.git/info/exclude`; they are not tracked in Git.

See [provenance and licenses](docs/upstream.md). The project's own code uses MIT;
the player and its dependencies retain their original licenses.

Test commands and results, including known limitations, are documented in
[validation](docs/validation.md).
