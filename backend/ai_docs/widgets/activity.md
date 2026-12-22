---
resource: edablo://docs/widgets/activity
title: Widget - Activity (who changed what)
version: 1.1
date: 2026-10-31
---

## English

**What it is.** A stream of changes from the change history across the tables you pick: who
created, changed or deleted what, and when. A click opens the record.

**Use it when** the question is "what happened": "what changed today in orders and invoices",
"who edited the price list". For the history of **one** record, the record card already has it.

**Shape.** `config`: `tableIds` (list of table ids), `window` (`today` | `7d` | `30d`), `limit`
(1-200), `showRowEvents`, `actor` (optional: one person), `recordLayoutId`.

**Pitfalls.** It shows only what the viewer may see; hidden fields stay hidden in the stream too.

**Checked when proposed.** Every id in `tableIds` must be a table of this workspace; `recordLayoutId` opens rows of the FIRST table only.

## Polski

**Co to jest.** Strumień zmian z historii zmian w wybranych tabelach: kto co utworzył, zmienił
albo usunął i kiedy. Kliknięcie otwiera rekord.

**Użyj, gdy** pytanie brzmi „co się wydarzyło”: „co się dziś zmieniło w zamówieniach i
fakturach”, „kto edytował cennik”. Historię **jednego** rekordu ma już karta rekordu.

**Kształt.** `config`: `tableIds` (lista tabel), `window` (`today` | `7d` | `30d`), `limit`
(1-200), `showRowEvents`, `actor` (opcjonalnie: jedna osoba), `recordLayoutId`.

**Pułapki.** Pokazuje tylko to, co oglądający może widzieć; pola ukryte zostają ukryte także w strumieniu.

**Sprawdzane przy propozycji.** Każde id w `tableIds` musi być tabelą tej przestrzeni; `recordLayoutId` otwiera wiersze tylko PIERWSZEJ tabeli.
