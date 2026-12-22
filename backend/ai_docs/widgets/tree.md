---
resource: edablo://docs/widgets/tree
title: Widget - Tree (hierarchy)
version: 1.3
date: 2026-10-31
---

## English

**What it is.** Records of one table that are **linked to themselves** (each row points at its
parent), shown as an expandable hierarchy with counts. Clicking a row opens the record.

**Use it when** things nest: "categories and subcategories", "bill of materials: assembly,
sub-assembly, part", "org chart", "tasks with subtasks".

**What it needs.** A **link field from the table to the same table** (Parent). A link to another
table is refused by the proposal check. If there is none, say so: the structure needs that field
first, and adding it is a change to the table, not to the page.

**Shape.** `config`: `tableId`, `parentFieldId` (the self-link), `startOpen` (`roots` | `all` |
`none`), `showCounts`, what a row shows - `slot1FieldId` (the row title; empty = the legacy label field,
else the table's primary field),
`slot2Fields` (further fields in order, each `{fieldId, label}`), `photoFieldId` + `photoSide`,
`rowHeight` - the sibling order `sortFieldId` + `sortDir`, `colorRules`, `filters`, user filter
tabs and dropdowns, `recordLayoutId`, `allowOpenRecord`. **Never write** `labelFieldId` or
`extraFieldId`: older trees still carry them, the designer no longer writes them, and a proposal
carrying them is refused - use `slot1FieldId` / `slot2Fields`.

## Polski

**Co to jest.** Rekordy jednej tabeli **połączone same ze sobą** (każdy wiersz wskazuje
rodzica), pokazane jako rozwijana hierarchia z licznikami. Kliknięcie wiersza otwiera rekord.

**Użyj, gdy** rzeczy się zagnieżdżają: „kategorie i podkategorie”, „BOM: zespół, podzespół,
część”, „schemat organizacyjny”, „zadania z podzadaniami”.

**Czego wymaga.** **Pola linku z tabeli do tej samej tabeli** (Rodzic). Link do innej tabeli
kontrola propozycji odrzuca. Gdy takiego pola nie ma, powiedz to: struktura wymaga najpierw tego
pola, a jego dodanie to zmiana tabeli, nie strony.

**Kształt.** `config`: `tableId`, `parentFieldId` (link do siebie), `startOpen` (`roots` | `all` |
`none`), `showCounts`, treść wiersza - `slot1FieldId` (tytuł wiersza; puste = stare pole etykiety,
a bez niego pole główne tabeli), `slot2Fields`
(kolejne pola w kolejności, każde `{fieldId, label}`), `photoFieldId` + `photoSide`, `rowHeight` -
porządek rodzeństwa `sortFieldId` + `sortDir`, `colorRules`, `filters`, zakładki i listy filtrów
czytelnika, `recordLayoutId`, `allowOpenRecord`. **Nigdy nie pisz** `labelFieldId` ani
`extraFieldId`: starsze drzewa je mają, designer już ich nie zapisuje, a propozycja z nimi jest
odrzucana - użyj `slot1FieldId` / `slot2Fields`.
