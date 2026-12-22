---
resource: edablo://docs/widgets/matrix
title: Widget - Matrix (board on two axes)
version: 1.1
date: 2026-10-31
---

## English

**What it is.** A kanban across **two axes**: rows from one field, columns from another, cards in
the cells. Dragging a card to another cell changes **both** fields.

**Use it when** two things decide where a record belongs: "tasks by person and by status",
"orders by week and by production stage".

**Do not use it** for one axis - that is the Kanban view of a table widget.

**What it needs.** Two fields with a limited set of values (single select or link) and a card label field.

**Shape.** `config`: `tableId`, `rowFieldId`, `colFieldId`, `labelFieldId`, `extraFieldId`,
`showEmpty`, `allowDragEdit`.

**Checked when proposed.** Rows from a single select or a link, columns from a single select only (a link as columns is refused).

## Polski

**Co to jest.** Kanban na **dwóch osiach**: wiersze z jednego pola, kolumny z drugiego, karty w
komórkach. Przeciągnięcie karty do innej komórki zmienia **oba** pola.

**Użyj, gdy** o miejscu rekordu decydują dwie rzeczy: „zadania po osobie i po statusie”,
„zamówienia po tygodniu i po etapie produkcji”.

**Nie używaj** do jednej osi - to widok Kanban w widgecie tabeli.

**Czego wymaga.** Dwóch pól o ograniczonym zbiorze wartości (wybór pojedynczy albo link) i pola etykiety karty.

**Kształt.** `config`: `tableId`, `rowFieldId`, `colFieldId`, `labelFieldId`, `extraFieldId`,
`showEmpty`, `allowDragEdit`.

**Sprawdzane przy propozycji.** Wiersze z wyboru albo linku, kolumny wyłącznie z wyboru (link jako kolumny jest odrzucany).
