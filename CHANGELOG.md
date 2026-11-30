# Changelog

Notable changes are recorded following Keep a Changelog.

## [Unreleased]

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

Full functional compatibility across BBB 2.3–4.0 has not yet been verified.
