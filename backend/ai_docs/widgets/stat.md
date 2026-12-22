---
resource: edablo://docs/widgets/stat
title: Widget - Stat Tile (one number)
version: 1.0
date: 2026-10-29
---

## English

**What it is.** A tile with one number computed on the server: a **Count** of records, a
**Summary** of one field (sum, average, median, min, max, range, empty/filled/unique and their
percentages; for dates earliest, latest, range in days or months), or **Multi** - several
sources combined by a formula (A+B, A/B...).

**Use it when** the answer is a single figure: "how many open orders", "invoiced this month",
"overdue tasks". Optional chapters: a **goal** (progress to a target), a **comparison** with the
previous month/quarter/year, a **sparkline** of the last 12 periods, **colour conditions**
(green at 0, red otherwise), and **On click - open filtered list** to show the rows behind it.

**Do not use it** when the person wants a value per month or per category (`chart`, `pivot`).

**What it needs.** A table; for Summary a field whose type fits (sum and average need a number;
earliest/latest need a date). Filters narrow which rows count. A date condition can use the
word `today` as its value, so "overdue" stays true every day.

**Example - overdue tasks, red when any** (invented ids):
```json
{"id": "w_overdue", "type": "stat", "x": 0, "y": 0, "w": 6, "h": 8,
 "config": {"tableId": "501", "field": "", "aggregation": "count_records",
   "title": "Overdue", "frameStyle": "border", "decimals": 0,
   "filters": {"logicalOperator": "and", "conditions": [
     {"id": "c1", "type": "condition", "field": "field_104", "fieldUidt": "Date",
      "operator": "date_is_before", "value": "today"}]},
   "onClick": {"action": "filtered_list"},
   "colorRules": [{"id": "zero", "operator": "=", "value": "0", "color": "#22c55e", "applyBg": true},
                  {"id": "otherwise", "operator": "otherwise", "color": "#ef4444", "applyBg": true}]}}
```

**Pitfalls.** Count needs `field: ""`. A date condition with a fixed date written into it
("2026-10-29") is right on the day it is built and wrong ever after - use `today`.

## Polski

**Co to jest.** Kafel z jedną liczbą liczoną na serwerze: **Count** (liczba rekordów),
**Summary** jednego pola (suma, średnia, mediana, min, max, rozstęp, puste/wypełnione/unikalne i
ich procenty; dla dat najwcześniejsza, najpóźniejsza, rozpiętość w dniach albo miesiącach) albo
**Multi** - kilka źródeł połączonych formułą (A+B, A/B…).

**Użyj, gdy** odpowiedź to jedna liczba: „ile otwartych zamówień”, „zafakturowane w tym
miesiącu”, „zaległe zadania”. Rozdziały opcjonalne: **cel** (postęp do celu), **porównanie** z
poprzednim miesiącem/kwartałem/rokiem, **sparkline** z 12 ostatnich okresów, **kolory warunkowe**
(zielony przy 0, czerwony w przeciwnym razie) i **On click - open filtered list**, czyli
rekordy stojące za liczbą.

**Nie używaj**, gdy ktoś chce wartości per miesiąc albo per kategoria (`chart`, `pivot`).

**Czego wymaga.** Tabeli; dla Summary pola o pasującym typie (suma i średnia - liczba;
najwcześniejsza/najpóźniejsza - data). Filtry zawężają, które wiersze się liczą. Warunek na
dacie może mieć wartość `today`, dzięki czemu „po terminie” jest prawdą każdego dnia.

**Przykład** - patrz wyżej (zaległe zadania, na czerwono, gdy jest choć jedno).

**Pułapki.** Count wymaga `field: ""`. Warunek daty ze sztywną datą („2026-10-29”) jest
poprawny w dniu budowy i błędny każdego następnego - używaj `today`.
