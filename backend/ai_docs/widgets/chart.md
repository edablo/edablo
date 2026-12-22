---
resource: edablo://docs/widgets/chart
title: Widget - Chart
version: 1.2
date: 2026-11-11
---

## English

**What it is.** A chart over one table, aggregated on the server: **bar**, **line**, **area**,
**pie**, **donut**, **scatter** or **funnel**. One field on the X axis (a category, or a date
grouped by day/week/month/year), a metric on Y (count of records, or sum/average/median/min/max/
distinct count of a number field), optionally a **second series grouped by** another field, and
optionally a **second Y axis** (combo). Clicking a bar shows the records behind it.

**Use it when** the person wants to see a **shape**: a trend over time, a share, a comparison
between categories. "Monthly sales chart" is a chart - never a pivot.

**Do not use it** for a single number (`stat`) or a table of numbers to read cell by cell (`pivot`).

**What it needs.** X axis: a date field (with a date grouping) or a field with a limited set of
values (single select, link, text with few values). A text field with a different value in every
row makes a useless chart - say so instead of building it. Y: count needs no field; every other
aggregate needs a number field.

**Example - sales per month** (invented ids):
```json
{"id": "w_sales", "type": "chart", "x": 0, "y": 0, "w": 12, "h": 20,
 "config": {"tableId": "502", "chartType": "bar",
   "x": {"fieldId": "field_201", "filter": null, "dateBucket": "month"},
   "y": {"agg": "sum", "fieldId": "field_202", "label": "Net sales"},
   "group": null, "y2": null, "stacking": "standard", "title": "Sales per month"}}
```

**Progress bar** (`chartType: "progress"`, shown to people as its own widget "Progress bar").
"How many of how many are done", as one horizontal bar of status segments with a label
"A of B" and a legend with counts - or a list of such bars, one per project. Two shapes,
from the same keys a chart already has:
- **one bar** - the status field on `x` (`"sort": "options"` keeps the process order), `group: null`;
- **one bar per X** - the thing on `x` (a project link, an operation type), the status field on `group`.
`progress.roles` says what is measured: status name -> `done` (counts in A and B), `total`
(B only - the default for any status not listed) or `skip` (cancelled: not drawn, not counted).
`progress.label`: `count` ("40 of 47", the default), `percent` or `none`. `legend`: `top`,
`bottom` or `hidden`. In a list, `progress.sort` orders the bars: `options`, `alpha_asc`,
`alpha_desc`, `remaining` (most left to do first) or `value`. `progress.thickness`: `thin`,
`medium` (default) or `thick`. `progress.legendLayout`: `row` (default, one line that wraps only
when the card is narrow), `column` (one under another) or `grid` (two columns). When the status
field is a **number** there are no options to give a role: `progress.doneValue` (for example 100) is
the value that counts as done, `progress.doneColor` / `progress.otherColor` colour the done and the
other segments (a colour in `colors` for one status still wins). On a **record card** the bar is not a widget of its own: it is a view
of type `chart` inside a `linked` record widget (`config.envelope.views[].type: "chart"`, the
same keys under that view's `typeConfig`, the title in `typeConfig.title`); it counts only the rows
linked to the open record, `typeConfig.hideWhenEmpty: true` drops the bar when there is nothing
to count, and `typeConfig.statJump` is the go-to-page target of a click.
```json
{"id": "w_buy", "type": "chart", "x": 0, "y": 0, "w": 12, "h": 6,
 "config": {"tableId": "502", "chartType": "progress", "legend": "bottom",
   "x": {"fieldId": "field_210", "sort": "options"}, "group": null,
   "y": {"agg": "count"},
   "progress": {"roles": {"Delivered": "done", "Cancelled": "skip"}, "label": "count"},
   "title": "Purchases"}}
```

**Pitfalls.** Changing the table resets the axes. Pie and donut take no second Y axis. A chart
with a grouping field and many values becomes unreadable; limit the categories ("Top categories
by value").

## Polski

**Co to jest.** Wykres nad jedną tabelą, agregowany na serwerze: **bar**, **line**, **area**,
**pie**, **donut**, **scatter** albo **funnel**. Jedno pole na osi X (kategoria albo data
grupowana po dniu/tygodniu/miesiącu/roku), metryka na Y (liczba rekordów albo
suma/średnia/mediana/min/max/liczba unikalnych z pola liczbowego), opcjonalnie **druga seria
grupowana** po innym polu i opcjonalnie **druga oś Y** (combo). Kliknięcie słupka pokazuje
rekordy za nim.

**Użyj, gdy** ktoś chce zobaczyć **kształt**: trend w czasie, udział, porównanie kategorii.
„Wykres sprzedaży miesięcznie” to chart - nigdy pivot.

**Nie używaj** do jednej liczby (`stat`) ani tabeli liczb czytanej komórka po komórce (`pivot`).

**Czego wymaga.** Oś X: pole daty (z grupowaniem dat) albo pole o ograniczonym zbiorze wartości
(wybór pojedynczy, link, tekst o niewielu wartościach). Pole tekstowe z inną wartością w każdym
wierszu daje bezużyteczny wykres - powiedz to zamiast go budować. Y: liczba rekordów nie wymaga
pola; każdy inny agregat wymaga pola liczbowego.

**Przykład** - patrz wyżej (sprzedaż miesięcznie, zmyślone identyfikatory).

**Pasek postępu** (`chartType: "progress"`, dla ludzi osobny widget „Progress bar”). „Ile z
ilu zrobione” jako jeden poziomy pasek segmentów statusów z napisem „A z B” i legendą z
liczbami - albo lista takich pasków, po jednym na projekt. Jeden pasek: pole statusu na `x`
(`"sort": "options"` trzyma kolejność procesu), `group: null`. Pasek na każde X: na `x` to,
po czym dzielimy (link do projektu, typ operacji), pole statusu na `group`. `progress.roles`:
nazwa statusu -> `done` (liczy się do A i B), `total` (tylko do B; domyślne dla statusu, którego
nie ma na liście) albo `skip` (anulowane: nie rysowane, nie liczone). `progress.label`: `count`
(„40 z 47”), `percent` albo `none`. Kolejność pasków w liście: `progress.sort`. `progress.thickness`:
`thin`, `medium` (domyślnie) albo `thick`. `progress.legendLayout`: `row` (domyślnie, w jednej
linii, zawija się tylko na wąskiej karcie), `column` (jedno pod drugim) albo `grid` (dwie kolumny).
Gdy pole statusu jest **liczbą**, nie ma opcji, którym można dać rolę: `progress.doneValue` (np. 100)
to wartość uznawana za gotową, `progress.doneColor` / `progress.otherColor` kolorują segmenty gotowe
i pozostałe (kolor wpisany w `colors` dla jednego statusu nadal wygrywa). Na **karcie rekordu** pasek nie jest osobnym widgetem: to
widok typu `chart` w widgecie rekordu `linked` (`config.envelope.views[].type: "chart"`, te same
klucze w `typeConfig` tego widoku, tytuł w `typeConfig.title`); liczy tylko wiersze powiązane z
otwartym rekordem, `typeConfig.hideWhenEmpty: true` ukrywa pasek, gdy nie ma czego liczyć, a
`typeConfig.statJump` to cel przejścia po kliknięciu.

**Pułapki.** Zmiana tabeli zeruje osie. Pie i donut nie mają drugiej osi Y. Wykres z polem
grupującym o wielu wartościach jest nieczytelny; ogranicz kategorie („Top categories by value”).
