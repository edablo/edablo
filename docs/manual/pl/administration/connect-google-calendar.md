# Połącz Kalendarz Google przez n8n

*[English](../../en/administration/connect-google-calendar.md) · [Deutsch](../../de/administration/connect-google-calendar.md) · [Español](../../es/administration/connect-google-calendar.md) · [Italiano](../../it/administration/connect-google-calendar.md)*

Ten rozdział to jeden kompletny przykład. Twoje terminy w edablo i jeden kalendarz Google pozostają takie same, w obu kierunkach. Zmieniasz rekord w edablo i zmienia się jego wydarzenie w Google. Przesuwasz, przemianowujesz albo usuwasz wydarzenie w Google, a rekord dostosowuje się w ciągu mniej więcej minuty.

To przykład do skopiowania, a nie przełącznik w edablo. Pracę wykonuje [n8n](https://n8n.io) jednym workflow: [n8n-google-calendar.json](../../../examples/n8n-google-calendar.json). W pliku nie ma żadnego hasła.

Potrzebujesz [edablo na własnym serwerze](../../../../selfhosted/README.md), własnego n8n i konta Google. Co sprawdziliśmy, a czego nie, jest w części [Co sprawdzono](#co-sprawdzono). Nazwy ekranów i przycisków podajemy po angielsku, tak jak w panelu.

## Co się dzieje i gdzie

| Robisz to | Dzieje się to |
|---|---|
| Dodajesz rekord z początkiem | Nowe wydarzenie w Google |
| Zmieniasz tytuł, początek lub koniec w edablo | Wydarzenie się zmienia |
| Przesuwasz albo przemianowujesz wydarzenie w Google | Rekord się zmienia, tylko w polach, które się różnią |
| Ustawiasz w Google wydarzenie całodniowe | Rekord trwa od północy do północy. Działa to też w drugą stronę. |
| Usuwasz wydarzenie w Google | **Rekord zostaje.** `Google note` mówi, kiedy wydarzenie usunięto. Możesz wybrać, żeby rekord był usuwany, zobacz [Zostawić czy usunąć rekord](#zostawić-czy-usunąć-rekord). |
| Opróżniasz `Google note` | Wydarzenie wraca |
| Usuwasz rekord w edablo | Wydarzenie znika z Google |
| Dodajesz wydarzenie w Google ręcznie | Zostaje w Google. Rekord nie powstaje. |

- Rekord bez początku nie dostaje wydarzenia. Bez końca wydarzenie trwa godzinę.
- Do Google trafiają tylko tytuł, początek i koniec. Pomyśl, co stoi w tytule, na przykład nazwiska pacjentów.
- Kolor i opis dodane w Google zostają.
- Workflow nie zaprasza gości i prosi Google, żeby nie wysyłało maili.

## Zanim zaczniesz

**Tabela.** Potrzebuje czterech pól. Nazwy mogą być inne, zobacz [Własne pola](#własne-pola).

| Pole | Typ |
|---|---|
| `Title` | Tekst |
| `Start`, `End` | Data z godziną |
| `Google note` | Tekst |

**Kalendarz.** Utwórz w Google nowy, pusty kalendarz. W jego ustawieniach, w części o integracji kalendarza (**Integrate calendar**), skopiuj identyfikator kalendarza.

**Token dla n8n.** Uruchom to polecenie na serwerze. Token widać tylko raz i działa z prawami osoby, której e-mail podasz na końcu. Ta osoba musi widzieć i móc zmieniać wszystkie cztery pola. Więcej w rozdziale [API access](../../en/administration/api-access.md#personal-tokens) (po angielsku).

```
docker compose exec panel edablo api-token "Google Calendar" office@example.com
```

**Sekret.** Wygeneruj go poleceniem `openssl rand -hex 32`. Jeśli Twoje przyciski już wywołują n8n, weź `N8N_WEBHOOK_SECRET` z pliku `.env`.

## Ustaw workflow

1. W n8n utwórz nowy workflow, otwórz menu **…** obok nazwy, wybierz **Import**, a potem plik.
2. **Settings**: wpisz adres panelu, numer tabeli, identyfikator kalendarza i strefę czasową, na przykład `Europe/Warsaw`.
3. **Changed in edablo**: utwórz nowe poświadczenie **Header Auth**. Name: `X-EDABLO-Secret`. Value: sekret.
4. **Read the record** i **Write to edablo**: nowe poświadczenie **Bearer Auth** z tokenem.
5. **Changed in Google** i **Removed in Google**: w obu wpisz identyfikator kalendarza i wybierz swoje poświadczenie Google Calendar. n8n opisuje, [jak je utworzyć](https://docs.n8n.io/integrations/builtin/credentials/google/oauth-single-service/).
6. **Read the event** i **Write to Google**: to samo poświadczenie Google.
7. Kliknij **Publish**. Otwórz ponownie **Changed in edablo** i skopiuj **Production URL**. n8n zaczyna obserwować Google mniej więcej minutę po publikacji, więc pierwszą próbę po stronie Google zrób chwilę później.

## Niech edablo wywołuje n8n

**Po każdej zmianie: webhook.** W [Workspace → Webhooks](../../en/administration/webhooks.md) dodaj webhook na swojej tabeli:

1. **URL**: Production URL. **Method**: **POST**.
2. Zdarzenia: **Rows created**, **Rows updated** i **Rows deleted**. Przy **Rows updated** wybierz te cztery pola, żeby inne zmiany niczego nie wysyłały.
3. **Custom headers**: nazwa `X-EDABLO-Secret`, wartość: sekret.

**Albo ręcznie: przycisk.** Dodaj [przycisk](../../en/record-card/buttons.md) z akcją **Run webhook (n8n)** i adresem Production URL. Serwer potrzebuje do tego dwóch linii w `.env`, zobacz [Integrations](../../en/administration/integrations.md#n8n). Przycisk wysyła jeden rekord, gdy ktoś go naciśnie. Nie zgłosi usuniętego rekordu.

Rekordy, które już są w tabeli, nie wysyłają się same. Zmień je raz albo naciśnij przycisk.

## Dobrze wiedzieć

- Po usunięciu wydarzenia w Google poczekaj na notatkę albo aż rekord zniknie. Jeśli rekord zostanie wysłany wcześniej, dla n8n jest to zmiana w edablo i wydarzenie wraca.
- Jedna zmiana to jedno lub dwa uruchomienia w n8n. Drugie stwierdza, że obie strony są równe, i niczego nie zapisuje. Dlatego nie ma nieskończonej pętli.
- Używaj tego kalendarza tylko dla tej tabeli. Nie zamieniaj wydarzeń tego workflow w cykliczne.

## Zostawić czy usunąć rekord

Otwórz węzeł **Compare**. Zaraz pod `FIELDS` stoi `REMOVED_IN_GOOGLE`. Mówi, co dzieje się z rekordem, gdy jego wydarzenie zostanie usunięte w Google:

| Wartość | Co się dzieje |
|---|---|
| `'note'` | Ustawienie domyślne. Rekord zostaje i dostaje notatkę. |
| `'delete'` | Rekord zostaje usunięty w edablo. |

Po zmianie kliknij ponownie **Publish**. Każda inna wartość zatrzymuje workflow z błędem i nic nie jest zapisywane.

Zanim wybierzesz `'delete'`:

- **Więcej niż 5 naraz nie jest usuwanych.** Jeśli w jednym uruchomieniu usunięto więcej niż 5 wydarzeń, na przykład ktoś wyczyścił kalendarz, żaden rekord nie jest usuwany. Każdy dostaje za to notatkę. n8n sprawdza raz na minutę, więc gdy usuwasz wydarzenia powoli, po kilka na minutę, ich rekordy są usuwane. Tę liczbę określa `MOST_DELETED`.
- **Przeniesienie liczy się jak usunięcie.** Wydarzenie przeniesione do innego kalendarza Google zgłasza jako usunięte z tego.
- Rekord, który ma już `Google note`, zostaje.
- **Token potrzebuje prawa do usuwania.** Token właściciela lub projektanta je ma. U każdej innej osoby **Delete** musi być włączone w tabeli albo na przycisku tej tabeli, które ta osoba może otworzyć, zobacz [Permissions](../../en/administration/permissions.md#api-and-tokens) (po angielsku).

**Przywróć rekord.** Panel nie ma listy usuniętych rekordów. Rekord leży w koszu bazy danych przez 30 dni, chyba że osoba prowadząca serwer ustawiła inny czas (`BASEROW_TRASH_HOURS`). Właściciel może go stamtąd odzyskać:

1. W n8n otwórz uruchomienie i węzeł **Compare**. `row` to numer rekordu.
2. Zaloguj się do edablo jako właściciel, otwórz konsolę przeglądarki (F12) i uruchom to z numerem swojej tabeli i rekordu:

   ```
   fetch('/api/trash/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ table_id: 12, row_id: 345 }) }).then((r) => r.json()).then(console.log)
   ```

3. Odpowiedź `restored: true` oznacza, że rekord wrócił ze swoim starym numerem. Zmień go raz albo naciśnij swój przycisk, a wróci też jego wydarzenie.

## Własne pola

Otwórz węzeł **Compare**. Lista `FIELDS` na górze mówi, które pole jest które. Po prawej stoją nazwy z Twojej tabeli.

## Co sprawdzono

26 grudnia 2026 z n8n 2.45.7 i prawdziwym kalendarzem Google w strefie Europe/Warsaw: wszystko z tabeli powyżej (z `'note'`), daty w czasie zimowym i letnim oraz liczbę uruchomień po zmianie.

- Zmiany w Google wykonano przez interfejs programistyczny Google, a nie myszką.
- Z prawdziwym kalendarzem Google edablo wywoływało n8n przyciskiem. W drugim teście tego samego dnia, na nowo zainstalowanym edablo na własnym serwerze i z n8n 2.50.18, webhook tabeli sam wysłał dodane, zmienione i usunięte rekordy. Wszystkie trzy dotarły w ciągu dwóch sekund. W tym drugim teście Google był symulowany.
- `'delete'` dodano później tego samego dnia i sprawdzono z symulowanym Google i prawdziwą tabelą w edablo: jeden rekord, pięć i sześć naraz, błędną wartość, przywrócenie rekordu oraz to, że nie następuje żadna dalsza zmiana. To, że Google zgłasza usunięte wydarzenie, potwierdzono wcześniej z prawdziwym kalendarzem. W tym teście workflow wykonywało samo n8n w wersji 2.50.18.
- Przenoszenia wydarzenia do innego kalendarza w Google nie próbowano.
- Zmianę po obu stronach w tej samej minucie sprawdzono tylko z symulowanym Google. Tam zostawała wartość z edablo, gdy edablo wywołało n8n pierwsze.
- Nie sprawdzono: wydarzeń cyklicznych, kilku kalendarzy i opróżnienia początku w rekordzie, który ma już wydarzenie.
