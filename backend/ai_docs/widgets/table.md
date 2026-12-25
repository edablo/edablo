---
resource: edablo://docs/widgets/table
title: Widget - Table (data widget with views)
version: 1.2
date: 2026-11-23
aliases: data
---

## English

**What it is.** The main data widget: rows of one table, which people read, filter and edit.
One table widget holds one or more **views** of the same rows, switched in its toolbar:
**Table** (grid), **Cards** (list), **Kanban**, **Calendar**, **Gallery**, **Timeline**,
**Tree**, **Scheduler**, **Matrix**, **Route map** and **Record detail** (one record inline). New widgets are stored with
type `data`; `table` is the older name of the same thing.

**Use it when** the person wants to see or work through records. Pick the view by the question:
- a grid to edit and sort -> **Table**;
- stages someone drags a card through -> **Kanban** (needs a single select field to stack by);
- things on days -> **Calendar** (needs a date field; a second date makes multi-day events);
- things with a picture -> **Gallery** (uses the first file field unless told otherwise;
  `typeConfig.photoFit`: `contain` = whole picture, the default, `cover` = fills the photo area, edges cropped);
- phases with start and end over weeks -> **Timeline**.

**Do not use it** for one number (`stat`), a trend (`chart`) or a grid of totals (`pivot`).

**What the designer sees.** Chapters: Views, Data Source (table), Filters (the designer's fixed
filter - viewers cannot remove it), Columns, Sort, Grouping, Colors, User Filters (tabs and
dropdowns the viewer can use), Interactions (search, sort, filter, add, duplicate, delete rows,
open record details, import, export - each limitable to roles), Access, Visible.

**Shape.** The widget is an envelope next to an almost empty `config`:
`shared` (table and the designer's filter) + `views[]` (each with `type`, `sort`, `group` and a
`typeConfig` for that view type) + `viewAccess` (the default view and whether viewers may switch; leave `enabledTypes` out - the
editor recomputes it from `views[]` whenever a view changes and nothing reads it). Fields are referenced as `field_<id>`.

