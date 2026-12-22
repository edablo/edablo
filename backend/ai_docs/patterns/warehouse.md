---
resource: edablo://docs/patterns/warehouse
title: Industry pattern - warehouse, stock and bill of materials
version: 1.0
date: 2026-10-29
template: magazyn-stany
---

## English

### In plain words
A company keeps **items** (parts, materials, products) on shelves. Stock goes **in** (delivery
from a supplier) and **out** (used on a job, sold, built into a product). People want to know
what is in stock, where it lies, what is running low, and - for manufacturing - which parts a
product is made of (**bill of materials**, BOM) and what is missing to build N of it.

### Typical structure (tables and their key fields)
| Table | Key fields | Links |
|---|---|---|
| Items | Code, Name, Category (single select), Unit (single select: pcs, kg, m...), Quantity in stock (number), Minimum (number), Price, Location (text: shelf), Photo (file) | Supplier |
| Stock movements | Item line, Date, Direction (single select: In, Out), Quantity, Reason | Item, Order or Ticket |
| Suppliers | Name, Contact, Phone, Email, Lead time [days] | - |
| Products / assemblies | Name, Code | - |
| BOM lines | Position, Quantity per unit | Product (parent), Item (component) |

A BOM that nests (assembly - sub-assembly - part) is one table linked **to itself** (a Parent
field); the **Tree** widget shows it as a hierarchy.

### Pages that usually come first
1. **Stock** - number of items, total quantity, what is out of stock, a chart per category, the list.
   Ready template: **Warehouse stock** (`magazyn-stany`, apply with `template.apply`).
2. **Running low** - an `alerts` rule "quantity below minimum", a click opens the items.
3. **Goods in** - a `scanner` that finds an item by its barcode, and a form to book a delivery.
4. **BOM** - a `tree` of the product structure; a table of components with quantity per unit.

### Questions to ask before building
- Do you need the **history** of movements (who took what, when, for which job), or only the current quantity?
  History means a Stock movements table; the quantity is then a rollup, not typed by hand.
- Is stock kept in **one place** or in several warehouses / vans? (Several = a Location table.)
- Do items have **barcodes or QR codes** already? Should the panel print labels?
- Is there a minimum per item, and who must be told when it is reached?
- Do you build products from parts? How many levels does the bill of materials have?
- Are prices needed in the warehouse view, and who may see them?

## Polski

### Po ludzku
Firma trzyma **pozycje** (części, materiały, produkty) na półkach. Stan **wchodzi** (dostawa od
dostawcy) i **wychodzi** (zużyty na zleceniu, sprzedany, wbudowany w produkt). Ludzie chcą
wiedzieć, co jest na stanie, gdzie leży, czego zaczyna brakować i - w produkcji - z jakich
części składa się produkt (**BOM**, lista materiałowa) i czego brakuje, żeby zbudować N sztuk.

### Typowa struktura (tabele i kluczowe pola)
| Tabela | Kluczowe pola | Linki |
|---|---|---|
| Magazyn (pozycje) | Indeks, Nazwa, Kategoria (wybór), Jednostka (wybór: szt, kg, m…), Stan (liczba), Minimum (liczba), Cena, Lokalizacja (tekst: regał), Zdjęcie (plik) | Dostawca |
| Ruchy magazynowe | Pozycja ruchu, Data, Kierunek (wybór: Przyjęcie, Wydanie), Ilość, Powód | Pozycja, Zamówienie albo Zgłoszenie |
| Dostawcy | Nazwa, Kontakt, Telefon, Email, Czas dostawy [dni] | - |
| Produkty / zespoły | Nazwa, Indeks | - |
| Pozycje BOM | Pozycja, Ilość na sztukę | Produkt (rodzic), Pozycja magazynowa (składnik) |

BOM wielopoziomowy (zespół - podzespół - część) to jedna tabela połączona **sama ze sobą**
(pole Rodzic); widget **Tree** pokazuje ją jako hierarchię.

### Strony, od których zwykle się zaczyna
1. **Stany** - liczba pozycji, suma ilości, czego brak, wykres per kategoria, lista.
   Gotowy szablon: **Warehouse stock** (`magazyn-stany`, przez `template.apply`).
2. **Na wyczerpaniu** - reguła `alerts` „stan poniżej minimum”, kliknięcie otwiera pozycje.
3. **Przyjęcia** - `scanner`, który znajduje pozycję po kodzie kreskowym, i formularz przyjęcia dostawy.
4. **BOM** - `tree` struktury produktu; tabela składników z ilością na sztukę.

### Pytania przed budową
- Czy potrzebujecie **historii** ruchów (kto co wziął, kiedy, na jakie zlecenie), czy tylko bieżącego stanu?
  Historia oznacza tabelę Ruchy magazynowe; stan jest wtedy rollupem, a nie wpisywany ręcznie.
- Czy stan jest w **jednym miejscu**, czy w kilku magazynach / autach? (Kilka = tabela Lokalizacje.)
- Czy pozycje mają już **kody kreskowe albo QR**? Czy panel ma drukować etykiety?
- Czy jest minimum per pozycja i kogo trzeba powiadomić, gdy zostanie osiągnięte?
- Czy budujecie produkty z części? Ile poziomów ma lista materiałowa?
- Czy ceny są potrzebne w widoku magazynu i kto może je widzieć?
