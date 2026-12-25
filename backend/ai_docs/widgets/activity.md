---
resource: edablo://docs/widgets/activity
title: Widget - Activity (who changed what)
version: 1.2
date: 2026-12-25
---

## English

**What it is.** A stream of changes from the change history across the tables you pick: who
created, changed or deleted what, and when. A click opens the record.

**Use it when** the question is "what happened": "what changed today in orders and invoices",
"who edited the price list". For the history of **one** record, the record card already has it.

**Shape.** `config`: `tableIds` (list of table ids), `window` (`today` | `7d` | `30d`), `limit`
(1-200), `showRowEvents`, `actor` (optional: the full name of one person), `recordLayoutId`.

**Pitfalls.** It shows only what the viewer may see; hidden fields stay hidden in the stream too.
Entries show people by full name. In `actor` use the name, not an e-mail address: the setting is part
of the page, so everybody who opens the page receives it.

**Checked when proposed.** Every id in `tableIds` must be a table of this workspace; `recordLayoutId` opens rows of the FIRST table only.

## Polski

**Co to jest.** Strumień zmian z historii zmian w wybranych tabelach: kto co utworzył, zmienił
albo usunął i kiedy. Kliknięcie otwiera rekord.

**Użyj, gdy** pytanie brzmi „co się wydarzyło”: „co się dziś zmieniło w zamówieniach i
fakturach”, „kto edytował cennik”. Historię **jednego** rekordu ma już karta rekordu.

**Kształt.** `config`: `tableIds` (lista tabel), `window` (`today` | `7d` | `30d`), `limit`
(1-200), `showRowEvents`, `actor` (opcjonalnie: imię i nazwisko jednej osoby), `recordLayoutId`.

**Pułapki.** Pokazuje tylko to, co oglądający może widzieć; pola ukryte zostają ukryte także w strumieniu.
Wpisy pokazują osoby z imienia i nazwiska. W `actor` podaj imię i nazwisko, nie adres e-mail: to
ustawienie jest częścią strony, więc dostaje je każdy, kto ją otwiera.

**Sprawdzane przy propozycji.** Każde id w `tableIds` musi być tabelą tej przestrzeni; `recordLayoutId` otwiera wiersze tylko PIERWSZEJ tabeli.
