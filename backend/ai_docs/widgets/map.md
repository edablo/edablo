---
resource: edablo://docs/widgets/map
title: Widget - Route map
version: 1.5
date: 2026-10-31
---

## English

**What it is.** Records of one table as **pins on a map**, from a Location field, and a planned
**driving run** through them: from a start, through the stops in the best order, to an end
(back to the start, another address, or open). The run can be fastest or shortest.

**Use it when** places matter: "today's deliveries on a map with the route", "where are our
customers", "plan the technician's day", "a map of the projects we are building".

**What it needs.** A table with a **Location** field - a text field with Location turned on in
its field settings. A plain text column full of addresses is **refused** by the proposal check;
if that is what the table has, propose `field_meta.save` `{"location": true}` on it first (its own
proposal), then the page. Also a pin label field and usually a filter (today's deliveries, one
route, projects in production) - a map of every record ever is rarely what anyone wants.
Optional: a manual order field (a number), so a dispatcher can fix the order.

**Shape.** `config`: `tableId`, `locationFieldId` (the Location field), `labelFieldId` (empty =
the primary field), `start` (a location as JSON text WITH coordinates, e.g.
`"{\"address\": \"Testowo\", \"lat\": 52.35, \"lng\": 14.56}"` - an address alone is not looked up:
the map then shows no start and no run, and the proposal check refuses it; get the coordinates
with the `edablo_location` tool, never guess them), `endMode` (`same` | `custom` | `open`; `end` only with `custom`),
`strategy` (`time` | `distance`), `orderFieldId`, `clusterFrom`, `filters`, user filter tabs and
dropdowns. **Pin colour** comes from `colorRules`: `backgroundField` / `leftBorderField` take the
colours of a select field's options (e.g. pin colour = project type). With ONE channel set a pin has that colour. With BOTH set, the pin is filled from
`backgroundField` and outlined from `leftBorderField` (e.g. fill = project type, outline = status), and
the map shows a legend for both. Use only `backgroundField` for a single-colour pin.

**Pins only or a route.** `routeMode`: `route` (default) draws the driving run; `points` shows ONLY
the pins, fitted into view - no start, no order, no route line, no numbers, and `start`/`endMode`/
`strategy`/`orderFieldId` are ignored. Pick `points` for "where are our customers", "a map of the
projects we are building", "where did we install" (places to LOOK at); pick `route` for deliveries,
a technician's day, anything somebody DRIVES in order.

**Never write** `plan` - the run the planner settled on is saved by the map itself.

**Pitfalls.** Addresses that cannot be found produce no pin; tell the person to check them
rather than assuming the map is broken.

## Polski

**Co to jest.** Rekordy jednej tabeli jako **pinezki na mapie** z pola Lokalizacja i zaplanowany
**przejazd** przez nie: ze startu, przez przystanki w najlepszej kolejności, do końca (powrót do
startu, inny adres albo otwarty). Przejazd może być najszybszy albo najkrótszy.

**Użyj, gdy** liczą się miejsca: „dzisiejsze dostawy na mapie z trasą”, „gdzie są nasi
klienci”, „zaplanuj dzień technika”, „mapa projektów w realizacji”.

**Czego wymaga.** Tabeli z polem **Lokalizacja** - polem tekstowym z włączoną Lokalizacją w
ustawieniach pola. Zwykła kolumna tekstowa z adresami jest **odrzucana** przez kontrolę
propozycji; gdy tabela ma tylko taką, najpierw zaproponuj na niej `field_meta.save`
`{"location": true}` (osobna propozycja), potem stronę. Do tego pola etykiety pinezki i zwykle
filtra (dzisiejsze dostawy, jedna trasa, projekty w produkcji) - mapa wszystkich rekordów w
historii rzadko jest tym, czego ktoś chce. Opcjonalnie pola ręcznej kolejności (liczba), żeby
dyspozytor mógł ją poprawić.

**Kształt.** `config`: `tableId`, `locationFieldId` (pole Lokalizacja), `labelFieldId` (puste =
pole główne), `start` (lokalizacja jako tekst JSON ZE współrzędnymi, np.
`"{\"address\": \"Testowo\", \"lat\": 52.35, \"lng\": 14.56}"` - sam adres nie jest wyszukiwany: mapa
nie ma wtedy startu ani trasy, a kontrola propozycji go odrzuca; współrzędne weź narzędziem
`edablo_location`, nigdy ich nie zgaduj), `endMode` (`same` | `custom` | `open`; `end` tylko przy `custom`), `strategy`
(`time` | `distance`), `orderFieldId`, `clusterFrom`, `filters`, zakładki i listy filtrów
czytelnika. **Kolor pinezki** bierze się z `colorRules`: `backgroundField` / `leftBorderField`
biorą kolory opcji pola wyboru (np. kolor pinezki = typ projektu). Przy ustawionym JEDNYM kanale pinezka ma ten kolor. Przy OBU wypełnienie bierze się z
`backgroundField`, a obwódka z `leftBorderField` (np. wypełnienie = typ projektu, obwódka = status),
a mapa pokazuje legendę obu. Pinezkę jednokolorową rób samym `backgroundField`.

**Same pinezki czy trasa.** `routeMode`: `route` (domyślnie) rysuje przejazd; `points` pokazuje
TYLKO pinezki dopasowane do widoku - bez startu, kolejności, linii trasy i numerów, a `start`/
`endMode`/`strategy`/`orderFieldId` są ignorowane. `points` wybierz dla „gdzie są nasi klienci”,
„mapa projektów w realizacji”, „gdzie zamontowaliśmy” (miejsca do OBEJRZENIA); `route` dla dostaw,
dnia technika, wszystkiego, co ktoś PRZEJEŻDŻA po kolei.

**Nigdy nie pisz** `plan` - ustaloną trasę zapisuje sama mapa.

**Pułapki.** Adres, którego nie da się znaleźć, nie daje pinezki; powiedz, żeby go sprawdzić,
zamiast zakładać, że mapa nie działa.
