---
resource: edablo://docs/widgets/pivot
title: Widget - Pivot (summary matrix)
version: 1.0
date: 2026-10-29
---

## English

**What it is.** A grid of numbers: **rows** come from one field (usually a date grouped by month,
or a category), **columns** are metrics you define one by one - each with its own aggregate
(count, sum, average, median, min, max, distinct), its own value field and **its own filter**.
Rows can be grouped by a second field. Exportable.

**Use it when** the person will **read numbers**: "per month: invoices issued, invoices paid,
amount outstanding"; "per technician: tickets, hours, expenses". The per-column filter is what
makes it different from a chart - "count of done" and "count of new" side by side.

**Do not use it** for "a chart of X per month" - that is `chart`.

**What it needs.** A row field (date or category) and at least one metric; sum/average need a
number field. Empty months can be filled in, and a date range (from/to, e.g. 2026-01..2026-12)
can be fixed.

**Example - per month: new and done tickets** (invented ids):
```json
{"id": "w_summary", "type": "pivot", "x": 0, "y": 0, "w": 12, "h": 20,
 "config": {"tableId": "503",
   "rows": {"fieldId": "field_301", "dateBucket": "month", "order": "desc"},
   "metrics": [
     {"_id": "m1", "label": "Reported", "agg": "count", "fieldId": ""},
     {"_id": "m2", "label": "Done", "agg": "count", "fieldId": "",
      "filter": {"logicalOperator": "and", "conditions": [
        {"id": "c1", "type": "condition", "field": "field_302", "fieldUidt": "SingleSelect",
         "operator": "equal", "value": "Done"}]}}],
   "title": "Tickets per month"}}
```

**Pitfalls.** Changing the table resets rows, metrics and filters. Keep the number of metrics
small (3-6); the person reads every cell.

## Polski

**Co to jest.** Siatka liczb: **wiersze** pochodzą z jednego pola (zwykle daty grupowanej po
miesiącu albo kategorii), **kolumny** to metryki definiowane po kolei - każda z własnym agregatem
(count, sum, avg, median, min, max, distinct), własnym polem wartości i **własnym filtrem**.
Wiersze można grupować po drugim polu. Da się eksportować.

**Użyj, gdy** ktoś będzie **czytał liczby**: „per miesiąc: faktury wystawione, opłacone, kwota
do zapłaty”; „per technik: zgłoszenia, godziny, wydatki”. Filtr per kolumna odróżnia go od
wykresu - „liczba zrobionych” i „liczba nowych” obok siebie.

**Nie używaj** do „wykresu X per miesiąc” - to `chart`.

**Czego wymaga.** Pola wierszy (data albo kategoria) i co najmniej jednej metryki; suma/średnia
wymagają pola liczbowego. Puste miesiące można dopełnić, a zakres dat (od/do, np.
2026-01..2026-12) ustalić na sztywno.

**Przykład** - patrz wyżej (per miesiąc: zgłoszenia nowe i zrobione).

**Pułapki.** Zmiana tabeli zeruje wiersze, metryki i filtry. Trzymaj niewiele metryk (3-6);
ktoś czyta każdą komórkę.
