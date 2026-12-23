# Third-party notices

edablo is licensed under the GNU AGPL, version 3 or later (`LICENSE`, `NOTICE`). The works below are **not** ours: they
come with their own licences, which this file does not change. Full texts are in the
folder `licenses/`; in the Docker image both are under `/app`.

| Where | What | Licence |
|---|---|---|
| browser bundle | npm packages | each its own: `THIRD_PARTY_NPM.txt`, see below |
| browser bundle | occt-import-js, with Open CASCADE Technology inside | LGPL-2.1 |
| `frontend/public/fonts/` | web fonts | OFL-1.1, two families Apache-2.0 |
| `frontend/src/widgets/CadViewer/helvetiker_regular.typeface.json` | Helvetiker (MgOpen Moderna) | `licenses/MgOpen.txt` |
| `backend/assets/fonts/` | DejaVu Sans | `licenses/DejaVu.txt` |
| `backend/assets/google_maps_logo.png`, `frontend/src/components/googleMapsLogo.svg` | Google Maps logo | trademark of Google LLC; shown next to Google map tiles, as Google requires |
| Docker image | Python packages | each its own, in `/usr/local/lib/python3.13/site-packages/*.dist-info` |
| converter image (tag `-cad`) | cadquery-ocp 7.9.3.1.1, with Open CASCADE Technology inside | Apache-2.0; LGPL-2.1 |
| converter image (tag `-cad`) | VTK 9.6.2 | BSD-3-Clause, text in `/opt/cad/py/vtk-*.dist-info` |
| converter image (tag `-cad`) | gltfpack 1.3.0 (meshoptimizer) | MIT, text in `/opt/cad/node/node_modules/gltfpack` |
| converter image (tag `-cad`) | Node.js | MIT and others, `/usr/share/doc/node/LICENSE` |
| Docker image | Debian packages | each its own, in `/usr/share/doc/*/copyright` |

## npm packages

The list and the notices are generated from the packages really installed, when the Docker
image is built: `/app/frontend/dist/THIRD_PARTY_NPM.txt`, which the panel also serves at
`/panel/THIRD_PARTY_NPM.txt`. For your own build:

    npm --prefix frontend ci
    node frontend/scripts/third_party_npm.cjs THIRD_PARTY_NPM.txt

## occt-import-js and Open CASCADE Technology (LGPL-2.1)

The viewer of STEP files uses **occt-import-js** 0.0.23 by Viktor Kovacs, which contains
**Open CASCADE Technology** by OPEN CASCADE SAS. Both are free software under the GNU
Lesser General Public License, version 2.1 (`licenses/LGPL-2.1.txt`); Open CASCADE adds
the Open CASCADE Exception 1.0 to it (`licenses/OCCT-LGPL-exception-1.0.txt`). We use them unmodified.

