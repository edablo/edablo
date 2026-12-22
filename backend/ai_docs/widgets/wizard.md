---
resource: edablo://docs/widgets/wizard
title: Widget - Multi-step form
version: 1.1
date: 2026-10-31
---

## English

**What it is.** A record **form** placed on the page as a wizard: one form section per step,
Back / Next, and the last step creates the row.

**Use it when** creating a record needs guidance: "new order in three steps", "intake form for
a new client".

**What it needs.** A table and a **form** of that table whose sections become the steps. The
steps are designed in the form (Settings - Forms), not in the widget.

**Shape.** `config`: `tableId`, `formId`.

**Pitfalls.** If the table has no form yet, the form has to be proposed first; the widget alone
shows nothing to fill in.

**Checked when proposed.** `tableId` must be a table of this workspace; an empty `formId` uses the table's default form.

## Polski

**Co to jest.** **Formularz** rekordu postawiony na stronie jako kreator: jedna sekcja formularza
na krok, Wstecz / Dalej, a ostatni krok tworzy wiersz.

**Użyj, gdy** tworzenie rekordu wymaga prowadzenia: „nowe zamówienie w trzech krokach”,
„formularz przyjęcia nowego klienta”.

**Czego wymaga.** Tabeli i **formularza** tej tabeli, którego sekcje stają się krokami. Kroki
projektuje się w formularzu (Settings - Forms), nie w widgecie.

**Kształt.** `config`: `tableId`, `formId`.

**Pułapki.** Gdy tabela nie ma jeszcze formularza, najpierw trzeba go zaproponować; sam widget
nie pokaże niczego do wypełnienia.

**Sprawdzane przy propozycji.** `tableId` musi być tabelą tej przestrzeni; puste `formId` używa domyślnego formularza tabeli.
