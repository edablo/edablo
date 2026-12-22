---
resource: edablo://docs/examples
title: Worked examples - from a sentence to a proposal
version: 1.4
date: 2026-10-31
include: examples.json
---

## English

Sixteen sentences people say, and the proposal that answers each one. They run against one invented
workspace (listed below as the fixture) - the ids and names are fictional. Read them for the
**shape** of a good proposal: one purpose, a summary in plain words, the endpoint with its
`{placeholders}`, the ids in `target`, and a payload that follows the widget schema.

Where a sentence looks like it wants a different widget, the case names it under `not` - for
example a monthly sales chart is a `chart`, not a `pivot`.

Every new page comes as `page.create` together with a `sidebar.save` that lists it in the menu -
a page nobody can reach is not finished. Two cases build structure instead of a page: a new field
(`field.create`) and a new table (`table.create`; its fields, page and example records can ride in the same proposal by name - see "A whole small app" in concepts). One
changes a field's EDABLO settings (`field_meta.save`): an address field becomes a location.
Two build the widgets that need a particular field: a route map (`map`) on a Location field,
and a hierarchy (`tree`) on a link from the table to itself. One gathers several thresholds on
one alert board (`alerts`).

Three of the sixteen apply a ready **template** instead of writing a page: when an industry pattern
already has one (`edablo://docs/patterns/<industry>`), mapping it onto the person's tables is
shorter and safer than composing the same page by hand.

## Polski

Szesnaście zdań, które ludzie mówią, i propozycja, która odpowiada na każde z nich. Działają na
jednej zmyślonej przestrzeni (wypisanej niżej jako fixture) - identyfikatory i nazwy są fikcyjne.
Czytaj je dla **kształtu** dobrej propozycji: jeden cel, podsumowanie zwykłymi słowami, endpoint
z `{placeholderami}`, identyfikatory w `target` i payload zgodny ze schematem widgetu.

Gdy zdanie wygląda, jakby chciało innego widgetu, przypadek nazywa go w `not` - na przykład
miesięczny wykres sprzedaży to `chart`, nie `pivot`.

Każda nowa strona przychodzi jako `page.create` razem z `sidebar.save`, który wpisuje ją do menu -
strona, do której nikt nie trafi, nie jest skończona. Dwa przypadki budują strukturę zamiast
strony: nowe pole (`field.create`) i nową tabelę (`table.create`; jej pola, strona i przykładowe rekordy mogą iść w tej samej propozycji po nazwie - patrz „Cała mała aplikacja” w concepts). Jeden zmienia ustawienia pola w EDABLO (`field_meta.save`): pole adresu staje się
lokalizacją. Dwa budują widgety, które potrzebują konkretnego pola: mapę trasy (`map`) na
polu Lokalizacja i hierarchię (`tree`) na linku tabeli do samej siebie. Jeden zbiera kilka progów na jednej
tablicy alertów (`alerts`).

Trzy z szesnastu stosują gotowy **szablon** zamiast pisać stronę: gdy wzorzec branżowy już go ma
(`edablo://docs/patterns/<branża>`), dopasowanie go do tabel klienta jest krótsze i
bezpieczniejsze niż składanie tej samej strony ręcznie.
