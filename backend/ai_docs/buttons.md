---
resource: edablo://docs/buttons
title: Action buttons and dropdown menus in a section header
version: 1.0
date: 2026-11-22
---

## English

**Where buttons live.** A section header (on a page: `page.section.save`; on a record card:
`record_layout.section.save` or `record_layout.save`) carries `header.buttons` - one flat list.
Every button has its own `buttonId`, `label`, `icon`, `color`, `action`, `confirm`, `roles`,
`ownerOnly` and `visibility`.

**A menu of actions is a dropdown, not a special button.** There is no `kind: "menu"` and no
`menu: [...]` on a button - a proposal carrying them is refused. To show one button that opens a
list ("Generate document" -> several documents), use the dropdown layout that sits on the
header next to `buttons`:

1. `header.dropdowns`: `[{ "id": "dd_docs", "label": "Generate document", "icon": "FilePlus2" }]`
   - the trigger of the menu (its text and icon).
2. Every row of the menu is an ordinary button in `header.buttons` with `"dropdown": "dd_docs"`
   and `"visibility": "dropdown"`. Each row keeps its OWN action, confirmation and roles.
3. `header.barOrder` (optional): left-to-right order of the bar, `"d:dd_docs"` for the menu and
   `"b:<buttonId>"` for a button on the bar. Missing entries follow in list order.

A row behaves exactly like a button on the bar: it asks first when `confirm.required` is true,
an n8n action is called with the record's row id, an HTTP 422 answer from the automation is
shown to the person as a message, success marks the button done. `roles` and `ownerOnly` are
checked **per row**; a row the person may not press is not listed, and a menu with no row left
is not shown at all. To hide one row keep it in the list with `"visibility": "hidden"`.
Several dropdowns can stand on one bar; `group` on a row (plus `dropdowns[].groups`) adds a
heading inside the menu.

### Example - "Generate document" on a record card section

```json
"header": {
  "title": "Machine passport",
  "dropdowns": [{ "id": "dd_docs", "label": "Generate document", "icon": "FilePlus2" }],
  "barOrder": ["d:dd_docs", "b:btn_check_docs"],
  "buttons": [
    { "buttonId": "btn_doc_ready", "label": "Readiness for installation", "icon": "FileCheck",
      "dropdown": "dd_docs", "visibility": "dropdown",
      "action": { "kind": "n8n", "url": "https://n8n.example.com/webhook/readiness-generate",
                  "method": "POST", "awaitResult": true },
      "confirm": { "required": true, "message": "Generate the readiness document?" } },
    { "buttonId": "btn_doc_ce", "label": "Declaration of conformity", "icon": "BadgeCheck",
      "dropdown": "dd_docs", "visibility": "dropdown", "roles": ["office"],
      "action": { "kind": "n8n", "url": "https://n8n.example.com/webhook/ce-generate",
                  "method": "POST", "awaitResult": true } },
    { "buttonId": "btn_check_docs", "label": "Check documents", "icon": "ListChecks",
      "action": { "kind": "n8n", "url": "https://n8n.example.com/webhook/docs-check",
                  "method": "POST", "awaitResult": true } }
  ]
}
```

Moving existing buttons into a menu: keep their `buttonId`, add `dropdown` + `visibility`, and add
the dropdown to `dropdowns` - nothing else about the button changes. In the designer the same
thing is **Buttons -> Add dropdown**, then **Place** on each button.

## Polski

**Gdzie są przyciski.** Nagłówek sekcji (na stronie: `page.section.save`; na karcie rekordu:
`record_layout.section.save` albo `record_layout.save`) ma `header.buttons` - jedną płaską listę.
Każdy przycisk ma własne `buttonId`, `label`, `icon`, `color`, `action`, `confirm`, `roles`,
`ownerOnly` i `visibility`.

**Menu akcji to lista rozwijana, a nie specjalny przycisk.** Nie ma `kind: "menu"` ani
`menu: [...]` na przycisku - propozycja z nimi jest odrzucana. Żeby pokazać jeden przycisk, który
rozwija listę („Generuj dokument” -> kilka dokumentów), użyj układu menu, który leży na nagłówku
obok `buttons`:

1. `header.dropdowns`: `[{ "id": "dd_docs", "label": "Generuj dokument", "icon": "FilePlus2" }]`
   - przycisk otwierający menu (tekst i ikona).
2. Każda pozycja menu to zwykły przycisk w `header.buttons` z `"dropdown": "dd_docs"` i
   `"visibility": "dropdown"`. Każda pozycja ma WŁASNĄ akcję, potwierdzenie i role.
3. `header.barOrder` (opcjonalnie): kolejność paska od lewej, `"d:dd_docs"` dla menu i
   `"b:<buttonId>"` dla przycisku na pasku. Brakujące pozycje idą za nimi w kolejności listy.

Pozycja działa dokładnie jak przycisk na pasku: pyta najpierw, gdy `confirm.required` jest true,
akcja n8n jest wywoływana z id wiersza rekordu, odpowiedź HTTP 422 z automatyzacji pokazuje się
osobie jako komunikat, sukces oznacza przycisk jako wykonany. `roles` i `ownerOnly` są sprawdzane
**dla każdej pozycji osobno**; pozycji, której osoba nie może nacisnąć, nie ma na liście, a menu
bez żadnej pozycji w ogóle się nie pokazuje. Żeby ukryć jedną pozycję, zostaw ją na liście z
`"visibility": "hidden"`. Na jednym pasku może stać kilka menu; `group` na pozycji (oraz
`dropdowns[].groups`) dodaje nagłówek wewnątrz menu.

### Przykład - „Generuj dokument” w sekcji karty rekordu

```json
"header": {
  "title": "Paszport maszyny",
  "dropdowns": [{ "id": "dd_docs", "label": "Generuj dokument", "icon": "FilePlus2" }],
  "barOrder": ["d:dd_docs", "b:btn_check_docs"],
  "buttons": [
    { "buttonId": "btn_doc_ready", "label": "Gotowość do instalacji", "icon": "FileCheck",
      "dropdown": "dd_docs", "visibility": "dropdown",
      "action": { "kind": "n8n", "url": "https://n8n.example.com/webhook/readiness-generate",
                  "method": "POST", "awaitResult": true },
      "confirm": { "required": true, "message": "Wygenerować dokument gotowości?" } },
    { "buttonId": "btn_doc_ce", "label": "Deklaracja zgodności", "icon": "BadgeCheck",
      "dropdown": "dd_docs", "visibility": "dropdown", "roles": ["office"],
      "action": { "kind": "n8n", "url": "https://n8n.example.com/webhook/ce-generate",
                  "method": "POST", "awaitResult": true } },
    { "buttonId": "btn_check_docs", "label": "Sprawdź dokumenty", "icon": "ListChecks",
      "action": { "kind": "n8n", "url": "https://n8n.example.com/webhook/docs-check",
                  "method": "POST", "awaitResult": true } }
  ]
}
```

Przeniesienie istniejących przycisków do menu: zachowaj ich `buttonId`, dopisz `dropdown` +
`visibility` i dodaj menu do `dropdowns` - nic więcej w przycisku się nie zmienia. W projektancie
to samo robi **Buttons -> Add dropdown**, a potem **Place** na każdym przycisku.
