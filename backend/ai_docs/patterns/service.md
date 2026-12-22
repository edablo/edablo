---
resource: edablo://docs/patterns/service
title: Industry pattern - field service and maintenance
version: 1.0
date: 2026-10-29
template: serwis-zgloszenia
---

## English

### In plain words
A service company looks after **equipment at customers' sites** (air conditioning, machines,
lifts...). Work arrives as **tickets** (a breakdown, a scheduled inspection, an installation),
a **technician** is assigned, goes on site, logs **hours** and **parts used**, and the ticket
moves through statuses until it is **Done** and can be invoiced. Contracts promise a response
time, so the office watches deadlines.

### Typical structure (tables and their key fields)
| Table | Key fields | Links |
|---|---|---|
| Customers | Name, Site type (single select), Address, City, Contact person, Phone, Email, Tax number | - |
| Service contracts | Number, Scope (single select), Inspections per year, Response time [h], Annual value, From, To, Status (Active, Terminated, Ended) | Customer |
| Equipment | Serial number, Type (single select), Manufacturer, Model, Location, Installed on (date), Next inspection (date), Status (Working, Fault, Off) | Customer |
| Tickets | Number, Kind (Breakdown, Inspection, Installation...), Priority, Reported on (date), Response deadline (date), Status (New, Assigned, On site, Waiting for parts, Done), Description, Hours on site | Customer, Equipment, Technician |
| Inspection plan | Inspection, Planned date, Status (Planned, Done, Postponed, Overdue), Notes | Equipment, Customer, Technician |
| Time log | Date, Hours, Note | Ticket, Technician |
| Expenses | Date, Amount, Kind (single select), Receipt (file) | Ticket, Technician |
| Technicians | Name, Phone, Email, Region, Qualifications (multiple select), Hourly rate, Active | - |
| Parts used | Item, Quantity, Date | Ticket, Part (see the warehouse pattern) |

### Pages that usually come first
1. **Tickets** - a board by status, the ones past their response deadline counted on top, a list by deadline.
   Ready template: **Service tickets** (`serwis-zgloszenia`, apply with `template.apply`).
2. **My work** (for the technician role) - my tickets today, a timer to log hours, the equipment card.
3. **Inspections** - the inspection plan on a calendar by planned date, coloured by status.
4. **Settlement** - hours and expenses per ticket and per month (`pivot`), tickets done but not invoiced (`stat`).

### Questions to ask before building
- When is a ticket **done** for you: when the technician leaves the site, or when the report is signed?
  That decides which status counts as finished.
- Do technicians log time **per ticket** with start and stop, or as a daily total?
- Do you record expenses (fuel, parts bought on the way) per ticket? With a photo of the receipt?
- Does one ticket ever need **several technicians**?
- Should a technician see the prices and the contract value? (Hide those fields from the role.)
- Are inspections generated from the contract (N per year), or planned by hand?
- Do you keep your own parts stock? If yes, combine with the warehouse pattern.

## Polski

### Po ludzku
Firma serwisowa opiekuje się **urządzeniami u klientów** (klimatyzacja, maszyny, windy…).
Praca przychodzi jako **zgłoszenia** (awaria, planowy przegląd, instalacja), przypisuje się
**technika**, ten jedzie na miejsce, wpisuje **godziny** i **zużyte części**, a zgłoszenie
przechodzi przez statusy, aż jest **Zrealizowane** i można je zafakturować. Umowy obiecują czas
reakcji, więc biuro pilnuje terminów.

### Typowa struktura (tabele i kluczowe pola)
| Tabela | Kluczowe pola | Linki |
|---|---|---|
| Klienci | Nazwa, Typ obiektu (wybór), Adres, Miasto, Osoba kontaktowa, Telefon, Email, NIP | - |
| Umowy serwisowe | Numer, Zakres (wybór), Przeglądy w roku, Czas reakcji [h], Wartość roczna, Od, Do, Status (Aktywna, Wypowiedziana, Zakończona) | Klient |
| Urządzenia | Nr seryjny, Typ (wybór), Producent, Model, Lokalizacja, Data montażu, Następny przegląd, Status (Sprawne, Usterka, Wyłączone) | Klient |
| Zgłoszenia | Numer, Rodzaj (Awaria, Przegląd, Instalacja…), Priorytet, Zgłoszono (data), Termin reakcji (data), Status (Nowe, Przypisane, Na miejscu, Czeka na części, Zrealizowane), Opis, Czas na miejscu [h] | Klient, Urządzenie, Technik |
| Plan przeglądów | Przegląd, Data planowana, Status (Zaplanowany, Wykonany, Przełożony, Zaległy), Uwagi | Urządzenie, Klient, Technik |
| Rejestr czasu pracy | Data, Godziny, Notatka | Zgłoszenie, Technik |
| Wydatki | Data, Kwota, Rodzaj (wybór), Paragon (plik) | Zgłoszenie, Technik |
| Technicy | Imię i nazwisko, Telefon, Email, Region, Uprawnienia (wybór wielokrotny), Stawka, Aktywny | - |
| Zużycie części | Pozycja, Ilość, Data | Zgłoszenie, Część (patrz wzorzec magazynu) |

### Strony, od których zwykle się zaczyna
1. **Zgłoszenia** - tablica po statusie, licznik zgłoszeń po terminie reakcji, lista po terminie.
   Gotowy szablon: **Service tickets** (`serwis-zgloszenia`, przez `template.apply`).
2. **Moja praca** (dla roli technika) - moje dzisiejsze zgłoszenia, timer do godzin, karta urządzenia.
3. **Przeglądy** - plan przeglądów na kalendarzu po dacie planowanej, kolor po statusie.
4. **Rozliczenie** - godziny i wydatki per zgłoszenie i per miesiąc (`pivot`), zrealizowane, a niezafakturowane (`stat`).

### Pytania przed budową
- Kiedy zgłoszenie jest dla Was **zrealizowane**: gdy technik wychodzi z obiektu, czy gdy protokół jest podpisany?
  To decyduje, który status liczy się jako koniec.
- Czy technicy wpisują czas **per zgłoszenie** startem i stopem, czy jako sumę dzienną?
- Czy rejestrujecie wydatki (paliwo, części kupione po drodze) per zgłoszenie? Ze zdjęciem paragonu?
- Czy jedno zgłoszenie bywa obsługiwane przez **kilku techników**?
- Czy technik ma widzieć ceny i wartość umowy? (Ukryj te pola przed rolą.)
- Czy przeglądy powstają z umowy (N w roku), czy są planowane ręcznie?
- Czy macie własny magazyn części? Jeśli tak, połącz z wzorcem magazynu.
