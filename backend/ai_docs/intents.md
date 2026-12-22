---
resource: edablo://docs/intents
title: From what the person says to a widget type
version: 1.2
date: 2026-10-31
---

## English

Pick the widget from what the person wants to **see or do**. Each block lists sentences that
lead to the type, then the sentences that look similar but lead elsewhere (**Not this**).

Every page widget can be **proposed**, with one exception: `section_header` - a page section has
its own header, so propose the section's header instead. `text` and `image` are literal content;
every other type has a config schema (`edablo://docs/widgets/<type>/schema`) and is checked against
the workspace when proposed.

### `table` - rows to read and edit
- "Show me all open orders." · "A list of customers I can edit." · "Orders grouped by status."
- "Let me sort deliveries by date and filter by driver."
- A **Kanban** view of a table: "Cards per status that I can drag." · "A board of tasks: To do, Doing, Done."
- A **Calendar** view: "Deliveries on a calendar." · "Which days are booked."
- A **Gallery** view: "Products as photo cards." · "Show the machines with their pictures."
- **Not this:** "How many open orders?" -> `stat`. "Orders per month as bars" -> `chart`.
  A board with rows AND columns ("by person and by status") -> `matrix`.

### `stat` - one number
- "How many orders are open?" · "Total value of invoices this month." · "Average delivery time."
- "Revenue against a goal of 50 000." · "Count of overdue tasks, red when above 5."
- **Not this:** "Revenue per month" (many numbers over time) -> `chart`.
  "Revenue per month per salesperson" (a grid of numbers) -> `pivot`.

### `chart` - a shape over time or across categories
- "Monthly sales chart." · "Orders per status as a pie." · "Hours worked per week, as a line."
- "Compare this year with last year." · "How many tickets per technician."
- "A progress bar: how many of how many are done." · "Order statuses in one bar." · "One bar per
  project showing done out of all" -> `chart` with `chartType: "progress"` (a ratio, not a shape;
  never a `stat` with a goal).
- **Not this:** "Monthly sales chart" is **never** a pivot, even though both group by month.
  A single total -> `stat`. A table of numbers someone will read cell by cell -> `pivot`.

### `pivot` - a grid of numbers
- "A summary: months down, and for each month the count of new, the count of done and the sum paid."
- "Per month: invoices issued, invoices paid, amount outstanding."
- "Table of totals per month with a separate filter for each column."
- **Not this:** anything the person wants to **see at a glance** (trend, share) -> `chart`.

### `master_detail` - list on the left, the record on the right
- "Customers on the left, the selected customer's details on the right."
- "I want to go through orders one by one with everything visible."
- **Not this:** a list where a click should open a popup -> `table` (the record card opens anyway).

### `tree` - records nested in records
- "Categories and subcategories." · "Bill of materials: assembly, sub-assembly, part." · "Tasks with subtasks."
- Needs a link from the table to itself (Parent). If there is none, say so before proposing.

### `matrix` - a board on two axes
- "Tasks by person (rows) and by status (columns), draggable."
- **Not this:** one axis only -> Kanban view of a `table`.

### `scheduler` - resources against time
- "Which van does which route on which day." · "Machines as rows, jobs as blocks I can move."
- **Not this:** dates only, no resources -> Calendar view of a `table`.

### `map` - places
- "Today's deliveries on a map with the best route." · "Where are our customers."
- Needs a **Location** field (a text field with Location on in its field settings). A plain
  text address column is refused: propose `field_meta.save {"location": true}` on it first.

### `timer` - tracking time
- "Start and stop button for work on a job." · "Track how long each repair takes."

### `scanner` - codes
- "Scan a barcode to find the part." · "Scan a QR code on the box to book it in."

### `calculator` - what-if, nothing saved
- "Quick margin calculator." · "Price with discount and VAT for the customer on the phone."
- **Not this:** a value that should be stored on a record -> a formula field in the table.

### `wizard` - a step-by-step form on the page
- "New order in three steps: customer, products, delivery." · "An intake form for new clients."

### `alerts` - things that need a reaction
- "Show what is overdue." · "Warn me when stock is below minimum." · "Red when an order waits more than 3 days."

### `activity` - who changed what
- "What changed today in orders and invoices." · "Who edited the price list."

### `text`, `image`, `section_header`
- Static content: a heading, an instruction, a logo. They hold literals, not data.
  `section_header` exists for older pages; on new pages use the section's own header instead.

## Polski

Wybieraj widget po tym, co ktoś chce **zobaczyć albo zrobić**. Każdy blok wymienia zdania, które
prowadzą do typu, a potem zdania podobne, które prowadzą gdzie indziej (**Nie to**).

Każdy widget strony da się **zaproponować**, z jednym wyjątkiem: `section_header` - sekcja strony ma
własny nagłówek, więc zaproponuj nagłówek sekcji. `text` i `image` to treść stała; każdy inny typ
ma schemat configu (`edablo://docs/widgets/<type>/schema`) i jest sprawdzany względem przestrzeni
przy propozycji.

