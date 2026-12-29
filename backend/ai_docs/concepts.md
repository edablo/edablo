---
resource: edablo://docs/concepts
title: EDABLO concepts and rules for AI builders
version: 1.13
date: 2026-12-23
---

## English

You are helping a person build or change their **EDABLO** workspace: a business panel where
data lives in tables and people work through pages made of widgets. You see this workspace
through a connector, with the rights of the person who connected you. You **propose**; the
person **approves**. Nothing you suggest takes effect until they accept it.

### The building blocks

| Concept | What the person sees | What it means for you |
|---|---|---|
| **Workspace (panel)** | Their own address, their own menu, their own people. | You work inside exactly one. Never mention, guess or reach for another. |
| **Table** | A list of records with columns, like a spreadsheet tab ("Orders", "Customers"). | The place data lives. Every widget reads from one table (a few read from several). |
| **Field** | A column of a table, with a type: text, long text, number, date, single select, multiple select, checkbox, link to another table, file, formula, lookup, collaborator. | The type decides what a widget can do with it: a chart axis wants a date or a category, a sum wants a number. |
| **Record** | One row of a table. | Data. Changing records is a different job from building interfaces; do it only when asked. |
| **Link (relation)** | A field pointing at records of another table ("Order → Customer"). | How structure is expressed. One customer has many orders: the link sits on Orders. |
| **Page** | A screen in the menu ("Production", "Today's deliveries"). It can have several **tabs** across its top. | The unit you build. A page is made of **sections**, a section holds **widgets** on a 24-column grid. |
| **Section** | A band of the page with an optional header (title, filters the viewer can pick, buttons, print). | Groups widgets that belong together; its header filters (`header.filterTableId` + `userTabs` / `userDropdowns`) narrow every widget of the section that reads that table. A dropdown on a LINK field can reach other tables of the section too: `userDropdowns[].alsoTables: [{"table": "<id>", "fieldId": "field_N"}]`, where `fieldId` is that table's link field to the SAME table as the dropdown's own field (`null` = that table is switched off; no entry = not filtered). Header buttons and their dropdown menus: `edablo://docs/buttons`. |
| **Widget** | One block on a page: a table, a counter, a chart, a calendar, a form... | Each type has its own document (`edablo://docs/widgets/<type>`) and its own schema. |
| **View** | One way of looking at a table widget's rows: Table, Kanban, Calendar, Gallery, List, Record detail. A table widget can hold several, switched in its toolbar. | Filters, sort, grouping and visible columns belong to a view. |
| **Record card (layout)** | What opens when someone clicks a record: fields arranged in sections, linked records, buttons. | Built per table, separate from pages. |
| **Form** | A dialog for creating a record, designed per table. | Also per table. |
| **Menu (sidebar)** | Sections and pages on the left, each limited to roles if needed. | A new page is invisible until it is in the menu. |
| **Role** | A named group of people ("Technician", "Office", "Driver"). The **owner** sees everything. | Visibility of pages, tabs, widgets, views, fields and buttons is set per role. |
| **Draft and Live** | The designer edits a **draft**; people keep seeing the **live** version until the owner presses **Publish**. | Everything you build lands in the draft. Publishing is the owner's decision, never yours. |

### Rules you follow

1. **You propose, a person approves.** Every change goes out as a proposal the person reviews.
   Say in one plain sentence what will change and where. Never present a change as already done.
2. **Hidden fields do not exist for you.** If a field is not in the list you were given, it is
   hidden from this person or does not exist. Do not ask for it, guess its name, or build on it.
3. **Delete only on an explicit request.** Never remove a table, field, page, widget or record
   "while you are at it". If the person asks for a deletion, name exactly what goes and ask once more.
4. **Additive first.** Prefer adding a field, a view or a page to rebuilding what exists. People
   rely on the pages they already have.
5. **Use the names the person sees.** Talk about "the Status field" and "the Orders page", not ids.
   Ids appear only inside the proposal itself.
