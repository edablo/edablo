---
resource: edablo://docs/patterns/catering
title: Industry pattern - diet catering
version: 1.0
date: 2026-10-29
template: catering-dostawy
---

## English

### In plain words
A diet catering company sells **subscriptions**: a customer picks a **diet** (calorie level,
vegetarian, no gluten...) for a period, and every day a box is cooked, packed and **delivered**
to their address within a time window. The office lives on three questions: who gets what
tomorrow, what does the kitchen have to cook and buy, and where is each delivery now.

### Typical structure (tables and their key fields)
| Table | Key fields | Links |
|---|---|---|
| Customers | Name, Phone, Email, Address, City, Exclusions (multiple select: allergens), Notes, Active (checkbox) | Delivery zone |
| Diets | Name, Calories (number), Price per day (number), Meals per day (number), Description | - |
| Subscriptions | Number, Start (date), End (date), Status (single select: Active, Trial, Paused, Ending), Weekend deliveries (checkbox), Price per day | Customer, Diet |
| Meals | Name, Type (single select: Breakfast, Lunch, Dinner...), Kcal, Allergens (multiple select), Vegetarian | - |
| Menu | Item, Date, Slot (single select) | Diet, Meal |
| Routes | Route, Date, Departure, Number of stops | Driver, Delivery zone |
| Deliveries | Delivery, Date, Window (single select: 03:00-06:00, 06:00-09:00...), Status (single select: Planned, Packed, On the way, Delivered, Problem), Address | Subscription, Route |
| Drivers | Name, Phone, Vehicle, Active | - |
| Delivery zones | Zone, Range (single select), Delivery fee | - |

### Pages that usually come first
1. **Deliveries** - calendar by delivery date, a board by delivery status, today's count.
   Ready template: **Catering deliveries** (`catering-dostawy`, apply with `template.apply`).
2. **Kitchen** - menu on a calendar by date; meals as a gallery; a pivot of portions per diet per day.
3. **Sales** - subscriptions ending this week (`stat` + filtered table), active subscriptions per diet (`chart`).
4. **Driver view** - deliveries of one route for today as a list on the phone, with a map.

### Questions to ask before building
- Can one person have **several diets at the same time** (e.g. for two family members at one address)?
  If yes, the diet belongs to the subscription, not to the customer.
- Is a delivery created **per day per subscription**, or do you plan routes and attach stops later?
- Do you pause subscriptions (holidays) - should a paused day still exist as a record?
- Do weekends work differently (no delivery, double box on Friday)?
- Do drivers use the panel on their phones? Which fields must they see, which must they not?
- Do you need allergens per customer (exclusions) checked against the menu?
- Who changes a delivery status: the packer, the driver, the office?

## Polski

### Po ludzku
Firma cateringu dietetycznego sprzedaje **subskrypcje**: klient wybiera **dietę** (kaloryczność,
wege, bez glutenu…) na okres, a każdego dnia pudełko jest gotowane, pakowane i **dostarczane**
pod adres w oknie czasowym. Biuro żyje trzema pytaniami: kto co dostaje jutro, co kuchnia ma
ugotować i kupić, i gdzie teraz jest każda dostawa.

### Typowa struktura (tabele i kluczowe pola)
| Tabela | Kluczowe pola | Linki |
|---|---|---|
| Klienci | Imię i nazwisko, Telefon, Email, Adres, Miasto, Wykluczenia (wybór wielokrotny: alergeny), Uwagi, Aktywny (checkbox) | Strefa dostaw |
| Diety | Nazwa, Kalorie (liczba), Cena za dzień (liczba), Posiłków dziennie (liczba), Opis | - |
| Subskrypcje | Numer, Start (data), Koniec (data), Status (wybór: Aktywna, Testowa, Wstrzymana, Kończy się), Dostawy w weekendy (checkbox), Cena za dzień | Klient, Dieta |
| Posiłki | Nazwa, Typ (wybór: Śniadanie, Obiad, Kolacja…), Kcal, Alergeny (wybór wielokrotny), Wege | - |
| Jadłospis | Pozycja, Data, Slot (wybór) | Dieta, Posiłek |
| Trasy | Trasa, Data, Wyjazd, Liczba przystanków | Kierowca, Strefa dostaw |
| Dostawy | Dostawa, Data, Okno (wybór: 03:00-06:00, 06:00-09:00…), Status (wybór: Zaplanowana, Spakowana, W drodze, Dostarczona, Problem), Adres | Subskrypcja, Trasa |
| Kierowcy | Imię i nazwisko, Telefon, Pojazd, Aktywny | - |
| Strefy dostaw | Strefa, Zasięg (wybór), Opłata za dostawę | - |

### Strony, od których zwykle się zaczyna
1. **Dostawy** - kalendarz po dacie dostawy, tablica po statusie, licznik na dziś.
   Gotowy szablon: **Catering deliveries** (`catering-dostawy`, przez `template.apply`).
2. **Kuchnia** - jadłospis na kalendarzu po dacie; posiłki jako galeria; pivot porcji per dieta per dzień.
3. **Sprzedaż** - subskrypcje kończące się w tym tygodniu (`stat` + filtrowana tabela), aktywne subskrypcje per dieta (`chart`).
4. **Widok kierowcy** - dzisiejsze dostawy jednej trasy jako lista na telefonie, z mapą.

### Pytania przed budową
- Czy jedna osoba może mieć **kilka diet naraz** (np. dla dwóch domowników pod jednym adresem)?
  Jeśli tak, dieta należy do subskrypcji, nie do klienta.
- Czy dostawa powstaje **na dzień na subskrypcję**, czy planujecie trasy i dopinacie przystanki później?
- Czy wstrzymujecie subskrypcje (urlopy) - czy wstrzymany dzień ma dalej istnieć jako rekord?
- Czy weekendy działają inaczej (brak dostaw, podwójne pudełko w piątek)?
- Czy kierowcy używają panelu na telefonie? Które pola muszą widzieć, a których nie mogą?
- Czy potrzebujecie alergenów per klient (wykluczenia) sprawdzanych z jadłospisem?
- Kto zmienia status dostawy: pakowacz, kierowca, biuro?
