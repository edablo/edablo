---
resource: edablo://docs/widgets/image
title: Widget - Image
version: 1.0
date: 2026-10-29
---

## English

**What it is.** A picture or a logo from a link or an upload, optionally clickable.

**Use it when** a page needs a logo, a diagram, a floor plan. Pictures that belong to records
(product photos) are a file field shown by a Gallery view, not this widget.

**Shape.** `config`: `srcMode` (`url` | `upload`), `src`, `alt`, `fit` (`contain` | `cover`),
`align`, `href`. Upload keys (`fileName`, `mimeType`, `fileSig`, `fileExp`) are written by the
panel when a person uploads; an AI proposal uses `srcMode: "url"` only.

## Polski

**Co to jest.** Obraz albo logo z linku albo wgrane, opcjonalnie klikalne.

**Użyj, gdy** strona potrzebuje logo, schematu, planu hali. Zdjęcia należące do rekordów (zdjęcia
produktów) to pole plików pokazane widokiem Gallery, nie ten widget.

**Kształt.** `config`: `srcMode` (`url` | `upload`), `src`, `alt`, `fit` (`contain` | `cover`),
`align`, `href`. Klucze wgrywania (`fileName`, `mimeType`, `fileSig`, `fileExp`) zapisuje panel,
gdy człowiek wgrywa plik; propozycja AI używa wyłącznie `srcMode: "url"`.
