# Procedencia y terceros

## bbb-dl

- Repositorio: https://github.com/C0D3D3V/bbb-dl
- Referencia inspeccionada: `cdede18cfe7a2cf7f7a6ef5b96b1e934dd25097d`.
- Fuente principal: `bbb_dl/main.py`, especialmente el descubrimiento de archivos
  publicados y la descarga de las diapositivas referenciadas desde `shapes.svg`.
- El código Python propio se implementa de forma independiente a partir del
  formato observado; bbb-dl no es una dependencia ni se incluye su código.
- El archivo `LICENSE` upstream declara MIT. Su `setup.py` contiene un campo
  contradictorio (`GPL-2.0`); no se utiliza ese campo para relicenciar material.

## bbb-playback

- Repositorio: https://github.com/bigbluebutton/bbb-playback
- Tag de referencia: `v5.5.0`.
- Commit fijado: `a55b2d29451d3eca53796f9574dab70c69f81465`.
- `tools/player-lock.json` fija el hash del lockfile y los paquetes adicionales
  de assets con sus integridades. No confundir versión del reproductor con
  versión del servidor BBB.
- Licencia upstream: LGPL-3.0; se preserva en los respaldos construidos.
- Fuentes de formato: `src/config.js`, `src/utils/builder.js`,
  `src/utils/data/storage.js`, `src/components/screenshare/index.js`.
- El build usa el modo standalone documentado por upstream
  (`PUBLIC_URL=.` y `REACT_APP_NO_ROUTER=1`).
- Adaptación local: módulo de entrada para configurar URLs locales de assets
  de TLdraw v2 y hoja de fuentes locales para TLdraw v1.
- El build incluye el código modificado, el lockfile, el script de construcción,
  los assets y los avisos de licencia encontrados en las dependencias.
- La reconstrucción de las dependencias todavía requiere los paquetes indicados
  en el lockfile; el código de todas las dependencias no está archivado por completo.

## Fuentes y assets

`@bigbluebutton/assets` y los paquetes Fontsource de Caveat Brush, Source Code
Pro, Source Sans Pro y Crimson Pro se descargan solamente durante el build,
se verifican con SHA-512 y conservan sus avisos de licencia. La reproducción
usa los archivos locales; no necesita Google Fonts ni unpkg.
