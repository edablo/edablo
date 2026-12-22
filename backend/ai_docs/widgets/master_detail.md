---
resource: edablo://docs/widgets/master_detail
title: Widget - Master detail (list left, record right)
version: 1.1
date: 2026-11-22
---

## English

**What it is.** A full-page split: a list of records on the left, the selected record's card on
the right, without a popup. It takes the whole page (one per page) and replaces what was there.

**Use it when** someone works **through records one after another** with everything visible:
"customers on the left, details on the right", "go through today's tickets".

**What it needs.** A table, a list view for the left side (usually Cards), and a **record layout**
of that table for the right pane. If the table has no layout yet, propose one first or tell the
person the right pane will show a default card.

**Shape.** `config.envelope` is a complete table-widget envelope (see `edablo://docs/widgets/table`)
for the left list; `config.recordLayoutId` names the layout for the right pane;
`config.listWidth` sets the list width in pixels (default 360).

**Numbers on the cards (progress bar).** Each entry of the list view's
`typeConfig.slot2Fields[]` (the same for list, kanban, tree and the gallery's `lines[].fields[]`) is
`{fieldId, label, progressMode, barColor, progressMax}`:
- `progressMode` decides HOW the number shows here: `value` (plain number, the default), `bar`, or
  `barValue` (bar with the number). It wins over the older `numberDisplay: "progress"` (+ `showValue`
  / `valueOnly`), which old pages still carry and which is still read - set `progressMode`.
- Field = default, widget = override. The field's `progressStart` / `progressEnd` / `progressMax`
  (`field_meta.save`, "Edit field > Progress bar") are the bar look EVERYWHERE that field shows.
  `barColor` (#rrggbb from the colour grid) and `progressMax` (> 0, default 100) on the entry
  override it on THESE cards and always win; leave them out and the field's look applies (neither
  set -> the built-in default). Same rule on a record card's field widget and a table column. To
  change the bar everywhere, change the field; to change it here only, set it on the entry.
Example - a green bar out of 100: `{"fieldId": "field_105", "label": "Progress", "progressMode":
"barValue", "barColor": "#22c55e", "progressMax": 100}`.

**Pitfalls.** It replaces the whole page content - never add it to a page that already has
widgets without saying so. For a simple list where a click may open a popup, a table widget is enough.

## Polski

**Co to jest.** Podział na całą stronę: lista rekordów po lewej, karta wybranego rekordu po
prawej, bez okna. Zajmuje całą stronę (jeden na stronę) i zastępuje to, co na niej było.

**Użyj, gdy** ktoś **przechodzi przez rekordy jeden po drugim** z wszystkim na wierzchu:
„klienci po lewej, szczegóły po prawej”, „przejdź przez dzisiejsze zgłoszenia”.

**Czego wymaga.** Tabeli, widoku listy po lewej (zwykle Cards) i **layoutu karty rekordu** tej
tabeli dla prawego panelu. Gdy tabela nie ma jeszcze layoutu, zaproponuj go najpierw albo powiedz,
że prawy panel pokaże kartę domyślną.

**Kształt.** `config.envelope` to pełna koperta widgetu tabeli (patrz
`edablo://docs/widgets/table`) dla listy; `config.recordLayoutId` wskazuje layout prawego
panelu; `config.listWidth` to szerokość listy w pikselach (domyślnie 360).

**Liczby na kartach (pasek postępu).** Każdy wpis `typeConfig.slot2Fields[]` widoku listy (tak samo
lista, kanban, drzewo i `lines[].fields[]` galerii) to `{fieldId, label, progressMode, barColor,
progressMax}`:
- `progressMode` decyduje, JAK pokazać tu liczbę: `value` (sama liczba, domyślnie), `bar` (pasek) albo
  `barValue` (pasek z liczbą). Wygrywa ze starszym `numberDisplay: "progress"` (+ `showValue` /
  `valueOnly`), które stare strony nadal mają i które nadal jest czytane - ustawiaj `progressMode`.
- Pole = domyślne, widżet = nadpisanie. `progressStart` / `progressEnd` / `progressMax` pola
  (`field_meta.save`, „Edytuj pole > Progress bar”) to wygląd paska WSZĘDZIE, gdzie pole się pokazuje.
  `barColor` (#rrggbb z siatki kolorów) i `progressMax` (> 0, domyślnie 100) we wpisie nadpisują go
  NA TYCH kartach i zawsze wygrywają; bez nich obowiązuje wygląd pola (bez obu - wbudowany domyślny).
  Tak samo na widżecie pola karty rekordu i w kolumnie tabeli. Żeby zmienić pasek wszędzie, zmień
  pole; żeby tylko tutaj - ustaw go we wpisie.
Przykład - zielony pasek do 100: `{"fieldId": "field_105", "label": "Zaawansowanie", "progressMode":
"barValue", "barColor": "#22c55e", "progressMax": 100}`.

**Pułapki.** Zastępuje całą zawartość strony - nigdy nie dokładaj go do strony, która ma już
widgety, bez powiedzenia o tym. Do prostej listy, w której kliknięcie może otworzyć okno,
wystarczy widget tabeli.
