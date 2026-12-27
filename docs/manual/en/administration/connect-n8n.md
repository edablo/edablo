<!-- covers:  -->
# Connect n8n: a confirmation with one button

This chapter is one complete example. Somebody in the office opens a booking and presses **Send confirmation**. [n8n](https://n8n.io) reads the booking, writes the mail, sends it, and writes back into the booking when it was sent. If the mail did not go out, the booking says so, and why.

You need a [self-hosted edablo](../../../../selfhosted/README.md), your own n8n, and a mail account that may send. The example was tested with n8n 2.50.

![A booking after the button was pressed: the time and the address are in the booking](../../../screenshots/n8n-booking-sent.png)

The customer gets this mail:

![The mail with the dates, the machine and the address](../../../screenshots/n8n-mail.png)

The workflow is one file: [n8n-booking-confirmation.json](../../../examples/n8n-booking-confirmation.json). It has ten nodes and a note with the three things you fill in. There is no password inside.

![The workflow in n8n](../../../screenshots/n8n-workflow.png)

## Before you start

**The table.** The example expects these fields in your table of bookings. The names can be different, see [Your own fields](#your-own-fields).

| Field | Type |
|---|---|
| `Booking`, `Machine`, `Delivery address` | Text |
| `Customer` | Text, or a link to the table of customers |
| `Customer e-mail` | E-mail, or a lookup of the address of the linked customer |
| `From`, `To` | Date |
| `Confirmation sent on` | Date with time |
| `Confirmation note` | Text |

**The server.** In `.env` of edablo, write the host of your n8n and a secret that you make up (`openssl rand -hex 32`). Then restart edablo with `sudo docker compose up -d`.

```
N8N_WEBHOOK_HOSTS=n8n.example.com
N8N_WEBHOOK_SECRET=a-long-random-text
```

**A token for n8n.** On the server run the command below. The token is shown once. It works with the rights of the person whose e-mail you write at the end; without an e-mail, with those of the owner. A person who may only change bookings is the better choice. More in [API access](api-access.md#personal-tokens).

```
sudo docker compose exec panel edablo api-token n8n office@example.com
```

## Set up the workflow

1. Download the file. In n8n make a new workflow, open the menu **…** next to its name and choose **Import**, then the file.
2. **The secret of the button.** Open the node **Button pressed** and make a new **Header Auth** credential. Name: `X-EDABLO-Secret`. Value: the `N8N_WEBHOOK_SECRET` from above.
3. **Your edablo.** Open **Settings** and write the address of your panel. Then open **Read the booking** and make a new **Bearer Auth** credential with the token. Open **Save to the booking** as well: n8n puts the same credential there. Until you open it, the workflow cannot be published.
4. **Your mail.** In **Settings** write the sender. In **Send the mail** make a new **SMTP** credential with the data of your mail account.
5. Click **Publish**. Open **Button pressed** again and copy the **Production URL**.

![The node Button pressed with its Production URL](../../../screenshots/n8n-production-url.png)

## Set up the button

1. In the **Designer** open a booking and add a [button](../record-card/buttons.md) to its card. Call it *Send confirmation*.
2. As the action choose **Run webhook (n8n)** and paste the Production URL. Leave **Wait for result** on: this is how people see that a mail did not go out.
3. Publish the page.

![The action of the button](../../../screenshots/n8n-button-setup.png)

Try it first with a booking that has your own address.

## What happens when something goes wrong

| What happened | What the person sees | What is in the booking |
|---|---|---|
| The mail server refused the mail or does not answer | A window: "The mail was not sent", with the reason | `NOT SENT on`, the time and the reason |
| The customer has no e-mail address | The same window | The same, with that reason |
| The mail was sent, but the booking could not be changed | A window that asks you to write it down yourself | Nothing new |
| n8n could not read the booking, for example with a wrong token | An error message | Nothing new |
| n8n does not answer within 25 seconds | A message that the call was sent and the workflow may still finish | What n8n writes later. Look there before you press again. |

"Sent" means that your mail server took the mail. If it cannot be delivered later, the notice comes to the mailbox of the sender, as with every mail.

If a booking was confirmed before and a second mail fails, `Confirmation sent on` keeps the time of the first one, and the note tells about the second.

![The window when a mail was not sent](../../../screenshots/n8n-booking-not-sent.png)

## Your own fields

Open the node **Write the confirmation**. The list `FIELDS` at the top says which field is which. On the right stand the names in your table. The text of the mail is below it.

The two fields that n8n fills in are named in the nodes **Mail sent** and **Mail not sent**.

The times in the notes follow the time zone of your n8n (`GENERIC_TIMEZONE`, or the settings of the workflow).

## Add a PDF

n8n has no node that makes a PDF. [Gotenberg](https://gotenberg.dev) does it, it is free and runs in a container beside n8n. Start it in the same Docker network, so that n8n reaches it as `http://gotenberg:3000`, and do not open it to the internet.

Put two nodes between **Is there an address?** (true) and **Send the mail**:

1. **Convert to File**, operation **Convert to Text File**. Text Input Field: `html`. Put Output File in Field: `page`. File Name under the options: `index.html`, exactly this name.
2. **HTTP Request**, method **POST**, address `http://gotenberg:3000/forms/chromium/convert/html`. Body: **Form-Data**, one parameter of the type **n8n Binary File** with the name `files` and the input field `page`. Under the options set the response format to **File** and the output field to `confirmation`. In its settings choose **On Error: Continue (using error output)** and connect that second output to **Mail not sent**.

In **Send the mail** add the option **Attachments** with the value `confirmation`. The mail now has the PDF. If the PDF cannot be made, no mail goes out and the booking says so.