- Source and build instructions: <https://github.com/kovacsv/occt-import-js>, release
  0.0.23. Its submodule `occt` names the exact source of Open CASCADE Technology
  (<https://git.dev.opencascade.org/repos/occt.git>).
- The library is a separate file, `frontend/dist/assets/occt-import-js-*.wasm`, loaded when
  a STEP file is opened. You may replace it with your own build of the same interface:
  overwrite that file, or put your build in `frontend/node_modules/occt-import-js/dist/`
  and build the frontend again.

## The converter of large STEP files (image tag `-cad`)

An image of its own, used only with the compose profile `cad`. It runs as a separate
program; the panel hands it a file and reads back the result.

- **cadquery-ocp** 7.9.3.1.1 (<https://github.com/CadQuery/OCP>, Apache-2.0,
  `licenses/Apache-2.0.txt`) is the Python binding of **Open CASCADE Technology** 7.9.3
  (LGPL-2.1 with the exception named above; source: <https://github.com/Open-Cascade-SAS/OCCT>,
  tag `V7_9_3`). We use both unmodified, as published on PyPI. The Open CASCADE libraries
  are separate files in `/opt/cad/py/cadquery_ocp.libs`: you may replace them with your own
  build. The same folder holds the libraries the package brings along, among them FreeImage,
  used under the FreeImage Public License 1.0, and FreeType, fontconfig, OpenEXR, LibRaw,
  libjpeg-turbo, libpng, libtiff, libwebp, OpenJPEG, Little CMS and the GCC runtime.
- **VTK** 9.6.2 (<https://vtk.org>), needed by cadquery-ocp to load.
- **gltfpack** 1.3.0 by Arseny Kapoulkine (<https://github.com/zeux/meshoptimizer>).

The previews of Office files use the image `gotenberg/gotenberg` (MIT), which contains
LibreOffice (MPL-2.0). We do not distribute it: your server fetches it from its publisher.

## Web fonts

Subsets (Latin, Latin Extended) in WOFF2, as distributed by Google Fonts. Texts:
`licenses/OFL-1.1.txt`, `licenses/Apache-2.0.txt`.

| Files | Copyright | Licence |
|---|---|---|
| `archivo` | Copyright 2020 The Archivo Project Authors (https://github.com/Omnibus-Type/Archivo) | OFL-1.1 |
| `atkinson-hyperlegible` | Copyright 2020-2024 The Atkinson Hyperlegible Next Project Authors (https://github.com/googlefonts/atkinson-hyperlegible-next) | OFL-1.1 |
| `caveat` | Copyright 2014 The Caveat Project Authors (https://github.com/googlefonts/caveat) | OFL-1.1 |
| `comic-relief` | Copyright 2013 The Comic Relief Project Authors (https://github.com/loudifier/Comic-Relief) | OFL-1.1 |
| `dm-sans` | Copyright 2014 The DM Sans Project Authors (https://github.com/googlefonts/dm-fonts) | OFL-1.1 |
| `figtree` | Copyright 2022 The Figtree Project Authors (https://github.com/erikdkennedy/figtree) | OFL-1.1 |
| `geist` | Copyright 2024 The Geist Project Authors (https://github.com/vercel/geist-font) | OFL-1.1 |
| `ibm-plex-mono` | Copyright 2017 IBM Corp. All rights reserved. | OFL-1.1 |
| `ibm-plex-sans` | Copyright 2019 IBM Corp. All rights reserved. | OFL-1.1 |
| `inter` | Copyright 2016 The Inter Project Authors (https://github.com/rsms/inter) | OFL-1.1 |
| `jetbrains-mono` | Copyright 2020 The JetBrains Mono Project Authors (https://github.com/JetBrains/JetBrainsMono) | OFL-1.1 |
| `lexend` | Copyright 2019 The Lexend Project Authors (https://github.com/googlefonts/lexend) | OFL-1.1 |
| `lora` | Copyright 2011 The Lora Project Authors (https://github.com/cyrealtype/Lora-Cyrillic), with Reserved Font Name "Lora". | OFL-1.1 |
| `manrope` | Copyright 2019 The Manrope Project Authors (https://github.com/sharanda/manrope) | OFL-1.1 |
| `merriweather` | Copyright 2024 The Merriweather Project Authors (https://github.com/EbenSorkin/Merriweather4) with Reserved Font Name "Merriweather". | OFL-1.1 |
| `nunito` | Copyright 2014 The Nunito Project Authors (https://github.com/googlefonts/nunito) | OFL-1.1 |
| `open-sans` | Copyright 2020 The Open Sans Project Authors (https://github.com/googlefonts/opensans) | OFL-1.1 |
| `patrick-hand` | Copyright (c) 2012 Patrick Wagesreiter (mail@patrickwagesreiter.at) | OFL-1.1 |
| `plus-jakarta-sans` | Copyright 2020 The Plus Jakarta Sans Project Authors (https://github.com/tokotype/PlusJakartaSans) | OFL-1.1 |
| `roboto-condensed` | Copyright 2011 Google Inc. All Rights Reserved. | Apache-2.0 |
| `roboto-slab` | Copyright 2018 The Roboto Slab Project Authors (https://github.com/googlefonts/robotoslab) | Apache-2.0 |
| `rubik` | Copyright 2015 The Rubik Project Authors (https://github.com/googlefonts/rubik) | OFL-1.1 |
| `shantell-sans` | Copyright 2022 The Shantell Sans Project Authors (https://github.com/arrowtype/shantell-sans) | OFL-1.1 |
| `source-sans-3` | © 2023 Adobe (http://www.adobe.com/), with Reserved Font Name ‘Source’ | OFL-1.1 |
| `source-serif-4` | © 2014 - 2021 Adobe Systems Incorporated (http://www.adobe.com/), with Reserved Font Name ‘Source’. | OFL-1.1 |
| `space-grotesk` | Copyright 2020 The Space Grotesk Project Authors (https://github.com/floriankarsten/space-grotesk) | OFL-1.1 |
| `space-mono` | Copyright 2016 The Space Mono Project Authors (https://github.com/googlefonts/spacemono) | OFL-1.1 |
| `work-sans` | Copyright 2019 The Work Sans Project Authors (https://github.com/weiweihuanghuang/Work-Sans) | OFL-1.1 |