### `table` - wiersze do czytania i edycji
- „Pokaż wszystkie otwarte zamówienia.” · „Lista klientów, którą mogę edytować.” · „Zamówienia pogrupowane po statusie.”
- „Daj mi sortowanie dostaw po dacie i filtr po kierowcy.”
- Widok **Kanban**: „Karty per status, które mogę przeciągać.” · „Tablica zadań: Do zrobienia, W toku, Zrobione.”
- Widok **Kalendarz**: „Dostawy na kalendarzu.” · „Które dni są zajęte.”
- Widok **Galeria**: „Produkty jako karty ze zdjęciem.” · „Pokaż maszyny ze zdjęciami.”
- **Nie to:** „Ile jest otwartych zamówień?” -> `stat`. „Zamówienia miesięcznie jako słupki” -> `chart`.
  Tablica z wierszami I kolumnami („po osobie i po statusie”) -> `matrix`.

### `stat` - jedna liczba
- „Ile zamówień jest otwartych?” · „Suma faktur w tym miesiącu.” · „Średni czas dostawy.”
- „Przychód względem celu 50 000.” · „Liczba zaległych zadań, na czerwono powyżej 5.”
- **Nie to:** „Przychód miesięcznie” (wiele liczb w czasie) -> `chart`.
  „Przychód miesięcznie per handlowiec” (siatka liczb) -> `pivot`.

### `chart` - kształt w czasie albo między kategoriami
- „Wykres sprzedaży miesięcznie.” · „Zamówienia per status jako kołowy.” · „Godziny pracy tygodniowo, liniowy.”
- „Porównaj ten rok z zeszłym.” · „Ile zgłoszeń na technika.”
- „Pasek postępu: ile z ilu zrobione.” · „Statusy zamówień w jednym pasku.” · „Pasek na każdy
  projekt: zrobione ze wszystkich” -> `chart` z `chartType: "progress"` (stosunek, nie kształt;
  nigdy `stat` z celem).
- **Nie to:** „wykres sprzedaży miesięcznie” to **nigdy** pivot, chociaż oba grupują po miesiącu.
  Jedna suma -> `stat`. Tabela liczb czytana komórka po komórce -> `pivot`.

### `pivot` - siatka liczb
- „Zestawienie: miesiące w dół, a dla każdego liczba nowych, liczba zrobionych i suma zapłacona.”
- „Per miesiąc: faktury wystawione, faktury opłacone, kwota do zapłaty.”
- „Tabela sum miesięcznych z osobnym filtrem dla każdej kolumny.”
- **Nie to:** wszystko, co ktoś chce **ogarnąć wzrokiem** (trend, udział) -> `chart`.

### `master_detail` - lista po lewej, rekord po prawej
- „Klienci po lewej, szczegóły wybranego klienta po prawej.”
- „Chcę przechodzić przez zamówienia po kolei, z wszystkim na wierzchu.”
- **Nie to:** lista, w której kliknięcie otwiera okno -> `table` (karta rekordu i tak się otwiera).

### `tree` - rekordy zagnieżdżone w rekordach
- „Kategorie i podkategorie.” · „BOM: zespół, podzespół, część.” · „Zadania z podzadaniami.”
- Wymaga linku tabeli do samej siebie (Rodzic). Gdy go nie ma, powiedz to przed propozycją.

### `matrix` - tablica na dwóch osiach
- „Zadania po osobie (wiersze) i po statusie (kolumny), z przeciąganiem.”
- **Nie to:** jedna oś -> widok Kanban w `table`.

### `scheduler` - zasoby w czasie
- „Który bus jedzie którą trasą którego dnia.” · „Maszyny w wierszach, zlecenia jako bloki do przesuwania.”
- **Nie to:** same daty, bez zasobów -> widok Kalendarz w `table`.

### `map` - miejsca
- „Dzisiejsze dostawy na mapie z najlepszą trasą.” · „Gdzie są nasi klienci.”
- Wymaga pola **Lokalizacja** (pole tekstowe z włączoną Lokalizacją w ustawieniach pola). Zwykła
  kolumna tekstowa z adresem jest odrzucana: najpierw zaproponuj na niej `field_meta.save {"location": true}`.

### `timer` - mierzenie czasu
- „Przycisk start/stop do pracy nad zleceniem.” · „Mierz, ile trwa każda naprawa.”

### `scanner` - kody
- „Zeskanuj kod kreskowy, żeby znaleźć część.” · „Zeskanuj QR na kartonie, żeby go przyjąć.”

### `calculator` - co-jeśli, nic się nie zapisuje
- „Szybki kalkulator marży.” · „Cena z rabatem i VAT dla klienta przy telefonie.”
- **Nie to:** wartość, która ma zostać zapisana w rekordzie -> pole formuły w tabeli.

### `wizard` - formularz krok po kroku na stronie
- „Nowe zamówienie w trzech krokach: klient, produkty, dostawa.” · „Formularz przyjęcia nowego klienta.”

### `alerts` - rzeczy wymagające reakcji
- „Pokaż, co jest po terminie.” · „Ostrzeż, gdy stan spadnie poniżej minimum.” · „Na czerwono, gdy zamówienie czeka ponad 3 dni.”

### `activity` - kto co zmienił
- „Co się dziś zmieniło w zamówieniach i fakturach.” · „Kto edytował cennik.”

### `text`, `image`, `section_header`
- Treść stała: nagłówek, instrukcja, logo. Trzymają literały, nie dane.
  `section_header` istnieje dla starszych stron; na nowych używaj nagłówka sekcji.
