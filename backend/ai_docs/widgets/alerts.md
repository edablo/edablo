---
resource: edablo://docs/widgets/alerts
title: Widget - Alert board
version: 1.1
date: 2026-10-31
---

## English

**What it is.** A list of **rules with thresholds** over tables: "overdue tasks > 0", "items
below minimum > 0", "orders waiting more than 3 days > 5". Rules that fire sit on top, coloured by
severity (red, amber, info); quiet ones can be hidden. A click opens the rows behind a rule.

**Use it when** the person wants to know **what needs a reaction**, across several tables, in one place.
For one number with a colour, a `stat` tile is enough.

**Shape.** `config.rules`: `[{key, label, tableId, aggregation (count_records | sum | avg | min |
max), field, op (gt | gte | lt | lte | eq | ne), threshold, severity (red | amber | info), filters,
quietLabel}]`; `showQuiet`, `refreshSec` (at least 15).

**Pitfalls.** A rule compares an aggregate with a fixed threshold; it cannot compare two fields
of the same row ("quantity below its own minimum"). For that, add a formula field to the table
(e.g. "Below minimum" = quantity < minimum) and count the rows where it is true.

**Checked when proposed.** A rule's `field` is the field's **title** ("Hours"), not its id - the board stores it that way; for `sum`/`avg`/`min`/`max` it must be a number field. Give each rule a unique `key` (e.g. `r_overdue`). `filters` is a normal filter tree on the rule's table.

## Polski

**Co to jest.** Lista **reguł z progami** nad tabelami: „zadania po terminie > 0”, „pozycje
poniżej minimum > 0”, „zamówienia czekające ponad 3 dni > 5”. Reguły, które się odpalają, są na
górze, w kolorze ważności (czerwony, bursztynowy, info); spokojne można ukryć. Kliknięcie
otwiera wiersze za regułą.

**Użyj, gdy** ktoś chce wiedzieć, **co wymaga reakcji**, w kilku tabelach naraz, w jednym miejscu.
Do jednej liczby z kolorem wystarczy kafel `stat`.

**Kształt.** `config.rules`: `[{key, label, tableId, aggregation (count_records | sum | avg | min |
max), field, op (gt | gte | lt | lte | eq | ne), threshold, severity (red | amber | info), filters,
quietLabel}]`; `showQuiet`, `refreshSec` (co najmniej 15).

**Pułapki.** Reguła porównuje agregat ze stałym progiem; nie porówna dwóch pól tego samego
wiersza („stan poniżej własnego minimum”). Do tego dodaj do tabeli pole formuły (np. „Poniżej
minimum” = stan < minimum) i licz wiersze, w których jest prawdą.

**Sprawdzane przy propozycji.** `field` reguły to **nazwa** pola („Godziny”), nie jego id - tak zapisuje ją tablica; przy `sum`/`avg`/`min`/`max` musi to być pole liczbowe. Każda reguła ma unikalny `key` (np. `r_overdue`). `filters` to zwykłe drzewo filtra na tabeli reguły.
