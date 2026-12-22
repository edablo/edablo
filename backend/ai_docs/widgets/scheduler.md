---
resource: edablo://docs/widgets/scheduler
title: Widget - Scheduler (resources against time)
version: 1.1
date: 2026-10-31
---

## English

**What it is.** **Resources as rows** (people, vans, machines), **time across** (day, week,
month), records as **blocks** from their start to their end. Dragging a block moves it in time or
hands it to another resource. Optional workload: hours per block against a capacity, with
overload highlighted.

**Use it when** the question is "who/what does which job when": "which van does which route on
which day", "machines as rows, jobs as blocks".

**Do not use it** when there is no resource - dates alone belong in the Calendar view of a table widget.

**What it needs.** A table with a **link (or select) to the resource**, a **start** date and an
**end** date; a label field for the block.

**Shape.** `config`: `tableId`, `resourceFieldId`, `startFieldId`, `endFieldId`, `labelFieldId`,
`scale` (`day` | `week` | `month`), `allowDragEdit`, `showUnassigned`; workload:
`hoursFieldId`, `capacityHours` or `capacityFieldId`.

**Checked when proposed.** The resource must be a select or a link and start/end date fields. `capacityFieldId` is a number field on the RESOURCE's record, so it is accepted only when the resource is a link; with a select resource use `capacityHours`.

## Polski

**Co to jest.** **Zasoby w wierszach** (ludzie, busy, maszyny), **czas w poziomie** (dzień,
tydzień, miesiąc), rekordy jako **bloki** od startu do końca. Przeciągnięcie bloku przesuwa go
w czasie albo przekazuje innemu zasobowi. Opcjonalne obciążenie: godziny na blok względem
pojemności, z zaznaczonym przeciążeniem.

**Użyj, gdy** pytanie brzmi „kto/co robi które zlecenie kiedy”: „który bus jedzie którą trasą
którego dnia”, „maszyny w wierszach, zlecenia jako bloki”.

**Nie używaj**, gdy nie ma zasobu - same daty należą do widoku Calendar w widgecie tabeli.

**Czego wymaga.** Tabeli z **linkiem (albo wyborem) do zasobu**, datą **startu** i datą
**końca**; pola etykiety bloku.

**Kształt.** `config`: `tableId`, `resourceFieldId`, `startFieldId`, `endFieldId`,
`labelFieldId`, `scale` (`day` | `week` | `month`), `allowDragEdit`, `showUnassigned`;
obciążenie: `hoursFieldId`, `capacityHours` albo `capacityFieldId`.

**Sprawdzane przy propozycji.** Zasób musi być wyborem albo linkiem, początek i koniec polami daty. `capacityFieldId` to pole liczbowe na rekordzie ZASOBU, więc przechodzi tylko przy zasobie-linku; przy zasobie-wyborze użyj `capacityHours`.
