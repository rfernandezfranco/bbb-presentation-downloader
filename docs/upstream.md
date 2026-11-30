# Provenance and third parties

## bbb-dl

- Repository: https://github.com/C0D3D3V/bbb-dl
- Inspected reference: `cdede18cfe7a2cf7f7a6ef5b96b1e934dd25097d`.
- Main source: `bbb_dl/main.py`, particularly published file discovery
  and downloading slides referenced by `shapes.svg`.
- The project's own Python code is implemented independently from the observed
  format; bbb-dl is not a dependency and its code is not included.
- The upstream `LICENSE` file declares MIT. Its `setup.py` contains a
  contradictory field (`GPL-2.0`); that field is not used to relicense material.

## bbb-playback

- Repository: https://github.com/bigbluebutton/bbb-playback
- Reference tag: `v5.5.0`.
- Pinned commit: `a55b2d29451d3eca53796f9574dab70c69f81465`.
- `tools/player-lock.json` pins the lockfile hash and additional asset packages
  with their integrity values. Do not confuse the player version with the
  BBB server version.
- Upstream license: LGPL-3.0; preserved in generated archives.
- Format sources: `src/config.js`, `src/utils/builder.js`,
  `src/utils/data/storage.js`, `src/components/screenshare/index.js`.
- The build uses the standalone mode documented by upstream
  (`PUBLIC_URL=.` and `REACT_APP_NO_ROUTER=1`).
- Local adaptation: an entry module configuring local TLdraw v2 asset URLs
  and a local font stylesheet for TLdraw v1.
- The build includes the modified code, lockfile, build script, assets,
  and license notices found in dependencies.
- Rebuilding dependencies still requires the packages listed in the lockfile;
  the source code of all dependencies is not fully archived.

## Fonts and assets

`@bigbluebutton/assets` and the Fontsource packages for Caveat Brush, Source Code
Pro, Source Sans Pro, and Crimson Pro are downloaded only during the build,
verified using SHA-512, and retain their license notices. Playback uses local
files; it does not require Google Fonts or unpkg.
