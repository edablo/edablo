# Collegare Google Calendar tramite n8n

*[English](../../en/administration/connect-google-calendar.md) · [Polski](../../pl/administration/connect-google-calendar.md) · [Deutsch](../../de/administration/connect-google-calendar.md) · [Español](../../es/administration/connect-google-calendar.md)*

Questo capitolo è un esempio completo. I tuoi appuntamenti in edablo e un calendario Google restano uguali, in entrambe le direzioni. Se modifichi un record in edablo, cambia il suo evento in Google. Se sposti, rinomini o rimuovi l'evento in Google, il record lo segue entro circa un minuto.

È un esempio da copiare, non un interruttore di edablo. Il lavoro lo fa [n8n](https://n8n.io) con un solo workflow: [n8n-google-calendar.json](../../../examples/n8n-google-calendar.json). Il file non contiene password.

Ti servono un [edablo sul tuo server](../../../../selfhosted/README.md), un tuo n8n e un account Google. Che cosa abbiamo provato e che cosa no è in [Che cosa è stato provato](#che-cosa-è-stato-provato). I nomi di schermate e pulsanti sono in inglese, come nel pannello.

## Che cosa succede e dove

| Tu fai questo | Succede questo |
|---|---|
| Aggiungi un record con un inizio | Un nuovo evento in Google |
| Cambi titolo, inizio o fine in edablo | L'evento cambia |
| Sposti o rinomini l'evento in Google | Il record cambia, solo nei campi diversi |
| Imposti l'evento su tutto il giorno in Google | Il record va da mezzanotte a mezzanotte. Funziona anche al contrario. |
| Rimuovi l'evento in Google | **Il record resta.** `Google note` dice quando l'evento è stato rimosso. Puoi scegliere di eliminare il record, vedi [Tenere o eliminare il record](#tenere-o-eliminare-il-record). |
| Svuoti `Google note` | L'evento ritorna |
| Elimini il record in edablo | L'evento sparisce da Google |
| Aggiungi un evento a mano in Google | Resta in Google. Non nasce nessun record. |

- Un record senza inizio non riceve un evento. Senza fine, l'evento dura un'ora.
- A Google vanno solo titolo, inizio e fine. Pensa a che cosa c'è nel titolo, per esempio nomi di pazienti.
- Un colore o una descrizione che aggiungi in Google resta.
- Il workflow non invita ospiti e chiede a Google di non inviare e-mail.

## Prima di iniziare

**La tabella.** Servono quattro campi. I nomi possono essere diversi, vedi [I tuoi campi](#i-tuoi-campi).

| Campo | Tipo |
|---|---|
| `Title` | Testo |
| `Start`, `End` | Data con ora |
| `Google note` | Testo |

**Il calendario.** Crea in Google un calendario nuovo e vuoto. Nelle sue impostazioni, nella parte per integrare il calendario (**Integrate calendar**), copia l'ID del calendario.

**Un token per n8n.** Esegui questo comando sul server. Il token viene mostrato una sola volta e ha i diritti della persona di cui scrivi l'e-mail alla fine. Quella persona deve poter vedere e modificare tutti e quattro i campi. Di più in [API access](../../en/administration/api-access.md#personal-tokens) (in inglese).

```
docker compose exec panel edablo api-token "Google Calendar" office@example.com
```

**Un segreto.** Generalo con `openssl rand -hex 32`. Se i tuoi pulsanti chiamano già n8n, usa il `N8N_WEBHOOK_SECRET` di `.env`.

## Impostare il workflow

1. In n8n crea un nuovo workflow, apri il menu **…** accanto al nome e scegli **Import**, poi il file.
2. **Settings**: scrivi l'indirizzo del tuo pannello, il numero della tabella, l'ID del calendario e il tuo fuso orario, per esempio `Europe/Rome`.
3. **Changed in edablo**: crea una nuova credenziale **Header Auth**. Name: `X-EDABLO-Secret`. Value: il segreto.
4. **Read the record** e **Write to edablo**: una nuova credenziale **Bearer Auth** con il token.
5. **Changed in Google** e **Removed in Google**: scrivi in entrambi l'ID del calendario e scegli la tua credenziale Google Calendar. n8n spiega [come crearla](https://docs.n8n.io/integrations/builtin/credentials/google/oauth-single-service/).
6. **Read the event** e **Write to Google**: la stessa credenziale Google.
7. Fai clic su **Publish**. Apri di nuovo **Changed in edablo** e copia la **Production URL**. n8n inizia a osservare Google circa un minuto dopo la pubblicazione, quindi fai lì la prima prova un po' più tardi.

## Fare in modo che edablo chiami n8n

**Dopo ogni modifica: un webhook.** In [Workspace → Webhooks](../../en/administration/webhooks.md) aggiungi un webhook alla tua tabella:

1. **URL**: la Production URL. **Method**: **POST**.
2. Eventi: **Rows created**, **Rows updated** e **Rows deleted**. Per **Rows updated** scegli i quattro campi, così le altre modifiche non inviano nulla.
3. **Custom headers**: nome `X-EDABLO-Secret`, valore: il segreto.

**Oppure a mano: un pulsante.** Aggiungi un [pulsante](../../en/record-card/buttons.md) con l'azione **Run webhook (n8n)** e la Production URL. Per questo il server ha bisogno di due righe in `.env`, vedi [Integrations](../../en/administration/integrations.md#n8n). Un pulsante invia un record quando qualcuno lo preme. Non può segnalare un record eliminato.

I record che sono già nella tabella non vengono inviati da soli. Modificali una volta o premi il pulsante.

## Buono a sapersi

- Dopo aver rimosso un evento in Google, aspetta la nota o che il record sparisca. Se il record viene inviato prima, per n8n è una modifica in edablo e l'evento ritorna.
- Una modifica produce una o due esecuzioni in n8n. La seconda trova uguali i due lati e non scrive nulla. Per questo non c'è un ciclo infinito.
- Usa il calendario solo per questa tabella. Non trasformare gli eventi di questo workflow in eventi ricorrenti.

## Tenere o eliminare il record

Apri il nodo **Compare**. Subito sotto `FIELDS` c'è `REMOVED_IN_GOOGLE`. Dice che cosa succede a un record quando il suo evento viene rimosso in Google:

| Valore | Che cosa succede |
|---|---|
| `'note'` | Il valore predefinito. Il record resta e riceve la nota. |
| `'delete'` | Il record viene eliminato in edablo. |

Dopo la modifica fai di nuovo clic su **Publish**. Qualsiasi altro valore ferma il workflow con un errore e non viene scritto nulla.

Prima di scegliere `'delete'`:

- **Più di 5 alla volta non vengono eliminati.** Se in una esecuzione sono stati rimossi più di 5 eventi, per esempio perché qualcuno ha svuotato il calendario, nessun record viene eliminato. Ognuno riceve invece la nota. n8n controlla una volta al minuto: se rimuovi gli eventi lentamente, pochi al minuto, i loro record vengono eliminati. Il numero è in `MOST_DELETED`.
- **Spostare vale come rimuovere.** Un evento che sposti in un altro calendario viene segnalato da Google come rimosso da questo.
- Un record che ha già una `Google note` resta.
- **Il token ha bisogno del diritto di eliminare.** Il token di un proprietario o di un designer lo ha. Per ogni altra persona, **Delete** deve essere attivo in una tabella o su un pulsante di questa tabella che la persona può aprire, vedi [Permissions](../../en/administration/permissions.md#api-and-tokens) (in inglese).

**Recuperare un record.** Il pannello non ha un elenco dei record eliminati. Il record resta per 30 giorni nel cestino del database, se chi gestisce il tuo server non ha impostato un altro periodo (`BASEROW_TRASH_HOURS`). Un proprietario può riprenderlo da lì:

1. In n8n apri l'esecuzione e il nodo **Compare**. `row` è il numero del record.
2. Accedi a edablo come proprietario, apri la console del browser (F12) ed esegui questo con il numero della tua tabella e del record:

   ```
   fetch('/api/trash/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ table_id: 12, row_id: 345 }) }).then((r) => r.json()).then(console.log)
   ```

3. La risposta `restored: true` significa che il record è tornato, con il suo vecchio numero. Modificalo una volta o premi il tuo pulsante, e torna anche il suo evento.

## I tuoi campi

Apri il nodo **Compare**. L'elenco `FIELDS` in alto dice qual è ciascun campo. A destra ci sono i nomi della tua tabella.

## Che cosa è stato provato

Il 26 dicembre 2026 con n8n 2.45.7 e un vero calendario Google nel fuso orario Europe/Warsaw: tutto ciò che è nella tabella sopra (con `'note'`), date con l'ora solare e con l'ora legale, e il numero di esecuzioni dopo una modifica.

- Le modifiche in Google sono state fatte tramite l'interfaccia di programmazione di Google, non con il mouse.
- Con il vero calendario Google, edablo ha chiamato n8n con il pulsante. In una seconda prova dello stesso giorno, su un edablo appena installato su un proprio server e con n8n 2.50.18, il webhook della tabella ha inviato da solo i record creati, modificati ed eliminati. Tutti e tre sono arrivati entro due secondi. In questa seconda prova Google era simulato.
- `'delete'` è stato aggiunto più tardi lo stesso giorno e provato con un Google simulato e una tabella vera in edablo: un record, cinque e sei alla volta, un valore sbagliato, il recupero di un record e che non segue nessun'altra modifica. Che Google segnali un evento rimosso era già stato dimostrato con il calendario vero. In questa prova il workflow è stato eseguito da n8n stesso, versione 2.50.18.
- Lo spostamento di un evento in un altro calendario in Google non è stato provato.
- Una modifica su entrambi i lati nello stesso minuto è stata provata solo con un Google simulato. Lì è rimasto il valore di edablo quando edablo ha chiamato per primo.
- Non provati: eventi ricorrenti, più calendari, e svuotare l'inizio di un record che ha già un evento.
