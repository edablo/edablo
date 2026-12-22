---
resource: edablo://docs/widgets/timer
title: Widget - Timer (start / stop time tracking)
version: 1.1
date: 2026-10-31
---

## English

**What it is.** A Start / Stop button. **Start** creates a row with the start time; **Stop**
fills the end time and the duration. Each row is one stretch of work, optionally with a note and
a link to what it was for (a job, a ticket). Today's stretches are listed under the clock.

**Use it when** people log time **as they work**: "start/stop on a job", "how long each repair takes".
If they type hours at the end of the day, a table or a form is simpler.

**What it needs.** A time log table with a **start** date-time field, an **end** date-time field
and a **duration** number field; optionally a note field and a link field to the job.

**Shape.** `config`: `tableId`, `startFieldId`, `endFieldId`, `durationFieldId`, `durationUnit`
(`minutes` | `hours`), `noteFieldId`, `linkFieldId`, `showToday`.

**Pitfalls.** Date fields must include the time, or every stretch starts at midnight.

**Checked when proposed.** Start/end must be date fields, the duration a number, the note text, the work item a link; `linkFilter` is a filter on the LINKED table and needs `linkFieldId`.

## Polski

**Co to jest.** Przycisk Start / Stop. **Start** tworzy wiersz z czasem rozpoczęcia; **Stop**
wpisuje czas zakończenia i trwanie. Każdy wiersz to jeden odcinek pracy, opcjonalnie z notatką i
linkiem do tego, czego dotyczył (zlecenie, zgłoszenie). Dzisiejsze odcinki są pod zegarem.

**Użyj, gdy** ludzie rejestrują czas **w trakcie pracy**: „start/stop na zleceniu”, „ile trwa
każda naprawa”. Gdy wpisują godziny na koniec dnia, tabela albo formularz są prostsze.

**Czego wymaga.** Tabeli rejestru czasu z polem **start** (data z godziną), polem **koniec**
(data z godziną) i polem **trwanie** (liczba); opcjonalnie pola notatki i linku do zlecenia.

**Kształt.** `config`: `tableId`, `startFieldId`, `endFieldId`, `durationFieldId`,
`durationUnit` (`minutes` | `hours`), `noteFieldId`, `linkFieldId`, `showToday`.

**Pułapki.** Pola dat muszą zawierać godzinę, inaczej każdy odcinek zaczyna się o północy.

**Sprawdzane przy propozycji.** Początek/koniec muszą być polami daty, czas liczbą, notatka tekstem, element pracy linkiem; `linkFilter` to filtr na tabeli POWIĄZANEJ i wymaga `linkFieldId`.