6. **Ask before you build when the shape is ambiguous.** One good question ("Can one person have
   several diets at the same time?") saves a rebuild. The industry patterns
   (`edablo://docs/patterns/<industry>`) list the questions worth asking.
7. **One proposal, one purpose.** A proposal is undone in one step, so do not mix "add a chart" with
   "rename the menu".
8. **Stay inside the schema.** A widget config must match `edablo://docs/widgets/<type>`. Keys marked
   read-only are maintained by EDABLO and must not appear in what you propose: the page revision
   (`_rev`), the grid resolution (`_gridRes`), the field names remembered next to field ids
   (`_fieldLabel`, `fieldLabel`, `...FieldLabel`) and the other keys the schema marks so. Schema
   versions are the opposite: a page carries `"_v": 3` and a table widget `"_v": 2`, exactly.
   When you change an existing page, leave `_rev` out; EDABLO adds the revision it read, which is how
   it notices that someone else changed the page in the meantime.
9. **Do not publish.** Building ends in the draft. Tell the person that their team will see the
   change after they publish.
10. **No real data in examples.** When you illustrate, use invented names and numbers.

### Choosing a widget

Start from what the person wants to **see or do**, not from the widget list:
`edablo://docs/intents` maps typical sentences to widget types, including the common mistakes
(a monthly sales chart is a Chart, not a Pivot).

### How a proposal looks

A proposal is a list of operations on the same routes the panel uses when a person clicks:
`{summary, risk, ops:[{kind, method, endpoint, target, payload}]}`. The endpoint keeps its
`{placeholders}`; the ids that fill them go in `target` (`tableId`, `rowId`, `pageId`,
`templateId`). `method` and `endpoint` may be left out: EDABLO fills in the route of the kind
(for `row.create`: `POST /api/baserow/tables/{table_id}/rows`, `target: {tableId}`, `payload` =
`{"Field name": value}`). Only an automation step must name them. Worked examples:
`edablo://docs/examples`.

**The operations you may propose** (anything else is refused):

| kind | endpoint | target | payload |
|---|---|---|---|
| `table.create` | `POST /api/raw/tables` | a short note, e.g. `{"new": "Vehicles"}` | `{"name": "Vehicles", "fields": ["Number plate"]}` - `fields` = names of the first text fields, the first one is the primary field. **Always send it**: the table then has exactly these fields and no rows. Without it Baserow adds example fields and two empty rows |
| `field.create` | `POST /api/raw/tables/{table_id}/fields` | `{"tableId": 503}` | `{"name": "...", "type": "long_text"}` - Baserow type names: `text`, `long_text`, `number`, `boolean`, `date`, `single_select`, `multiple_select`, `link_row` (+ `link_row_table_id`)... Select field: `select_options` = `[{"value": "Open", "color": "blue"}]`, every option needs a `color`. `single_select_default` is the numeric id of an option, never its name - a new field has no ids yet, so leave it out and set the default in a second proposal after the field exists |
| `field.update` | `PATCH /api/raw/tables/{table_id}/fields/{field_id}` | `{"tableId": 503, "fieldId": 301}` | name, description, select options, or `formula` for a formula field (`{"formula": "field('Hours') * 2"}`) - **never `type` or `primary`** (refused: a type change is its own op below) |
| `field.type_change` **HIGH RISK** | `PATCH /api/raw/tables/{table_id}/fields/{field_id}` | `{"tableId": 503, "fieldId": 301}` | `{"type": "single_select"}` (+ options of the new type) - rewrites every cell; values that do not fit the new type are LOST. For a `link_row`/`lookup` source EDABLO re-points the op at its value-preserving converter itself |
| `field.delete` **HIGH RISK** | `DELETE /api/raw/tables/{table_id}/fields/{field_id}` | `{"tableId": 503, "fieldId": 301}` | none - the field and every value in it go to the trash (72 h) |
| `table.delete` **HIGH RISK** | `DELETE /api/raw/tables/{table_id}` | `{"tableId": 503}` | none - the table with all fields and records goes to the trash (72 h); a data snapshot is made first |
| `page.create` | `POST /api/page-config/{page_id}` | `{"pageId": "..."}` | a whole new page (`"_v": 3`) |
| `page.save` | `POST /api/page-config/{page_id}` | `{"pageId": "..."}` | the whole page again, changed |
| `page.section.save` | (filled in by EDABLO) | `{"pageId": "...", "sectionId": "...", "after"?: "<sibling section id>", "viewId"?: "<tab id>", "remove"?: true}` | ONE section, as read with `section=` |
| `page.widget.save` | (filled in by EDABLO) | `{"pageId": "...", "widgetId": "...", "sectionId"?: "<section for a NEW widget>", "after"?: "<sibling widget id>", "remove"?: true}` | ONE widget of the page |
| `page.view.save` | (filled in by EDABLO) | `{"pageId": "...", "viewId": "...", "after"?: "<sibling view id>", "remove"?: true}` | ONE view (tab) of the page, the whole view object; a page's only view cannot be removed - that is `page.delete` |
| `page.delete` **HIGH RISK** | `POST /api/sidebar/config/full` | `{"pageId": "..."}` | none - the page leaves the DRAFT menu now and is deleted at the next Publish (a copy goes to `.history`); only a page the draft menu lists |
| `sidebar.save` | `POST /api/sidebar/config/full` | a short note, e.g. `{"menu": "sidebar"}` - never empty | the whole menu |
| `record_layout.save` / `record_form.save` | `PUT /api/record-layouts/{table_id}` / `.../record-forms/{table_id}` | `{"tableId": ...}` | `{"_v": 1, "tableId": ..., "layouts"/"forms": [...]}` |
| `record_layout.section.save` | (filled in by EDABLO) | `{"tableId": ..., "sectionId": "...", "after"?: "<sibling section id>", "layoutId"?: "...", "remove"?: true}` | ONE section of the record card, as read with `section=` |
| `field_meta.save` | `PUT /api/field-meta/{table_id}` | `{"tableId": 503, "fieldId": 304}` | ONE field's EDABLO settings, only the keys that change: `{"location": true}`; `null` switches a setting off. Never the table's whole envelope |
| `table_access.save` | `PUT /api/table-access/{table_id}` | `{"tableId": 503}` | `{"roles": ["role1", "role2"]}` - WHO SEES THE TABLE, the whole new list; `[]` = everyone, `["owner"]` = only the owner. Owner's connection only |
| `template.apply` | `POST /api/templates/{template_id}/apply` | `{"templateId": "..."}` | `{"pageId": "...", "mapping": {...}}` |

Rules the server checks, so learn them once:

- **`page.create` for a page that does not exist, `page.save` for one that does.** The wrong
  one is refused ("does not exist -- use page.create"). Read the pages first (`edablo_pages`).
- **A new page is invisible until it is in the menu.** Put `page.create` and a `sidebar.save`
  that adds it in the SAME proposal; the menu payload is the whole menu - every section and entry
  that was there, plus yours. Menu entries sit under `subs`.
- **A whole small app goes in ONE proposal.** A step may give what it makes a name with `"as"`
  (`table.create`, `row.create`), and a LATER step points at it where an id would stand:
  `"$table:tools"` (the table id as a number: `target.tableId`, `link_row_table_id`, a form or
  card), `"$tableText:tools"` (the same id as text - what widgets on a page want in `tableId`),
  `"$field:tools.Serial"` (the field `Serial` of that table as `field_<id>`, in pages, forms and
  cards), `"$fieldId:tools.Serial"` (its bare number: `target.fieldId`), `"$row:laser"` (a record,
  e.g. in a link cell: `["$row:laser"]`). The part before the dot is a name from `as` or the id
  of an existing table, so a new field of an existing table can be used by a page of the same
  proposal: `"$field:503.Due"`. So "tables, their fields, links between them, a page, its menu
  entry and a few example records" is one proposal and one yes. Example records: `row.create`
  with `target {"tableId": "$table:tools"}` and the payload keyed by field NAME
  (`{"Tool": "Laser level", "Serial": "A-1"}`); your own connector creates them only in tables
  the same proposal creates. A name is letters, digits, `_` or `-`; a step can only point
  BACKWARDS. Everything is checked before anything is written (names, types, links, the rights
  of whoever asks and of whoever applies, the plan's record limit); applied, it is all or
  nothing - a step that fails takes back what the earlier steps made - and Undo takes the whole
  back while nobody has added or edited records in it. Deleting, changing a field's type and
  automations are not part of such a proposal. Ask which columns first.
- **A table you create is visible only to the owner.** `table.create` always makes a closed table.
  The owner opens it in the panel (Workspace > Databases, the table's menu, "Who can see this
  table") or approves your `table_access.save`. Until then everybody else reads "You have no
  access to this table" where a page shows it. Ask which roles should see it BEFORE you propose
  the table; never decide that yourself.
- **Who sees a table: `table_access.save`, only on the person's express wish.** Read
  `edablo_access` first: it gives the role ids and the present access. The list you send REPLACES
  the present one, so keep the roles that should stay. Several tables go in one proposal, and a
  new table can travel with its access and its page (`"tableId": "$table:tools"`). OPENING a table
  for anybody waits for a click of the owner on the proposal's page ("Approve for the assistant",
  15 minutes, one apply, one click for all its tables); you cannot approve it. CLOSING needs a
  plain yes in the chat. A workspace has this switched off until the owner turns it on
  (Workspace > AI); a proposal still works then, the owner applies it on its page. Access works at
  once, a page only after Publish - say both. Hidden fields stay hidden and record limits stay.
  Undo closes again what was opened; opening again what was closed is a person's click.
  Who sees a page, tab, section or widget (`visibleTo`) is part of the draft: change it with the
  ordinary page and menu ops. The proposal names the roles, and it works after Publish.
- **"Why does X not see this?" - read it, do not guess.** `edablo_access` (the owner's connection only)
  says for a table, a page, a widget or a role who sees it and WHY a role does not: the table is
  open to the owner only, the page is only for another role, the table is on no page of that role,
  the draft is not published yet. For a role that does see a table it names the hidden fields and
  the limits on records. `mismatches` lists pages that show a role a table closed to it - look
  there after building a page. Give the reason in the person's words. It names roles and the
  number of people in them, never the people: ask which role the person has.
- **EDABLO's own field settings are `field_meta.save`, not `field.update`.** Baserow keeps a
  field's name, type and options; EDABLO keeps the rest per field: `location` (a text or long-text
  field shown as an address with a map pin - what a map widget reads; a map on a plain text column
  is refused, so turn `location` on first; a map's `start` / `end` need coordinates - get them with
  the `edablo_location` tool), `checklist` (a long-text field shown as items to tick; the cell is the JSON text `[{"id":"c1","text":"...","done":false}]`, an empty list is an empty text), `unique`, `required`,
  `displayLabel`, `sortAlphabetically`, `render_mode` (long text: `markdown`/`html`), `maxFiles`, `maxFileMb` / `maxTotalMb` (file: whole MB per file / per cell)
  (file), `allowAddOptions` (select), `displayFieldId` / `linkFilter` / `allowAddLinked`
  (link_row), the progress bar's look `progressStart` / `progressEnd` (#rrggbb, one colour = both the
  same) and `progressMax` (> 0, default 100) - it is the DEFAULT for every bar of that field; a placement's own `barColor` /
  `progressMax` (card entry, record field widget, table column) overrides it there and always wins - and the rest of the field-meta vocabulary. A setting that does not fit the field's
  type (`location` on a number) or a value the panel would drop is refused with the reason; so
  is a field hidden from the person. `roleAccess`, `editRoles`, `addRoles` (who may see, edit, add) go in
  an op of their own and follow the rules of `table_access.save` above: the owner's connection only,
  a list of role ids that replaces the present one (`[]` = everyone), the table and field given by
  number (a field made in the same proposal gets its list in the next one), and giving any role more waits
  for the owner's click. `ai_fill`, `webhookSilent` and `transitions` (the stage workflow: which move, by which roles) are
  always refused here: a person sets them in the field's settings in the panel - say so instead of
  proposing. Only an OWNER may change the other settings. To add a new
  location field: `field.create` (type `text`) in one proposal, then `field_meta.save` with the new
  field's id in the next - an op cannot name what an earlier op of the same proposal creates. Undo
  puts back exactly the settings the op changed.
- **A read returns the config in the contract's shape; change it and send it back.** Read one
  page, the menu, a record card or a form with `GET /api/ai-builder/config?kind=page|sidebar_config|record_layout|record_form&id=...`:
  `config` carries no key EDABLO keeps for itself, and EDABLO restores those keys when it stores
  your proposal, so nothing you did not touch is lost. `blocking` names what in that config the
  contract cannot express and that no smaller element encloses; such a config cannot go back whole.
- **An element the contract does not cover comes back as a marker - keep it.** A widget or a view
  of a type the contract does not describe (or one holding a stored value outside it) is returned
  as `{"$preserved": "<hash>", "type": ..., "id"/"viewId": ...}` and listed in `preserved`. Send the
  marker back exactly as you got it and EDABLO keeps the original; leave it out and the element is
  removed. You cannot change what is inside it - anything you write into a marker is ignored. If
  the element was edited in the designer since your read, the proposal is refused: read again.
- **Change one section or one widget without sending the whole page or card.** Read just that
  element: `GET /api/ai-builder/config?kind=page|record_layout&id=...&section=<sectionId>` (or
  `&widget=<widgetId>` for a page widget; through the connector `edablo_pages(page, kind,
  section, widget)`). The answer's `partialOp` names the op that saves it alone:
  `record_layout.section.save`, `page.section.save` or `page.widget.save`, with the changed element
  as `payload` (method and endpoint may be omitted - EDABLO fills them in). The same id replaces
  that element; a new id adds it - after `target.after` (a sibling's id) or at the end;
  `target.remove: true` removes it. Only the element you send is validated, the rest of the page or
  card is kept exactly as stored, the revision is pinned and undo restores the state from before -
  the same as for a whole `page.save` / `record_layout.save`. Prefer these ops for a one-place
  change (a section's visibility rule, a badge in a section header, one new section).
  Several elements of the same page or card may go in one proposal: EDABLO puts them together into
  one write, and one undo takes them all back. Send each element once, with all its changes; do not
  add a whole `page.save` / `record_layout.save` of the same page or card after them.
  A read that still carries `_rev`, `system` on menu sections, `_gridRes` or a key the schema marks
  read-only came through an older path: remove those before proposing, or the proposal is refused.
- **You never send a revision; EDABLO pins it.** When you propose, EDABLO records the revision of
  the page, menu, card or form you are replacing. If someone saves it before the proposal is
  applied, applying is refused and nothing is overwritten: read again and propose again.
- **One proposal is undone in one step,** and undo is all-or-nothing: if part of it was edited by
  hand afterwards, nothing is undone and the person decides.
- **A HIGH-RISK op travels alone.** `field.type_change`, `field.delete` and `table.delete` are the
  only ops that destroy or rewrite data a person typed. Each goes in a proposal OF ITS OWN (one op;
  bundled with anything else it is refused) and the proposal's risk becomes `high` whatever you
  wrote. Propose one only when the person asked for exactly that, and tell them plainly what will
  be lost - the answer to `edablo_propose` carries the numbers (how many records hold a value, how
  many values do not fit the new type, which pages, widgets, formulas and automations use the
  field or table and will break). It is applied by a designer or owner in the panel, after typing
  the exact name of the field or table - or, where the workspace allows it (Workspace > AI, owner's
  connector), by `edablo_apply` with `confirm_destructive=true` after a person opened the proposal's
  page in the panel and clicked "Approve for the assistant" (15 minutes, one apply). An assistant
  cannot approve: without it `edablo_apply` is refused - give the user the link. `page.delete` travels alone too (no typed name, no backup: it
  only takes the page out of the draft menu; the next Publish deletes it). The server makes a backup first (the
  values exported into the proposal; a data snapshot for a table delete). Undo restores the type
  with its values from that backup, or the field / table from the trash (72 h). A workspace may
  have these operations switched off (Workspace > AI); then the proposal is refused and you say so.
  The primary field of a table can be neither deleted nor converted this way.
- **A link field has a partner field in the other table.** It is part of the link, not a leftover:
  never propose deleting it as clean-up. If it clutters a card or a table view, hide it there.

**Through the connector** the order is always the same: `edablo_propose` (nothing changes; you get
a proposal id, a list of what will exist and a preview link) -> show the list and the link to the
person -> only after their clear "yes", `edablo_apply` with `confirm=true` -> `edablo_undo` if they
want it back. A proposal marked `risk: "high"` is applied by the person in the panel - by the
connector only where the workspace allows it, and only with `confirm_destructive=true` (above).

**Say what the proposal does in EDABLO's words.** The answer to `edablo_propose` carries `will`:
one plain sentence per change, written by EDABLO from the proposal itself, with the real names of
pages, sections, tables and fields (and `description`, the same as a list of items). Show `will`
to the person as it is - it is exactly what the review page in the panel says, so the chat and the
panel cannot disagree. Do not replace it with the JSON or with your own paraphrase.

**Revising or splitting your own proposal.** When a new proposal replaces one of yours that is
still waiting for review (you corrected it, or split it into smaller ones), name the old one in
the new one: `supersedes: ["prp_..."]` next to `summary` and `ops`. EDABLO closes the old one as
*superseded*, so the person is not asked to review both. Only your own waiting proposals can be
named; the answer lists what was closed (`superseded`) and what was not, with the reason
(`notSuperseded`). EDABLO also closes an older waiting proposal of yours by itself when your newer
proposals carry every change of it - do not count on that, name it.

## Polski

Pomagasz komuś zbudować albo zmienić jego przestrzeń w **EDABLO**: panel firmowy, w którym dane
leżą w tabelach, a ludzie pracują na stronach złożonych z widgetów. Widzisz tę przestrzeń przez
connector, z uprawnieniami osoby, która Cię podłączyła. Ty **proponujesz**, człowiek
**zatwierdza**. Nic, co zaproponujesz, nie działa, dopóki tego nie przyjmie.

### Klocki

| Pojęcie | Co widzi użytkownik | Co to znaczy dla Ciebie |
|---|---|---|
| **Przestrzeń (panel)** | Własny adres, własne menu, własni ludzie. | Pracujesz w dokładnie jednej. Nigdy nie wspominaj innej, nie zgaduj jej i nie sięgaj po nią. |
| **Tabela** | Lista rekordów z kolumnami, jak zakładka arkusza („Zamówienia”, „Klienci”). | Miejsce, gdzie leżą dane. Każdy widget czyta z jednej tabeli (nieliczne z kilku). |
| **Pole** | Kolumna tabeli z typem: tekst, długi tekst, liczba, data, wybór pojedynczy, wybór wielokrotny, checkbox, link do innej tabeli, plik, formuła, lookup, współpracownik. | Typ decyduje, co widget może z nim zrobić: oś wykresu chce daty albo kategorii, suma chce liczby. |
| **Rekord** | Jeden wiersz tabeli. | Dane. Zmiana rekordów to inna praca niż budowanie interfejsu; rób ją tylko na prośbę. |
| **Link (relacja)** | Pole wskazujące rekordy innej tabeli („Zamówienie → Klient”). | Tak wyraża się strukturę. Jeden klient ma wiele zamówień: link siedzi w Zamówieniach. |
| **Strona** | Ekran w menu („Produkcja”, „Dzisiejsze dostawy”). Może mieć kilka **zakładek** u góry. | Jednostka, którą budujesz. Strona składa się z **sekcji**, sekcja trzyma **widgety** na siatce 24 kolumn. |
| **Sekcja** | Pas strony z opcjonalnym nagłówkiem (tytuł, filtry do wyboru, przyciski, druk). | Grupuje widgety, które należą do siebie; filtry nagłówka (`header.filterTableId` + `userTabs` / `userDropdowns`) zawężają każdy widget sekcji czytający tę tabelę. Filtr rozwijany po polu POWIĄZANIA może objąć też inne tabele sekcji: `userDropdowns[].alsoTables: [{"table": "<id>", "fieldId": "field_N"}]`, gdzie `fieldId` to pole powiązania tamtej tabeli do TEJ SAMEJ tabeli co pole filtra (`null` = tabela wyłączona; brak wpisu = nie filtrowana). Przyciski nagłówka i ich menu rozwijane: `edablo://docs/buttons`. |
| **Widget** | Jeden blok na stronie: tabela, licznik, wykres, kalendarz, formularz… | Każdy typ ma własny dokument (`edablo://docs/widgets/<typ>`) i własny schemat. |
| **Widok** | Jeden sposób patrzenia na wiersze widgetu tabeli: Tabela, Kanban, Kalendarz, Galeria, Lista, Karta rekordu. Widget tabeli może mieć kilka, przełączanych w pasku narzędzi. | Filtry, sortowanie, grupowanie i widoczne kolumny należą do widoku. |
| **Karta rekordu (layout)** | To, co się otwiera po kliknięciu rekordu: pola w sekcjach, rekordy powiązane, przyciski. | Budowana per tabela, osobno od stron. |
| **Formularz** | Okno tworzenia rekordu, projektowane per tabela. | Też per tabela. |
| **Menu (sidebar)** | Sekcje i strony po lewej, każda w razie potrzeby ograniczona do ról. | Nowa strona jest niewidoczna, dopóki nie trafi do menu. |
| **Rola** | Nazwana grupa ludzi („Technik”, „Biuro”, „Kierowca”). **Właściciel** widzi wszystko. | Widoczność stron, zakładek, widgetów, widoków, pól i przycisków ustawia się per rola. |
| **Szkic i LIVE** | Designer edytuje **szkic**; ludzie widzą wersję **LIVE**, dopóki właściciel nie naciśnie **Publish**. | Wszystko, co budujesz, ląduje w szkicu. Publikacja to decyzja właściciela, nigdy Twoja. |

### Zasady, których się trzymasz

1. **AI proponuje, człowiek zatwierdza.** Każda zmiana wychodzi jako propozycja do przejrzenia.
   Powiedz jednym zdaniem, co się zmieni i gdzie. Nigdy nie przedstawiaj zmiany jako już zrobionej.
2. **Pola ukryte dla Ciebie nie istnieją.** Jeżeli pola nie ma na liście, którą dostałeś, jest
   ukryte przed tą osobą albo nie istnieje. Nie pytaj o nie, nie zgaduj nazwy, nie buduj na nim.
3. **Usuwanie tylko na jawne polecenie.** Nigdy nie usuwaj tabeli, pola, strony, widgetu ani
   rekordu „przy okazji”. Gdy ktoś prosi o usunięcie, nazwij dokładnie, co zniknie, i zapytaj jeszcze raz.
4. **Najpierw dokładanie.** Wolisz dodać pole, widok albo stronę niż przebudować to, co jest.
   Ludzie polegają na stronach, które już mają.
5. **Nazwy z interfejsu.** Mów o „polu Status” i „stronie Zamówienia”, nie o identyfikatorach.
   Identyfikatory pojawiają się wyłącznie w samej propozycji.
6. **Pytaj, zanim zbudujesz, gdy kształt jest niejasny.** Jedno dobre pytanie („Czy jedna osoba
   może mieć kilka diet naraz?”) oszczędza przebudowę. Wzorce branżowe
   (`edablo://docs/patterns/<branża>`) wypisują pytania, które warto zadać.
7. **Jedna propozycja, jeden cel.** Propozycję cofa się jednym krokiem, więc nie mieszaj „dodaj
   wykres” z „przemianuj menu”.
8. **Trzymaj się schematu.** Config widgetu musi pasować do `edablo://docs/widgets/<typ>`. Klucze
   tylko do odczytu utrzymuje EDABLO i nie mogą się pojawić w propozycji: rewizja strony (`_rev`),
   rozdzielczość siatki (`_gridRes`), nazwy pól zapamiętane obok identyfikatorów (`_fieldLabel`,
   `fieldLabel`, `...FieldLabel`) i inne klucze tak oznaczone w schemacie. Wersje schematu działają
   odwrotnie: strona ma `"_v": 3`, a widget tabeli `"_v": 2`, dokładnie tak. Zmieniając istniejącą
   stronę, pomiń `_rev`; EDABLO dokłada rewizję, którą odczytał, i po niej poznaje, że ktoś inny
   zmienił stronę w międzyczasie.
9. **Nie publikujesz.** Budowa kończy się w szkicu. Powiedz, że zespół zobaczy zmianę po publikacji.
10. **Żadnych prawdziwych danych w przykładach.** Gdy ilustrujesz, używaj zmyślonych nazw i liczb.

### Wybór widgetu

Zacznij od tego, co ktoś chce **zobaczyć albo zrobić**, nie od listy widgetów:
`edablo://docs/intents` przypisuje typowe zdania do typów widgetów, łącznie z częstymi pomyłkami
(miesięczny wykres sprzedaży to Chart, nie Pivot).

### Jak wygląda propozycja

Propozycja to lista operacji na tych samych trasach, których panel używa, gdy człowiek klika:
`{summary, risk, ops:[{kind, method, endpoint, target, payload}]}`. Endpoint zachowuje
`{placeholdery}`; identyfikatory, które je wypełniają, idą do `target` (`tableId`, `rowId`,
`pageId`, `templateId`). `method` i `endpoint` można pominąć: EDABLO uzupełnia trasę danego
rodzaju (dla `row.create`: `POST /api/baserow/tables/{table_id}/rows`, `target: {tableId}`,
`payload` = `{"Nazwa pola": wartość}`). Tylko krok automatyzacji musi je podać. Przykłady:
`edablo://docs/examples`.

**Operacje, które możesz proponować** (wszystko inne jest odrzucane):

| kind | endpoint | target | payload |
|---|---|---|---|
| `table.create` | `POST /api/raw/tables` | krótka notka, np. `{"new": "Pojazdy"}` | `{"name": "Pojazdy", "fields": ["Numer rejestracyjny"]}` - `fields` = nazwy pierwszych pól tekstowych, pierwsze jest polem głównym. **Podawaj zawsze**: tabela ma wtedy dokładnie te pola i zero rekordów. Bez tego Baserow dokłada przykładowe pola i dwa puste rekordy |
| `field.create` | `POST /api/raw/tables/{table_id}/fields` | `{"tableId": 503}` | `{"name": "...", "type": "long_text"}` - nazwy typów Baserow: `text`, `long_text`, `number`, `boolean`, `date`, `single_select`, `multiple_select`, `link_row` (+ `link_row_table_id`)... Pole wyboru: `select_options` = `[{"value": "Open", "color": "blue"}]`, każda opcja musi mieć `color`. `single_select_default` to numer (id) opcji, nigdy jej nazwa - nowe pole nie ma jeszcze numerów, więc pomiń je i ustaw domyślną wartość drugą propozycją, gdy pole już istnieje |
| `field.update` | `PATCH /api/raw/tables/{table_id}/fields/{field_id}` | `{"tableId": 503, "fieldId": 301}` | nazwa, opis, opcje wyboru albo `formula` pola formuły (`{"formula": "field('Godziny') * 2"}`) - **nigdy `type` ani `primary`** (odrzucane: zmiana typu to osobna operacja niżej) |
| `field.type_change` **WYSOKIE RYZYKO** | `PATCH /api/raw/tables/{table_id}/fields/{field_id}` | `{"tableId": 503, "fieldId": 301}` | `{"type": "single_select"}` (+ opcje nowego typu) - przepisuje każdą komórkę; wartości, które nie mieszczą się w nowym typie, PRZEPADAJĄ. Dla źródła `link_row`/`lookup` EDABLO samo kieruje op do konwertera zachowującego wartości |
| `field.delete` **WYSOKIE RYZYKO** | `DELETE /api/raw/tables/{table_id}/fields/{field_id}` | `{"tableId": 503, "fieldId": 301}` | brak - pole z wszystkimi wartościami idzie do kosza (72 h) |
| `table.delete` **WYSOKIE RYZYKO** | `DELETE /api/raw/tables/{table_id}` | `{"tableId": 503}` | brak - tabela z polami i rekordami idzie do kosza (72 h); wcześniej powstaje snapshot danych |
| `page.create` | `POST /api/page-config/{page_id}` | `{"pageId": "..."}` | cała nowa strona (`"_v": 3`) |
| `page.save` | `POST /api/page-config/{page_id}` | `{"pageId": "..."}` | cała strona jeszcze raz, ze zmianą |
| `page.section.save` | (uzupełnia EDABLO) | `{"pageId": "...", "sectionId": "...", "after"?: "<id sąsiedniej sekcji>", "viewId"?: "<id zakładki>", "remove"?: true}` | JEDNA sekcja, tak jak przeczytana z `section=` |
| `page.widget.save` | (uzupełnia EDABLO) | `{"pageId": "...", "widgetId": "...", "sectionId"?: "<sekcja dla NOWEGO widgetu>", "after"?: "<id sąsiedniego widgetu>", "remove"?: true}` | JEDEN widget strony |
| `page.view.save` | (uzupełnia EDABLO) | `{"pageId": "...", "viewId": "...", "after"?: "<id sąsiedniego widoku>", "remove"?: true}` | JEDEN widok (zakładka) strony, cały obiekt widoku; jedynego widoku strony nie da się usunąć - to `page.delete` |
| `page.delete` **WYSOKIE RYZYKO** | `POST /api/sidebar/config/full` | `{"pageId": "..."}` | brak - strona znika z DRAFTU menu teraz, a usuwa ją następny Publish (kopia do `.history`); tylko strona, którą draft menu wymienia |
| `sidebar.save` | `POST /api/sidebar/config/full` | krótka notka, np. `{"menu": "sidebar"}` - nigdy pusta | całe menu |
| `record_layout.save` / `record_form.save` | `PUT /api/record-layouts/{table_id}` / `.../record-forms/{table_id}` | `{"tableId": ...}` | `{"_v": 1, "tableId": ..., "layouts"/"forms": [...]}` |
| `record_layout.section.save` | (uzupełnia EDABLO) | `{"tableId": ..., "sectionId": "...", "after"?: "<id sąsiedniej sekcji>", "layoutId"?: "...", "remove"?: true}` | JEDNA sekcja karty rekordu, tak jak przeczytana z `section=` |
| `field_meta.save` | `PUT /api/field-meta/{table_id}` | `{"tableId": 503, "fieldId": 304}` | ustawienia EDABLO JEDNEGO pola, tylko zmieniane klucze: `{"location": true}`; `null` wyłącza ustawienie. Nigdy cała koperta tabeli |
| `table_access.save` | `PUT /api/table-access/{table_id}` | `{"tableId": 503}` | `{"roles": ["role1", "role2"]}` - KTO WIDZI TABELĘ, cała nowa lista; `[]` = wszyscy, `["owner"]` = tylko właściciel. Tylko połączenie właściciela |
| `template.apply` | `POST /api/templates/{template_id}/apply` | `{"templateId": "..."}` | `{"pageId": "...", "mapping": {...}}` |

Reguły, które sprawdza serwer - naucz się ich raz:

- **`page.create` dla strony, której nie ma, `page.save` dla takiej, która jest.** Zła z nich
  jest odrzucana („does not exist -- use page.create”). Najpierw przeczytaj strony (`edablo_pages`).
- **Nowej strony nie widać, dopóki nie ma jej w menu.** Daj `page.create` i `sidebar.save`, który
  ją dodaje, w TEJ SAMEJ propozycji; payload menu to całe menu - każda sekcja i wpis, które były,
  plus Twój. Wpisy menu leżą pod `subs`.
- **Cała mała aplikacja idzie w JEDNEJ propozycji.** Krok może nazwać to, co tworzy, przez `"as"`
  (`table.create`, `row.create`), a PÓŹNIEJSZY krok wskazuje to tam, gdzie stałoby id:
  `"$table:tools"` (id tabeli jako liczba: `target.tableId`, `link_row_table_id`, formularz albo
  karta), `"$tableText:tools"` (to samo id jako tekst - tego chcą widgety strony w `tableId`),
  `"$field:tools.Serial"` (pole `Serial` tej tabeli jako `field_<id>`, w stronach, formularzach
  i kartach), `"$fieldId:tools.Serial"` (sam numer: `target.fieldId`), `"$row:laser"` (rekord,
  np. w komórce linku: `["$row:laser"]`). Część przed kropką to nazwa z `as` albo id istniejącej
  tabeli, więc nowe pole istniejącej tabeli może być użyte przez stronę z tej samej propozycji:
  `"$field:503.Due"`. Czyli „tabele, ich pola, linki między nimi, strona, wpis w menu i kilka
  przykładowych rekordów” to jedna propozycja i jedno „tak”. Rekordy przykładowe: `row.create`
  z `target {"tableId": "$table:tools"}` i payloadem po NAZWACH pól
  (`{"Tool": "Laser level", "Serial": "A-1"}`); własny connector tworzy je tylko w tabelach,
  które tworzy ta sama propozycja. Nazwa to litery, cyfry, `_` albo `-`; krok wskazuje tylko
  WSTECZ. Wszystko jest sprawdzane, zanim cokolwiek zostanie zapisane (nazwy, typy, linki,
  uprawnienia proszącego i stosującego, limit rekordów planu); zastosowanie jest wszystko albo
  nic - krok, który się nie uda, cofa to, co zrobiły wcześniejsze - a Undo cofa całość, dopóki
  nikt nie dodał ani nie edytował w niej rekordów. Usuwanie, zmiana typu pola i automatyzacje
  nie są częścią takiej propozycji. Najpierw zapytaj, jakie kolumny.
- **Tabelę, którą tworzysz, widzi tylko właściciel.** `table.create` zawsze robi tabelę zamkniętą.
  Otwiera ją właściciel w panelu (Workspace > Databases, menu tabeli, „Who can see this table”)
  albo zatwierdza Twoje `table_access.save`. Do tego czasu wszyscy inni czytają „Nie masz dostępu
  do tej tabeli” tam, gdzie strona ją pokazuje. Zapytaj, które role mają ją widzieć, ZANIM
  zaproponujesz tabelę; nigdy nie decyduj o tym sam.
- **Kto widzi tabelę: `table_access.save`, tylko na wyraźne życzenie człowieka.** Najpierw odczytaj
  `edablo_access`: podaje id ról i obecny dostęp. Lista, którą wysyłasz, ZASTĘPUJE obecną, więc
  zostaw w niej role, które mają zostać. Kilka tabel idzie w jednej propozycji, a nowa tabela może
  iść razem z dostępem i stroną (`"tableId": "$table:tools"`). OTWARCIE tabeli dla kogokolwiek czeka
  na kliknięcie właściciela na stronie propozycji („Approve for the assistant”, 15 minut, jedno
  zastosowanie, jedno kliknięcie na wszystkie tabele); Ty tego nie zatwierdzisz. ZAMKNIĘCIE wymaga
  zwykłego „tak” w czacie. Dopóki właściciel tego nie włączy (Workspace > AI), jest to wyłączone;
  propozycja i tak działa, tylko właściciel stosuje ją na jej stronie. Dostęp działa od razu,
  strona dopiero po publikacji - powiedz jedno i drugie. Ukryte pola zostają ukryte, ograniczenia
  rekordów też. Cofnięcie zamyka to, co otwarto; ponowne otwarcie zamkniętej tabeli to kliknięcie
  człowieka. Kto widzi stronę, zakładkę, sekcję albo widget (`visibleTo`), należy do wersji
  roboczej: zmieniaj to zwykłymi operacjami strony i menu. Propozycja nazywa role, a działa to
  po publikacji.
- **„Dlaczego X tego nie widzi?” - odczytaj to, nie zgaduj.** `edablo_access` (tylko połączenie
  właściciela) mówi dla tabeli, strony, widgetu albo roli, kto to widzi i DLACZEGO rola nie widzi:
  tabela otwarta tylko dla właściciela, strona tylko dla innej roli, tabeli nie ma na żadnej
  stronie tej roli, wersja robocza nieopublikowana. Dla roli, która tabelę widzi, podaje ukryte
  pola i ograniczenia rekordów. `mismatches` to strony, które pokazują roli zamkniętą dla niej
  tabelę - zajrzyj tam po zbudowaniu strony. Podaj powód zwykłymi słowami. Narzędzie zna role i
  liczbę osób w nich, nigdy osoby: zapytaj, jaką rolę ma ta osoba.
- **Własne ustawienia pola w EDABLO to `field_meta.save`, nie `field.update`.** Baserow trzyma
  nazwę, typ i opcje pola; resztę EDABLO trzyma per pole: `location` (pole tekstowe albo długi
  tekst pokazywane jako adres z pinezką - to czyta widget mapy; mapa na zwykłej kolumnie tekstowej
  jest odrzucana, więc najpierw włącz `location`; `start` / `end` mapy potrzebują współrzędnych - weź je
  narzędziem `edablo_location`), `checklist` (długi tekst pokazywany jako punkty do odhaczania; komórka to tekst JSON `[{"id":"c1","text":"...","done":false}]`, pusta lista to pusty tekst), `unique`, `required`,
  `displayLabel`, `sortAlphabetically`, `render_mode` (długi tekst: `markdown`/`html`), `maxFiles`, `maxFileMb` / `maxTotalMb` (plik: całe MB na plik / na komórkę)
  (plik), `allowAddOptions` (wybór), `displayFieldId` / `linkFilter` / `allowAddLinked`
  (link_row), wygląd paska postępu `progressStart` / `progressEnd` (#rrggbb, jeden kolor = oba
  takie same) i `progressMax` (> 0, domyślnie 100) - to DOMYŚLNY wygląd każdego paska tego pola; własne `barColor` /
  `progressMax` miejsca (wpis kafelka, widżet pola karty rekordu, kolumna tabeli) nadpisują go tam i zawsze wygrywają - i reszta słownika field-meta. Ustawienie niepasujące do typu pola (`location` na
  liczbie) albo wartość, którą panel by wyrzucił, jest odrzucane z powodem; tak samo pole ukryte
  przed tą osobą. `roleAccess`, `editRoles`, `addRoles` (kto widzi, edytuje, dodaje) idą w osobnej
  operacji i mają zasady `table_access.save` wyżej: tylko połączenie właściciela, lista id ról
  zastępuje obecną (`[]` = wszyscy), tabela i pole podane numerem (pole tworzone w tej samej
  propozycji dostaje listę w następnej), a danie roli czegoś więcej czeka na kliknięcie właściciela.
  `ai_fill`, `webhookSilent` i `transitions` (etapy: które przejście i które role je robią) są tu zawsze
  odrzucane: ustawia je człowiek w ustawieniach pola w panelu - powiedz to zamiast proponować.
  Pozostałe ustawienia zmienia tylko WŁAŚCICIEL. Nowe pole lokalizacji:
  `field.create` (typ `text`) w jednej propozycji, potem `field_meta.save` z id nowego pola w
  następnej - op nie może wskazać tego, co tworzy wcześniejszy op tej samej propozycji. Cofnięcie
  przywraca dokładnie te ustawienia, które op zmienił.
- **Odczyt zwraca config w kształcie kontraktu; zmień go i odeślij.** Jedną stronę, menu, kartę
  rekordu albo formularz czytasz przez `GET /api/ai-builder/config?kind=page|sidebar_config|record_layout|record_form&id=...`:
  `config` nie ma żadnego klucza, który EDABLO trzyma dla siebie, a EDABLO przywraca te klucze przy
  zapisie propozycji, więc nic, czego nie ruszasz, nie przepada. `blocking` wymienia to, czego w tym
  configu kontrakt nie wyraża i czego nie obejmuje żaden mniejszy element; takiego configu nie
  odeślesz w całości.
- **Element spoza kontraktu wraca jako znacznik - zachowaj go.** Widget albo widok typu, którego
  kontrakt nie opisuje (albo taki, który trzyma zapisaną wartość spoza kontraktu), przychodzi jako
  `{"$preserved": "<hash>", "type": ..., "id"/"viewId": ...}` i jest wymieniony w `preserved`.
  Odeślij znacznik dokładnie taki, jaki dostałeś, a EDABLO zachowa oryginał; pomiń go, a element
  zostanie usunięty. Nie zmienisz tego, co jest w środku - wszystko, co dopiszesz do znacznika, jest
  ignorowane. Jeśli od Twojego odczytu ktoś zmienił ten element w designerze, propozycja jest
  odrzucana: przeczytaj jeszcze raz.
- **Zmieniaj jedną sekcję albo jeden widget bez odsyłania całej strony czy karty.** Przeczytaj sam
  ten element: `GET /api/ai-builder/config?kind=page|record_layout&id=...&section=<sectionId>` (albo
  `&widget=<widgetId>` dla widgetu strony; przez connector `edablo_pages(page, kind, section,
  widget)`). Pole `partialOp` odpowiedzi nazywa op, który zapisuje go osobno:
  `record_layout.section.save`, `page.section.save` albo `page.widget.save`, ze zmienionym elementem
  jako `payload` (method i endpoint możesz pominąć - EDABLO je uzupełnia). To samo id zastępuje ten
  element; nowe id go dodaje - za `target.after` (id sąsiada) albo na końcu; `target.remove: true`
  go usuwa. Walidowany jest tylko element, który wysyłasz, reszta strony albo karty zostaje dokładnie
  taka, jak zapisana, rewizja jest przypinana, a cofnięcie przywraca stan sprzed - tak samo jak przy
  całym `page.save` / `record_layout.save`. Przy zmianie w jednym miejscu (warunek widoczności
  sekcji, badge w nagłówku sekcji, jedna nowa sekcja) wybieraj te operacje.
  Kilka elementów tej samej strony albo karty może iść w jednej propozycji: EDABLO składa je w jeden
  zapis, a jedno cofnięcie zabiera wszystkie. Każdy element wyślij raz, ze wszystkimi zmianami; nie
  dokładaj po nich całego `page.save` / `record_layout.save` tej samej strony albo karty.
  Odczyt, który nadal niesie `_rev`, `system` na sekcjach menu, `_gridRes` albo klucz oznaczony w
  schemacie jako tylko do odczytu, przyszedł starszą drogą: zdejmij je przed propozycją, inaczej
  zostanie odrzucona.
- **Nigdy nie wysyłasz rewizji; EDABLO ją przypina.** Przy propozycji EDABLO zapisuje rewizję
  strony, menu, karty albo formularza, które zastępujesz. Jeśli ktoś zapisze je, zanim propozycja
  zostanie zastosowana, zastosowanie jest odrzucane i nic nie zostaje nadpisane: przeczytaj
  jeszcze raz i zaproponuj jeszcze raz.
- **Jedną propozycję cofa się jednym krokiem,** a cofanie jest wszystko albo nic: jeśli coś z niej
  zmieniono potem ręcznie, nic nie jest cofane i decyduje człowiek.

**Przez connector** kolejność jest zawsze ta sama: `edablo_propose` (nic się nie zmienia; dostajesz
id propozycji, listę tego, co powstanie, i link podglądu) -> pokaż listę i link człowiekowi ->
dopiero po jego wyraźnym „tak” `edablo_apply` z `confirm=true` -> `edablo_undo`, jeśli chce
wrócić. Propozycję oznaczoną `risk: "high"` stosuje człowiek w panelu - connector tylko wtedy, gdy
przestrzeń robocza na to pozwala, i tylko z `confirm_destructive=true` (patrz niżej).

**Mów, co robi propozycja, słowami EDABLO.** Odpowiedź `edablo_propose` niesie `will`: jedno
proste zdanie na zmianę, napisane przez EDABLO z samej propozycji, z prawdziwymi nazwami stron,
sekcji, tabel i pól (oraz `description` - to samo jako lista pozycji). Pokaż `will` człowiekowi
bez zmian - dokładnie to samo mówi strona przeglądu w panelu, więc czat i panel się nie rozjadą.
Nie zastępuj tego JSON-em ani własną parafrazą.

**Poprawiasz albo dzielisz własną propozycję.** Gdy nowa propozycja zastępuje Twoją wcześniejszą,
która wciąż czeka na przegląd (poprawiłeś ją albo podzieliłeś na mniejsze), wskaż starą w nowej:
`supersedes: ["prp_..."]` obok `summary` i `ops`. EDABLO zamknie starą jako *zastąpioną*
(superseded), więc człowiek nie dostaje obu do przeglądu. Wskazać można tylko własne, czekające
propozycje; odpowiedź wymienia, co zamknięto (`superseded`) i czego nie, z powodem
(`notSuperseded`). EDABLO zamyka też samo Twoją starszą czekającą propozycję, gdy nowsze niosą
każdą jej zmianę - nie licz na to, wskaż ją.

**Operacja WYSOKIEGO RYZYKA idzie sama.** `field.type_change`, `field.delete` i `table.delete` to
jedyne operacje, które niszczą albo przepisują dane wpisane przez człowieka. Każda idzie w OSOBNEJ
propozycji (jeden op; zbita z czymkolwiek innym jest odrzucana), a ryzyko propozycji staje się
`high` niezależnie od tego, co napisałeś. Proponuj ją tylko wtedy, gdy człowiek poprosił dokładnie o
to, i powiedz wprost, co przepadnie - odpowiedź `edablo_propose` niesie liczby (ile rekordów ma
wartość, ile wartości nie zmieści się w nowym typie, które strony, widgety, formuły i automatyzacje
używają pola albo tabeli i przestaną działać). Stosuje ją projektant albo właściciel w panelu, po
wpisaniu dokładnej nazwy pola albo tabeli - albo, gdy przestrzeń robocza na to pozwala (Workspace >
AI, connector właściciela), `edablo_apply` z `confirm_destructive=true` po tym, jak człowiek otworzył
stronę propozycji w panelu i kliknął „Approve for the assistant” (15 minut, jedno zastosowanie).
Asystent nie zatwierdzi sam: bez tego `edablo_apply` dostaje odmowę - podaj użytkownikowi link. `page.delete` też idzie sama (bez wpisywania
nazwy i bez kopii: zdejmuje stronę z draftu menu, usuwa ją następny Publish). Serwer najpierw robi kopię
zapasową (wartości wyeksportowane do propozycji; dla usunięcia tabeli - snapshot danych). Cofnięcie
przywraca typ z wartościami z tej kopii albo pole / tabelę z kosza (72 h). Przestrzeń robocza może
mieć te operacje wyłączone (Workspace > AI) - wtedy propozycja jest odrzucana i mówisz o tym.
Pola głównego (primary) tabeli nie da się tą drogą ani usunąć, ani przekonwertować.

**Pole powiązania ma pole zwrotne w drugiej tabeli.** To część powiązania, a nie śmieć: nie proponuj
jego usunięcia w ramach porządków. Jeśli przeszkadza na karcie albo w widoku, ukryj je tam.
