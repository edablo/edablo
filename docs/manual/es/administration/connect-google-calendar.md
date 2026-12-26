# Conectar Google Calendar mediante n8n

*[English](../../en/administration/connect-google-calendar.md) · [Polski](../../pl/administration/connect-google-calendar.md) · [Deutsch](../../de/administration/connect-google-calendar.md) · [Italiano](../../it/administration/connect-google-calendar.md)*

Este capítulo es un ejemplo completo. Sus citas en edablo y un calendario de Google se mantienen iguales, en ambos sentidos. Si cambia un registro en edablo, cambia su evento en Google. Si mueve, renombra o elimina el evento en Google, el registro lo sigue en aproximadamente un minuto.

Es un ejemplo para copiar, no un interruptor de edablo. El trabajo lo hace [n8n](https://n8n.io) con un solo workflow: [n8n-google-calendar.json](../../../examples/n8n-google-calendar.json). El archivo no contiene ninguna contraseña.

Necesita un [edablo en su propio servidor](../../../../selfhosted/README.md), su propio n8n y una cuenta de Google. Lo que probamos y lo que no está en [Qué se probó](#qué-se-probó). Los nombres de pantallas y botones aparecen en inglés, como en el panel.

## Qué ocurre y dónde

| Usted hace esto | Ocurre esto |
|---|---|
| Añade un registro con inicio | Un evento nuevo en Google |
| Cambia el título, el inicio o el fin en edablo | El evento cambia |
| Mueve o renombra el evento en Google | El registro cambia, solo en los campos que difieren |
| Pone el evento en todo el día en Google | El registro va de medianoche a medianoche. Al revés también funciona. |
| Elimina el evento en Google | **El registro se queda.** `Google note` dice cuándo se eliminó el evento. Puede elegir que el registro se elimine, vea [Conservar o eliminar el registro](#conservar-o-eliminar-el-registro). |
| Vacía `Google note` | El evento vuelve |
| Elimina el registro en edablo | El evento desaparece de Google |
| Añade un evento a mano en Google | Se queda en Google. No se crea ningún registro. |

- Un registro sin inicio no recibe evento. Sin fin, el evento dura una hora.
- A Google solo van el título, el inicio y el fin. Piense en lo que pone en el título, por ejemplo nombres de pacientes.
- Un color o una descripción que añada en Google se conserva.
- El workflow no invita a nadie y pide a Google que no envíe correos.

## Antes de empezar

**La tabla.** Necesita cuatro campos. Los nombres pueden ser otros, vea [Sus propios campos](#sus-propios-campos).

| Campo | Tipo |
|---|---|
| `Title` | Texto |
| `Start`, `End` | Fecha con hora |
| `Google note` | Texto |

**El calendario.** Cree en Google un calendario nuevo y vacío. En su configuración, en la parte para integrar el calendario (**Integrate calendar**), copie el ID del calendario.

**Un token para n8n.** Ejecute esto en el servidor. El token se muestra una sola vez y tiene los permisos de la persona cuyo correo escriba al final. Esa persona debe poder ver y cambiar los cuatro campos. Más en [API access](../../en/administration/api-access.md#personal-tokens) (en inglés).

```
docker compose exec panel edablo api-token "Google Calendar" office@example.com
```

**Un secreto.** Genérelo con `openssl rand -hex 32`. Si sus botones ya llaman a n8n, use el `N8N_WEBHOOK_SECRET` de `.env`.

## Configurar el workflow

1. En n8n cree un workflow nuevo, abra el menú **…** junto al nombre y elija **Import**, después el archivo.
2. **Settings**: escriba la dirección de su panel, el número de la tabla, el ID del calendario y su zona horaria, por ejemplo `Europe/Madrid`.
3. **Changed in edablo**: cree una credencial **Header Auth**. Name: `X-EDABLO-Secret`. Value: el secreto.
4. **Read the record** y **Write to edablo**: una credencial **Bearer Auth** nueva con el token.
5. **Changed in Google** y **Removed in Google**: escriba en ambos el ID del calendario y elija su credencial de Google Calendar. n8n explica [cómo crearla](https://docs.n8n.io/integrations/builtin/credentials/google/oauth-single-service/).
6. **Read the event** y **Write to Google**: la misma credencial de Google.
7. Haga clic en **Publish**. Abra otra vez **Changed in edablo** y copie la **Production URL**. n8n empieza a observar Google más o menos un minuto después de publicar, así que haga allí la primera prueba un poco más tarde.

## Que edablo llame a n8n

**Después de cada cambio: un webhook.** En [Workspace → Webhooks](../../en/administration/webhooks.md) añada un webhook a su tabla:

1. **URL**: la Production URL. **Method**: **POST**.
2. Eventos: **Rows created**, **Rows updated** y **Rows deleted**. En **Rows updated** elija los cuatro campos, para que otros cambios no envíen nada.
3. **Custom headers**: nombre `X-EDABLO-Secret`, valor: el secreto.

**O a mano: un botón.** Añada un [botón](../../en/record-card/buttons.md) con la acción **Run webhook (n8n)** y la Production URL. El servidor necesita para ello dos líneas en `.env`, vea [Integrations](../../en/administration/integrations.md#n8n). Un botón envía un registro cuando alguien lo pulsa. No puede avisar de un registro eliminado.

Los registros que ya están en la tabla no se envían solos. Cámbielos una vez o pulse el botón.

## Conviene saber

- Después de eliminar un evento en Google, espere a la nota o a que el registro desaparezca. Si el registro se envía antes, para n8n es un cambio en edablo y el evento vuelve.
- Un cambio produce una o dos ejecuciones en n8n. La segunda ve que ambos lados son iguales y no escribe nada. Por eso no hay un bucle sin fin.
- Use el calendario solo para esta tabla. No convierta los eventos de este workflow en periódicos.

## Conservar o eliminar el registro

Abra el nodo **Compare**. Justo debajo de `FIELDS` está `REMOVED_IN_GOOGLE`. Dice qué ocurre con un registro cuando su evento se elimina en Google:

| Valor | Qué ocurre |
|---|---|
| `'note'` | El valor predeterminado. El registro se queda y recibe la nota. |
| `'delete'` | El registro se elimina en edablo. |

Después del cambio haga clic otra vez en **Publish**. Cualquier otro valor detiene el workflow con un error y no se escribe nada.

Antes de elegir `'delete'`:

- **Más de 5 a la vez no se eliminan.** Si en una ejecución se han eliminado más de 5 eventos, por ejemplo porque alguien vació el calendario, no se elimina ningún registro. Cada uno recibe la nota. n8n mira una vez por minuto, así que si elimina eventos despacio, unos pocos por minuto, sus registros sí se eliminan. El número está en `MOST_DELETED`.
- **Mover cuenta como eliminar.** Un evento que mueve a otro calendario, Google lo comunica como eliminado de este.
- Un registro que ya tiene una `Google note` se queda.
- **El token necesita el permiso de eliminar.** El token de un propietario o diseñador lo tiene. Para cualquier otra persona, **Delete** debe estar activado en una tabla o en un botón de esta tabla que la persona pueda abrir, vea [Permissions](../../en/administration/permissions.md#api-and-tokens) (en inglés).

**Recuperar un registro.** El panel no tiene una lista de registros eliminados. El registro permanece 30 días en la papelera de la base de datos, salvo que la persona que administra su servidor haya puesto otro plazo (`BASEROW_TRASH_HOURS`). Un propietario puede recuperarlo de allí:

1. En n8n abra la ejecución y el nodo **Compare**. `row` es el número del registro.
2. Inicie sesión en edablo como propietario, abra la consola del navegador (F12) y ejecute esto con el número de su tabla y del registro:

   ```
   fetch('/api/trash/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ table_id: 12, row_id: 345 }) }).then((r) => r.json()).then(console.log)
   ```

3. La respuesta `restored: true` significa que el registro ha vuelto con su número anterior. Cámbielo una vez o pulse su botón, y volverá también su evento.

## Sus propios campos

Abra el nodo **Compare**. La lista `FIELDS` de arriba dice qué campo es cuál. A la derecha están los nombres de su tabla.

## Qué se probó

El 26 de diciembre de 2026 con n8n 2.45.7 y un calendario real de Google en la zona horaria Europe/Warsaw: todo lo de la tabla de arriba (con `'note'`), fechas en horario de invierno y de verano, y el número de ejecuciones después de un cambio.

- Los cambios en Google se hicieron mediante la interfaz de programación de Google, no con el ratón.
- Con el calendario real de Google, edablo llamó a n8n con el botón. En una segunda prueba del mismo día, en un edablo recién instalado en un servidor propio y con n8n 2.50.18, el webhook de la tabla envió por sí solo registros creados, cambiados y eliminados. Los tres llegaron en menos de dos segundos. En esa segunda prueba Google era simulado.
- `'delete'` se añadió más tarde el mismo día y se probó con un Google simulado y una tabla real en edablo: un registro, cinco y seis a la vez, un valor incorrecto, la recuperación de un registro y que después no sigue ningún otro cambio. Que Google comunica un evento eliminado se demostró antes, con el calendario real. En esta prueba el workflow lo ejecutó el propio n8n, versión 2.50.18.
- No se probó mover un evento a otro calendario en Google.
- Un cambio en ambos lados en el mismo minuto se probó solo con un Google simulado. Allí se mantuvo el valor de edablo cuando edablo llamó primero.
- No se probó: eventos periódicos, varios calendarios, ni vaciar el inicio de un registro que ya tiene evento.
