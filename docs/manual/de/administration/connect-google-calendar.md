# Google Kalender über n8n verbinden

*[English](../../en/administration/connect-google-calendar.md) · [Polski](../../pl/administration/connect-google-calendar.md) · [Español](../../es/administration/connect-google-calendar.md) · [Italiano](../../it/administration/connect-google-calendar.md)*

Dieses Kapitel ist ein vollständiges Beispiel. Ihre Termine in edablo und ein Google-Kalender bleiben gleich, in beide Richtungen. Ändern Sie einen Datensatz in edablo, ändert sich sein Termin in Google. Verschieben, umbenennen oder entfernen Sie den Termin in Google, folgt der Datensatz innerhalb von etwa einer Minute.

Es ist ein Beispiel zum Kopieren, kein Schalter in edablo. Die Arbeit macht [n8n](https://n8n.io) mit einem Workflow: [n8n-google-calendar.json](../../../examples/n8n-google-calendar.json). Die Datei enthält kein Passwort.

Sie brauchen ein [selbst betriebenes edablo](../../../../selfhosted/README.md), ein eigenes n8n und ein Google-Konto. Was wir ausprobiert haben und was nicht, steht unter [Was getestet wurde](#was-getestet-wurde). Die Namen von Bildschirmen und Schaltflächen stehen auf Englisch, wie im Panel.

## Was wo passiert

| Sie tun das | Das passiert |
|---|---|
| Einen Datensatz mit Beginn anlegen | Ein neuer Termin in Google |
| Titel, Beginn oder Ende in edablo ändern | Der Termin ändert sich |
| Den Termin in Google verschieben oder umbenennen | Der Datensatz ändert sich, nur in den Feldern, die abweichen |
| Den Termin in Google auf ganztägig stellen | Der Datensatz reicht von Mitternacht bis Mitternacht. Umgekehrt geht es auch. |
| Den Termin in Google entfernen | **Der Datensatz bleibt.** `Google note` sagt, wann der Termin entfernt wurde. Sie können den Datensatz stattdessen löschen lassen, siehe [Datensatz behalten oder löschen](#datensatz-behalten-oder-löschen). |
| `Google note` leeren | Der Termin kommt zurück |
| Den Datensatz in edablo löschen | Der Termin verschwindet aus Google |
| Einen Termin in Google von Hand anlegen | Er bleibt in Google. Es entsteht kein Datensatz. |

- Ein Datensatz ohne Beginn bekommt keinen Termin. Ohne Ende dauert der Termin eine Stunde.
- Nur Titel, Beginn und Ende gehen an Google. Überlegen Sie, was im Titel steht, zum Beispiel Namen von Patienten.
- Eine Farbe oder Beschreibung, die Sie in Google ergänzen, bleibt dort.
- Der Workflow lädt keine Gäste ein und bittet Google, keine E-Mails zu senden.

## Bevor Sie anfangen

**Die Tabelle.** Sie braucht vier Felder. Die Namen dürfen anders sein, siehe [Eigene Felder](#eigene-felder).

| Feld | Typ |
|---|---|
| `Title` | Text |
| `Start`, `End` | Datum mit Uhrzeit |
| `Google note` | Text |

**Der Kalender.** Legen Sie in Google einen neuen, leeren Kalender an. Kopieren Sie in seinen Einstellungen, im Abschnitt zum Integrieren des Kalenders (**Integrate calendar**), die Kalender-ID.

**Ein Token für n8n.** Führen Sie dies auf dem Server aus. Das Token wird einmal angezeigt und hat die Rechte der Person, deren E-Mail am Ende steht. Diese Person muss alle vier Felder sehen und ändern dürfen. Mehr unter [API access](../../en/administration/api-access.md#personal-tokens) (auf Englisch).

```
docker compose exec panel edablo api-token "Google Calendar" office@example.com
```

**Ein Geheimnis.** Erzeugen Sie es mit `openssl rand -hex 32`. Rufen Ihre Schaltflächen n8n schon auf, nehmen Sie das `N8N_WEBHOOK_SECRET` aus `.env`.

## Den Workflow einrichten

1. Legen Sie in n8n einen neuen Workflow an, öffnen Sie das Menü **…** neben dem Namen und wählen Sie **Import**, dann die Datei.
2. **Settings**: Tragen Sie die Adresse Ihres Panels, die Nummer der Tabelle, die Kalender-ID und Ihre Zeitzone ein, zum Beispiel `Europe/Berlin`.
3. **Changed in edablo**: Legen Sie neue Zugangsdaten vom Typ **Header Auth** an. Name: `X-EDABLO-Secret`. Value: das Geheimnis.
4. **Read the record** und **Write to edablo**: neue Zugangsdaten vom Typ **Bearer Auth** mit dem Token.
5. **Changed in Google** und **Removed in Google**: Tragen Sie in beiden die Kalender-ID ein und wählen Sie Ihre Google-Calendar-Zugangsdaten. n8n erklärt, [wie man sie anlegt](https://docs.n8n.io/integrations/builtin/credentials/google/oauth-single-service/).
6. **Read the event** und **Write to Google**: dieselben Google-Zugangsdaten.
7. Klicken Sie auf **Publish**. Öffnen Sie **Changed in edablo** noch einmal und kopieren Sie die **Production URL**. n8n beobachtet Google erst etwa eine Minute nach dem Veröffentlichen. Machen Sie den ersten Test dort also etwas später.

## edablo ruft n8n auf

**Nach jeder Änderung: ein Webhook.** Legen Sie unter [Workspace → Webhooks](../../en/administration/webhooks.md) einen Webhook für Ihre Tabelle an:

1. **URL**: die Production URL. **Method**: **POST**.
2. Ereignisse: **Rows created**, **Rows updated** und **Rows deleted**. Wählen Sie bei **Rows updated** die vier Felder, damit andere Änderungen nichts senden.
3. **Custom headers**: Name `X-EDABLO-Secret`, Wert: das Geheimnis.

**Oder von Hand: eine Schaltfläche.** Fügen Sie eine [Schaltfläche](../../en/record-card/buttons.md) mit der Aktion **Run webhook (n8n)** und der Production URL hinzu. Der Server braucht dafür zwei Zeilen in `.env`, siehe [Integrations](../../en/administration/integrations.md#n8n). Eine Schaltfläche sendet einen Datensatz, wenn jemand sie drückt. Einen gelöschten Datensatz kann sie nicht melden.

Datensätze, die schon in der Tabelle stehen, werden nicht von selbst gesendet. Ändern Sie sie einmal oder drücken Sie die Schaltfläche.

## Gut zu wissen

- Warten Sie nach dem Entfernen eines Termins in Google auf die Notiz oder darauf, dass der Datensatz verschwindet. Wird der Datensatz vorher gesendet, ist das für n8n eine Änderung in edablo, und der Termin kommt zurück.
- Eine Änderung löst in n8n einen oder zwei Läufe aus. Der zweite findet beide Seiten gleich und schreibt nichts. Deshalb gibt es keine Endlosschleife.
- Nutzen Sie den Kalender nur für diese Tabelle. Machen Sie aus Terminen dieses Workflows keine Serientermine.

## Datensatz behalten oder löschen

Öffnen Sie den Knoten **Compare**. Direkt unter `FIELDS` steht `REMOVED_IN_GOOGLE`. Es legt fest, was mit einem Datensatz geschieht, wenn sein Termin in Google entfernt wird:

| Wert | Was geschieht |
|---|---|
| `'note'` | Die Voreinstellung. Der Datensatz bleibt und bekommt die Notiz. |
| `'delete'` | Der Datensatz wird in edablo gelöscht. |

Klicken Sie nach der Änderung wieder auf **Publish**. Jeder andere Wert hält den Workflow mit einem Fehler an, und nichts wird geschrieben.

Bevor Sie `'delete'` wählen:

- **Mehr als 5 auf einmal werden nicht gelöscht.** Werden in einem Lauf mehr als 5 Termine entfernt, zum Beispiel weil jemand den Kalender geleert hat, wird kein Datensatz gelöscht. Jeder bekommt stattdessen die Notiz. n8n sieht einmal pro Minute nach. Entfernen Sie Termine langsam, einige pro Minute, werden ihre Datensätze also gelöscht. Die Zahl steht in `MOST_DELETED`.
- **Verschieben zählt als Entfernen.** Einen Termin, den Sie in einen anderen Kalender verschieben, meldet Google hier als entfernt.
- Ein Datensatz, der schon eine `Google note` hat, bleibt.
- **Das Token braucht das Recht zu löschen.** Das Token eines Inhabers oder Designers hat es. Bei jeder anderen Person muss **Delete** in einer Tabelle oder auf einer Schaltfläche dieser Tabelle eingeschaltet sein, die diese Person öffnen kann, siehe [Permissions](../../en/administration/permissions.md#api-and-tokens) (auf Englisch).

**Einen Datensatz zurückholen.** Das Panel hat keine Liste gelöschter Datensätze. Der Datensatz bleibt 30 Tage im Papierkorb der Datenbank, wenn die Person, die Ihren Server betreibt, keine andere Zeit eingestellt hat (`BASEROW_TRASH_HOURS`). Ein Inhaber kann ihn von dort holen:

1. Öffnen Sie in n8n den Lauf und den Knoten **Compare**. `row` ist die Nummer des Datensatzes.
2. Melden Sie sich in edablo als Inhaber an, öffnen Sie die Konsole des Browsers (F12) und führen Sie dies mit der Nummer Ihrer Tabelle und des Datensatzes aus:

   ```
   fetch('/api/trash/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ table_id: 12, row_id: 345 }) }).then((r) => r.json()).then(console.log)
   ```

3. Die Antwort `restored: true` bedeutet, dass der Datensatz mit seiner alten Nummer zurück ist. Ändern Sie ihn einmal oder drücken Sie Ihre Schaltfläche, dann kommt auch sein Termin zurück.

## Eigene Felder

Öffnen Sie den Knoten **Compare**. Die Liste `FIELDS` ganz oben sagt, welches Feld welches ist. Rechts stehen die Namen aus Ihrer Tabelle.

## Was getestet wurde

Am 26. Dezember 2026 mit n8n 2.45.7 und einem echten Google-Kalender in der Zeitzone Europe/Warsaw: alles aus der Tabelle oben (mit `'note'`), Termine in Winter- und Sommerzeit und die Zahl der Läufe nach einer Änderung.

- Die Änderungen in Google wurden über die Programmierschnittstelle von Google gemacht, nicht mit der Maus.
- Mit dem echten Google-Kalender rief edablo n8n mit der Schaltfläche auf. In einem zweiten Test am selben Tag, auf einem frisch installierten edablo auf eigenem Server und mit n8n 2.50.18, sendete der Tabellen-Webhook neue, geänderte und gelöschte Datensätze von selbst. Alle drei kamen innerhalb von zwei Sekunden an. Google war in diesem zweiten Test simuliert.
- `'delete'` kam später am selben Tag dazu und wurde mit einem simulierten Google und einer echten Tabelle in edablo getestet: ein Datensatz, fünf und sechs auf einmal, ein falscher Wert, das Zurückholen eines Datensatzes und dass keine weitere Änderung folgt. Dass Google einen entfernten Termin meldet, wurde vorher mit dem echten Kalender nachgewiesen. Den Workflow führte in diesem Test n8n selbst aus, Version 2.50.18.
- Das Verschieben eines Termins in einen anderen Kalender in Google wurde nicht ausprobiert.
- Eine Änderung auf beiden Seiten in derselben Minute wurde nur mit einem simulierten Google geprüft. Dort blieb der Wert aus edablo, wenn edablo zuerst aufrief.
- Nicht getestet: Serientermine, mehrere Kalender und das Leeren des Beginns bei einem Datensatz, der schon einen Termin hat.
