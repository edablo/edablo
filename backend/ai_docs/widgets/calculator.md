---
resource: edablo://docs/widgets/calculator
title: Widget - Calculator (what-if)
version: 1.1
date: 2026-10-31
---

## English

**What it is.** Inputs the viewer types or picks, and results computed by formulas. **Nothing is
saved** and no table is read.

**Use it when** someone needs a quick answer on the spot: "margin calculator", "price with
discount and VAT", "monthly instalment".

**Do not use it** when the result should be stored on a record - that is a formula field in a table.

**Shape.** `config.inputs`: `[{key, label, kind: "number" | "select", default, min, max, step,
options}]`; `config.outputs`: `[{key, label, formula, suffix, decimals}]`. A formula reads inputs
with `field('<key>')`, e.g. `round(field('net') * (1 + field('vat') / 100), 2)`.

**Example** (no ids needed):
```json
{"id": "w_price", "type": "calculator", "x": 0, "y": 0, "w": 8, "h": 22,
 "config": {"title": "Price with VAT",
   "inputs": [{"key": "net", "label": "Net price", "kind": "number", "default": 100},
              {"key": "vat", "label": "VAT %", "kind": "number", "default": 23}],
   "outputs": [{"key": "gross", "label": "Gross price",
                "formula": "round(field('net') * (1 + field('vat') / 100), 2)", "decimals": 2}]}}
```

**Checked when proposed.** Every formula is run through the same evaluator the widget uses, in order: a syntax error, a name that is neither an input nor an EARLIER result, and an unsupported function are refused with the reason. Keys must be unique across inputs and outputs.

## Polski

**Co to jest.** Pola, które oglądający wpisuje albo wybiera, i wyniki liczone formułami. **Nic
się nie zapisuje** i żadna tabela nie jest czytana.

**Użyj, gdy** ktoś potrzebuje szybkiej odpowiedzi na miejscu: „kalkulator marży”, „cena z rabatem
i VAT”, „rata miesięczna”.

**Nie używaj**, gdy wynik ma zostać zapisany w rekordzie - to pole formuły w tabeli.

**Kształt.** `config.inputs`: `[{key, label, kind: "number" | "select", default, min, max, step,
options}]`; `config.outputs`: `[{key, label, formula, suffix, decimals}]`. Formuła czyta pola
wejściowe przez `field('<key>')`, np. `round(field('net') * (1 + field('vat') / 100), 2)`.

**Przykład** - patrz wyżej (cena brutto z ceny netto i stawki VAT).

**Sprawdzane przy propozycji.** Każda formuła przechodzi przez ten sam ewaluator, którego używa widget, po kolei: błąd składni, nazwa, która nie jest ani wejściem, ani WCZEŚNIEJSZYM wynikiem, i nieobsługiwana funkcja są odrzucane z powodem. Klucze muszą być unikalne wśród wejść i wyników.