**Options worth offering** (all in the Table view's `typeConfig` unless noted):
- `columns.<field>` - per-column settings, a closed list: `visible`, `locked`, `customLabel`, `linkDisplay`, `linkMiniatureConfig`, `linkFilter`, `aiSuggest`, `codeAs`, `attachmentDisplayMode`. Any other key (`editable`, `readOnly`, `width`...) is refused with its name.
- `columns.<field>.locked: true` - the column cannot be edited in this view (the designer's "Allow editing" toggle off). It holds for every role, the owner included, and in a table on a record card (linked widget) the same way. It locks the panel only: an API or automation write (n8n) still goes through. Editable is the default - leave `locked` out. To limit editing by role across the whole panel use the field's `editRoles` instead.
- `hierarchy` `{parentFieldId, lead}` - rows nested under the row a link **to the same table** points at (a BOM, subtasks). Every row stays a full row. `lead`: `level`, `letter`, `outline` or `none`. Prints as a tree too. Grouping wins while it is on.
- `frozenCols` - how many columns stay pinned while scrolling sideways.
- `filterPersistence` - `remember` keeps the reader's last filter tab, `reset` starts each visit on the default.
- `showTabCounts` - `true` shows the row count on every filter tab (table and tree views); a table's counts arrive after its rows and follow the reader's dropdowns, filter and search. `hideEmptyTabs` - with counts on, hides tabs holding 0 rows (never the active tab or All). Use this instead of a row of `stat` count tiles that repeat the tabs' filters.
- `userDropdowns[].choices` - a **choice list (named filters)**: a dropdown bound to no field whose options are named condition sets, e.g. "In progress / Done / Everything". Each option is `{id, label, icon?, filters}`, `filters` written like a filter tab's (`{logicalOperator, conditions}`); an option with no conditions narrows nothing. The default is `defaultCondition: "choice"` + `defaultValue: "<option id>"`. No `fieldId` on it. The picked option ANDs with the active tab, like any dropdown. Example: `{"id": "drop_st", "label": "Status", "choices": [{"id": "ch_open", "label": "In progress", "filters": {"logicalOperator": "and", "conditions": [{"id": "c1", "type": "condition", "field": "field_7", "operator": "not_equal", "value": "Done"}]}}, {"id": "ch_done", "label": "Done", "filters": {"logicalOperator": "and", "conditions": [{"id": "c2", "type": "condition", "field": "field_7", "operator": "equal", "value": "Done"}]}}, {"id": "ch_all", "label": "Everything", "filters": {"logicalOperator": "and", "conditions": []}}], "defaultCondition": "choice", "defaultValue": "ch_open"}` (needs `userDropdownsEnabled: true`). To change one option, send the whole `userDropdowns` list back with that option edited; keep the option ids, a reader's remembered pick points at them.
- `cardActions` `{left, right, buttons}` - swipe and quick actions, on the card views.
- `pdf.labels` - the print button also offers a sheet of labels: `enabled`, `codeFieldId` (the column to encode), `kind` (`qr`, `code128`, `ean13`), `cols`, `wMm`, `hMm`, `showText`.
- Buttons in a dropdown: `buttons[].dropdown` and `group`. The layout (`buttonGroups`, `dropdowns`, `barOrder`) sits on the section or record widget that owns the bar, not on the table.

**The other view types need their fields in `typeConfig`,** or they draw only a prompt to set them up: `timeline` `startFieldId`; `tree` `parentFieldId`; `scheduler` `resourceFieldId` and `startFieldId`; `matrix` `rowFieldId` and `colFieldId`; `route` `locationFieldId`; `record_detail` `recordSource` (and `pinnedRowId` for `pinned`) with `recordLayoutId`. `prodtree` (production tree of a BOM) `parentFieldId` and `operations` (each `{fieldId, statusFieldId}` in the order of work; `doneValue` e.g. `Gotowe`); with `projectFieldId` and `defaultView: "work"` it is the By operation work list across every project, `workOperation` = the operation picked on open. one bar of operation tabs sits on top of every view; `counters` = `[{key, on, label?, icon?}]` = the tabs' second line in the order shown (`start` `waiting` `done` `pct` `inOrder` `check`; own label / lucide icon optional), `allTabLabel` = the first tab's name, `tilesHideZero` hides finished operations' tabs (`countersPlace` / `tilesSort` are no longer read); `opMarker` `icon` (default) | `color` | `iconColor`, with `operations[].icon` a lucide name. `skipRowsWhere` (a filter tree: matching rows carry no operation, e.g. standard parts; an assembly whose own row matches is a greyed card saying `skipLabel`, default "Not applicable"; `skipMode: "hide"` draws no card and moves its children up a level, default `grey`), `orderDoneStates` / `orderIgnoreStates` (order-status values: an order operation is done / does not count); Simple view `simpleRows` `group` (default) | `elements`, group line words `groupText` (`{name}` `{count}` `{elements}`), `elementWord` / `elementsWord`, `groupIcon`. The standalone widgets `tree`, `scheduler`, `matrix` and `map` have their own documents with the rest of those keys.

**Example - orders as a board with a list next to it** (invented ids):
```json
{"id": "w_orders", "type": "data", "x": 0, "y": 0, "w": 24, "h": 24, "_v": 2,
 "config": {},
 "shared": {"databaseId": "baserow", "tableId": "501",
            "developerFilter": {"logicalOperator": "and", "conditions": []}},
 "views": [
   {"viewId": "v_board", "name": "Board", "type": "kanban", "sort": [], "group": [],
    "typeConfig": {"stackFieldId": "field_103", "showUncategorized": false,
                   "lines": [{"size": "main", "fields": [{"fieldId": "field_101"}], "visibility": "always"}]}},
   {"viewId": "v_list", "name": "List", "type": "table", "sort": [{"id": "field_104", "desc": false}], "group": [],
    "typeConfig": {"colOrder": ["field_101", "field_103", "field_104"],
                   "columns": {"field_101": {"visible": true}, "field_103": {"visible": true},
                               "field_104": {"visible": true}}}}],
 "viewAccess": {"defaultViewId": "v_board", "allowUserSwitch": true}}
```

**Example - a read-only document list on a record card** (linked table widget, invented ids):
the table on the card shows the files, and nobody edits these columns in the panel; an automation fills them.
```json
{"views": [{"viewId": "v_docs", "name": "Documents", "type": "table", "sort": [], "group": [],
            "typeConfig": {"colOrder": ["field_201", "field_202", "field_203"],
                           "columns": {"field_201": {"visible": true, "locked": true},
                                       "field_202": {"visible": true, "locked": true},
                                       "field_203": {"visible": true, "locked": true, "customLabel": "File date"}}}}]}
```

**Pitfalls.**
- A Table view shows the columns in `typeConfig.colOrder`/`columns`; without them it shows every
  field, including automatic reverse links. Always list the columns.
- Read-only column = `locked: true`. There is no `editable` key; writing one is refused.
- "Open record details" is **off** by default in the Table view and on in the others.
- Changing the table of an existing widget clears every field-specific setting in all its views.

## Polski

**Co to jest.** Główny widget danych: wiersze jednej tabeli, które ludzie czytają, filtrują i
edytują. Jeden widget tabeli trzyma jeden lub więcej **widoków** tych samych wierszy,
przełączanych w pasku narzędzi: **Table** (siatka), **Cards** (lista), **Kanban**, **Calendar**,
**Gallery**, **Timeline**, **Tree**, **Record detail** (jeden rekord w miejscu) i kilka w becie.
Nowe widgety zapisują się z typem `data`; `table` to starsza nazwa tego samego.

**Użyj, gdy** ktoś chce zobaczyć rekordy albo przez nie przechodzić. Widok dobierz do pytania:
- siatka do edycji i sortowania -> **Table**;
- etapy, przez które przeciąga się kartę -> **Kanban** (wymaga pola wyboru pojedynczego do stosów);
- rzeczy na dniach -> **Calendar** (wymaga pola daty; druga data daje zdarzenia wielodniowe);
- rzeczy ze zdjęciem -> **Gallery** (bierze pierwsze pole plików, chyba że wskażesz inne;
  `typeConfig.photoFit`: `contain` = całe zdjęcie, domyślnie, `cover` = wypełnia pole zdjęcia, brzegi przycięte);
- fazy ze startem i końcem na tygodnie -> **Timeline**.

**Nie używaj** do jednej liczby (`stat`), trendu (`chart`) ani siatki sum (`pivot`).

**Co widzi designer.** Rozdziały: Views, Data Source (tabela), Filters (stały filtr designera -
oglądający go nie zdejmie), Columns, Sort, Grouping, Colors, User Filters (zakładki i listy
rozwijane dla oglądającego), Interactions (szukanie, sortowanie, filtr, dodawanie, duplikowanie,
usuwanie wierszy, otwieranie karty rekordu, import, eksport - każde do ograniczenia rolami),
Access, Visible.

**Kształt.** Widget to koperta obok prawie pustego `config`: `shared` (tabela i filtr designera)
+ `views[]` (każdy z `type`, `sort`, `group` i `typeConfig` dla danego typu widoku) +
`viewAccess` (widok domyślny i czy oglądający może przełączać; pomiń `enabledTypes` - edytor
przelicza go z `views[]` przy każdej zmianie widoku i nic go nie czyta).
Pola wskazuje się jako `field_<id>`.

**Opcje warte zaproponowania** (w `typeConfig` widoku Table, chyba że napisano inaczej):
- `columns.<field>` - ustawienia kolumny, zamknięta lista: `visible`, `locked`, `customLabel`, `linkDisplay`, `linkMiniatureConfig`, `linkFilter`, `aiSuggest`, `codeAs`, `attachmentDisplayMode`. Każdy inny klucz (`editable`, `readOnly`, `width`...) jest odrzucany z nazwą.
- `columns.<field>.locked: true` - kolumny nie da się edytować w tym widoku (przełącznik „Allow editing” w designerze wyłączony). Działa dla każdej roli, także właściciela, i tak samo w tabeli na karcie rekordu (widget linked). Blokuje tylko panel: zapis przez API albo automat (n8n) dalej przechodzi. Domyślnie kolumna jest edytowalna - wtedy pomiń `locked`. Ograniczenie edycji rolami w całym panelu to `editRoles` pola.
- `hierarchy` `{parentFieldId, lead}` - wiersze zagnieżdżone pod wierszem, na który wskazuje link **do tej samej tabeli** (BOM, podzadania). Każdy wiersz zostaje pełnym wierszem. `lead`: `level`, `letter`, `outline` albo `none`. Drukuje się też jako drzewo. Grupowanie ma pierwszeństwo, gdy jest włączone.
- `frozenCols` - ile kolumn zostaje przypiętych przy przewijaniu w bok.
- `filterPersistence` - `remember` pamięta ostatnią zakładkę filtra czytelnika, `reset` zaczyna każdą wizytę od domyślnej.
- `showTabCounts` - `true` pokazuje liczbę wierszy na każdej zakładce filtra (widok tabeli i drzewa); w tabeli liczby dochodzą po wierszach i uwzględniają rozwijane filtry, filtr i wyszukiwanie czytelnika. `hideEmptyTabs` - przy włączonych licznikach ukrywa zakładki z 0 wierszy (nigdy aktywnej ani Wszystkie). Używaj zamiast rzędu kafli `stat` liczących to samo co zakładki.
- `userDropdowns[].choices` - **lista wyboru (nazwane filtry)**: filtr rozwijany niezwiązany z polem, którego opcje to nazwane zestawy warunków, np. „W realizacji / Zrealizowane / Wszystko”. Każda opcja to `{id, label, icon?, filters}`, `filters` zapisane jak w zakładce filtra (`{logicalOperator, conditions}`); opcja bez warunków nie zawęża niczego. Domyślna: `defaultCondition: "choice"` + `defaultValue: "<id opcji>"`. Bez `fieldId`. Wybrana opcja łączy się przez AND z aktywną zakładką, jak każdy filtr rozwijany. Przykład jak wyżej (wymaga `userDropdownsEnabled: true`). Zmiana jednej opcji = cała lista `userDropdowns` z powrotem z poprawioną opcją; id opcji zostaw, na nie wskazuje zapamiętany wybór czytelnika.
- `cardActions` `{left, right, buttons}` - akcje przesunięcia i szybkie akcje, na widokach kart.
- `pdf.labels` - przycisk druku oferuje też arkusz etykiet: `enabled`, `codeFieldId` (kolumna do zakodowania), `kind` (`qr`, `code128`, `ean13`), `cols`, `wMm`, `hMm`, `showText`.
- Przyciski w liście rozwijanej: `buttons[].dropdown` i `group`. Układ (`buttonGroups`, `dropdowns`, `barOrder`) leży na sekcji albo widgecie rekordu, który ma ten pasek, nie na tabeli.

**Pozostałe typy widoków potrzebują swoich pól w `typeConfig`,** inaczej rysują tylko zachętę do konfiguracji: `timeline` `startFieldId`; `tree` `parentFieldId`; `scheduler` `resourceFieldId` i `startFieldId`; `matrix` `rowFieldId` i `colFieldId`; `route` `locationFieldId`; `record_detail` `recordSource` (i `pinnedRowId` przy `pinned`) oraz `recordLayoutId`. `prodtree` (drzewo realizacji BOM) `parentFieldId` i `operations` (każda `{fieldId, statusFieldId}` w kolejności wykonywania; `doneValue` np. `Gotowe`); z `projectFieldId` i `defaultView: "work"` to lista pracy By operation dla wszystkich projektów, `workOperation` = operacja wybrana na starcie. jeden pasek zakładek operacji stoi nad każdym widokiem; `counters` = `[{key, on, label?, icon?}]` = druga linia zakładek w kolejności wyświetlania (`start` `waiting` `done` `pct` `inOrder` `check`; własna etykieta / ikona lucide opcjonalnie), `allTabLabel` = nazwa pierwszej zakładki, `tilesHideZero` ukrywa zakładki skończonych operacji (`countersPlace` / `tilesSort` nie są już czytane); `opMarker` `icon` (domyślnie) | `color` | `iconColor`, a `operations[].icon` to nazwa ikony lucide. `skipRowsWhere` (drzewo filtra: pasujące wiersze nie niosą operacji, np. normalia; zespół, którego własny wiersz pasuje, to wyszarzona karta z tekstem `skipLabel`, domyślnie "Not applicable"; `skipMode: "hide"` nie rysuje karty i podnosi jego dzieci poziom wyżej, domyślnie `grey`), `orderDoneStates` / `orderIgnoreStates` (wartości statusu zamówienia: operacja zamówienia zrobiona / nieliczona); widok Simple `simpleRows` `group` (domyślnie) | `elements`, tekst linii grupy `groupText` (`{name}` `{count}` `{elements}`), `elementWord` / `elementsWord`, `groupIcon`. Samodzielne widgety `tree`, `scheduler`, `matrix` i `map` mają własne dokumenty z resztą tych kluczy.

**Przykład** - patrz wyżej (zamówienia jako tablica z listą obok, zmyślone identyfikatory).

**Przykład - lista dokumentów tylko do odczytu na karcie rekordu** - patrz wyżej (widok `v_docs`): każda kolumna ma `"locked": true`, pliki wpisuje automat.

**Pułapki.**
- Widok Table pokazuje kolumny z `typeConfig.colOrder`/`columns`; bez nich pokazuje każde pole,
  łącznie z automatycznymi linkami zwrotnymi. Zawsze wypisz kolumny.
- Kolumna tylko do odczytu = `locked: true`. Klucza `editable` nie ma; zapisanie go jest odrzucane.
- „Open record details” jest domyślnie **wyłączone** w widoku Table, a włączone w pozostałych.
- Zmiana tabeli istniejącego widgetu czyści wszystkie ustawienia zależne od pól we wszystkich widokach.
