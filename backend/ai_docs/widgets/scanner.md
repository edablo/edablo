---
resource: edablo://docs/widgets/scanner
title: Widget - Scanner (barcode / QR)
version: 1.1
date: 2026-10-31
---

## English

**What it is.** A code from the phone camera or a USB scanner finds the record that carries it;
when exactly one matches, it shows the record's card or opens it. Optionally, when nothing
matches, it offers to **add a row** with that code.

**Use it when** physical things carry codes: "scan a part to find it", "scan the box to book it in".

**What it needs.** A table and the **field holding the code** (text); a label field for the result.

**Shape.** `config`: `tableId`, `codeFieldId`, `labelFieldId`, `onHit` (`card` | `open`),
`allowAppend` (true/false), `startOnLoad`.

**Pitfalls.** Codes must be stored exactly as printed (leading zeros!) - suggest a text field,
never a number field, for codes.

**Checked when proposed.** The code field must be text or a number (a date or a select is refused).

## Polski

**Co to jest.** Kod z aparatu telefonu albo skanera USB znajduje rekord, który go nosi; gdy
pasuje dokładnie jeden, pokazuje jego kartę albo ją otwiera. Opcjonalnie, gdy nic nie pasuje,
proponuje **dodanie wiersza** z tym kodem.

**Użyj, gdy** fizyczne rzeczy mają kody: „zeskanuj część, żeby ją znaleźć”, „zeskanuj karton,
żeby go przyjąć”.

**Czego wymaga.** Tabeli i **pola z kodem** (tekst); pola etykiety dla wyniku.

**Kształt.** `config`: `tableId`, `codeFieldId`, `labelFieldId`, `onHit` (`card` | `open`),
`allowAppend` (true/false), `startOnLoad`.

**Pułapki.** Kody muszą być zapisane dokładnie tak, jak wydrukowane (zera na początku!) -
proponuj pole tekstowe, nigdy liczbowe.

**Sprawdzane przy propozycji.** Pole kodu musi być tekstem albo liczbą (data albo wybór są odrzucane).
