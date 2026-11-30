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

1. `recording.py` parses the URL, preserves installation prefixes, and determines
   the publication endpoint. The server version may be unknown.
2. `transfer.py` downloads to partial files, validates ranges/ETags, and finalizes
   files by renaming them. It verifies TLS and rejects HTTPS-to-HTTP redirects.
3. `recording.py` parses documents with size limits and discovers required
   references. External references are reported without their URLs.
4. `archive.py` checks dependencies, detects missing media, includes a standalone
   build, and generates the manifest.
5. `server.py` serves only the recording inventory over loopback, with HEAD,
   ranges, MIME types, and a policy that prevents remote connections.
6. `cli.py` provides downloads, information, verification, playback, and ZIP packaging.

## Archive format (schema 1)

```text
archive/
  manifest.json
  LICENSE
  play.py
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

Downloads use `.transfer/` and `.download-state.json` outside the served tree.
These working files are not included in the ZIP.

The manifest records the schema, ID, download date, version supported by metadata
when available, exact player, files/sizes/hashes, capabilities, absent resources,
and issues. Its integrity does not provide a signature of authenticity.
Functional verification and the inventory are separate states.

## Decisions and current limitations

- The core uses the Python standard library; FFmpeg is not required to download
  or play original media.
- The official player is pinned by commit and lockfile; JavaScript is not
  downloaded from a BBB instance. The build includes local assets for both whiteboards.
- Detection is based on capabilities. A file's presence does not establish that
  it contains events; manifest capabilities describe detected resources.
- No transformations are applied to hide incompatibilities. If a single build
  does not cover the real recording matrix, documented profiles will be added.
- Federated authentication, normalization of absolute URLs and external videos,
  batch downloads, a GUI, and native executables are pending.
- The format and browser matrix must be tested with forward/backward seeks,
  speed changes, and transitions between presentation and screen sharing,
  including annotations from different generations.

## Acceptance criteria for full compatibility

- Evidence from authorized samples with a known version for every required branch.
- Preservation of all features available in each original sample.
- Playback with external requests blocked, no required resource failures,
  and comparison of visual state and timing against the original.
- Moving the package to another location and running it without the original repository.
- Clear identification of failures, incompatible media, and partial archives.
- Independent review and packaging/license validation before distributing
  a product version as compatible with the full range.
