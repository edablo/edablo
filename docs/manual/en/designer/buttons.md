<!-- covers:  -->
<!-- settings: components/widgetConfig/ButtonsTab.jsx, components/widgetConfig/ButtonBarEditor.jsx, components/widgetConfig/SetValuesFields.jsx, components/widgetConfig/AlsoSetFields.jsx, components/widgetConfig/UrlActionFields.jsx -->
# Buttons

A button starts an action with one press: it opens an address, calls another system, opens a form, deletes the record or fills in fields. You set up buttons on the **Buttons** tab of the setup window.

![The button Take back on a booking card sets two fields and asks for confirmation](../../../screenshots/setup-buttons.png)

## Where buttons can stand

| Place | Good for |
|---|---|
| Above a table widget | Actions for the whole page, or for the rows that people select |
| Header of a page section | Actions for a group of widgets. They are hidden while the section is folded |
| [Text](../widgets/text.md) widget | A button below an explanation |
| Header of a section on a record card | Actions for the open record |
| [Buttons](../record-card/buttons.md) widget on a record card | A row of actions for the open record |

## Add a button

1. Open the setup window of the place and go to **Buttons**. In the Buttons widget of a record card the list is already open, in **Title & frame**.
2. Click **Add button**. It starts with the name **New button**, so type your own.
3. Choose an **Action** and fill in its settings.
4. Click the button in **Live** after you publish, or in Designer to try it.

In the list, drag the handle to change the order and click a row to open it. The coloured dot shows the colour. An icon with the hint **Shown only for records that match a condition** marks a button that is not always there.

## Settings of every button

| Setting | What it does | Default |
|---|---|---|
| Icon and label | What people see. | **New button**, no icon |
| **Visibility** | **Visible** puts the button in the bar. **In dropdown** moves it into the menu with more actions. **Hidden** switches it off for everybody, and the server refuses it too. | **Visible** |
| **Colour** | **Default** (grey), **Orange** (the main colour of your panel), **Blue**, **Green**, **Red**, **Purple** or **Dark**. Use red for actions that remove something. | **Default** |
| **Roles** | Who sees the button. The hint is **Roles that see this button**. The server checks it again at every press. | All roles |
| Show when | Only on record cards. **Always** shows the button on every record. **Conditional** shows it only when the record matches, for example Status is Out. | **Always** |
| **Action** | What the button does. See below. | Open URL |
| **Ask for confirmation** | Opens a question before the action runs. | Off; on for Delete record |
| **Confirmation message** | The text of the question. | "Are you sure?" |

About **Show when**: for **Set field values**, **Create record (form)** and **Delete record** on a record card the server checks the condition again when the button is pressed, and the condition of the section the button stands in. Three things only tidy the screen: a condition based on a number of records, the condition of a section on a page, and any condition of an **Open URL** or webhook button. To say who may press a button, use **Roles**. In Designer every button is visible, so that you can edit it. If the condition cannot be checked because its field is gone, the button is shown.

About the message: an empty line starts a new paragraph. Put `**` around words to make them bold. A bold first line becomes the title of the question.

## Who may press may do all that the button does

A button is a permission for one small action. Whoever sees it and may press it can do everything it does, also when a field is locked for their role. A button with chosen **Roles** works for these roles. A button for **All roles** works for everybody who sees it.

Example: only Office may edit the field Status. You add the button **Picked** for the role Stores, which sets Status to Picked. Stores can now set Picked with the button, and nothing else: typing in Status is still refused.

- This holds for **Set field values**, with its linked records, and for **Create record (form)**, for the fields on that form.
- As soon as a button gives a role more than it has by hand, you read it under **Roles**, for example: *Everybody who sees the button "Picked" can change Status with it, although the field is locked for Stores.* It is only information: nothing has to be confirmed. If you build with Claude or another AI, its answer says the same sentence.
- The person must see the record, and every linked record that the button changes.
- Required fields, unique values and the allowed steps between stages still count. Only the question "may this role do it" is answered by the button.
- The history of the record names the person and the button.
- By hand, through the API and with a token the field stays locked.

**One rule for every button.** It does not matter when the button was made. So look at **Roles** when a button writes a locked field: with **All roles**, everybody who sees the button can change the field with it. To narrow it, choose the roles and publish.

On your own server, a command lists every published button that lets a role change a locked field: see [Buttons that open a locked field](../own-server.md#buttons-that-open-a-locked-field).

## Arrange the bar: dropdowns and groups

On section headers and record cards you can build menus.

![A bar with the button New booking and the dropdown Documents, which has two groups](../../../screenshots/setup-button-bar.png)

| Control | What it does |
|---|---|
| **Add dropdown** | Adds a menu to the bar. The hint says **A dropdown button on the bar, with its own label, icon and groups**, which is what you get. |
| **Text on the dropdown button** | The name of the menu. You can add an icon. |
| **Buttons in this dropdown** | The list of buttons in the menu. Drag buttons into it. |
| **Add group** | Adds a heading inside the menu. The hint says **A named section of this dropdown -- drag buttons into it**, and the group needs a name of its own. |
| **Group heading in the dropdown** | The text of the heading. Two groups in one menu cannot have the same text. |
| **Buttons in this group** | The list of buttons under this heading. |
| **Remove the group (its buttons stay in the dropdown)** | Deletes only the heading, not the buttons. |
| **Remove the dropdown (its buttons stay, back on the bar)** | Deletes only the menu, not the buttons. |
| **Place** | In the settings of a button: **On the bar**, or **In dropdown:** and the name of a menu, to move it without dragging. |

Each button in a menu keeps its own roles and its own condition. A menu in which a person sees no button is not shown.

## Action: Open URL

Opens an address. Addresses of other websites open in a new tab. Addresses of your own panel open in the same tab. Only addresses that start with `http://` or `https://` work.

**Address** says where the address comes from:

| Choice | What you fill in |
|---|---|
| **Fixed address** | **URL (opens in a new tab)**: the same address for everybody. |
| **From a field of this record** | **Field holding the address**: the button opens what stands in this field. The list starts with **Choose a field…**, and works best with a URL field. |
| **Template with record fields** | **Template ({field_N} = that field of this record)**: an address with gaps. Pick a field to insert its gap, for example `https://maps.example.com/?q={field_12}`. The server fills in the value of the open record. |

- The last two work only on record cards, because they need a record.
- Values are made safe for an address. For a linked record, the number of the first linked record is used. For a select, the name of the option.
- **Open the card at section (id, optional)** adds the section at which a record card opens. Use it when the address leads to a record of your panel.
- If the field is empty, people read "This record has no address for this button" and nothing opens.

## Action: Run webhook (n8n)

Calls a workflow in n8n, for example to create a contract or to send a message. [Connect n8n](../administration/connect-n8n.md) shows one from start to finish.

| Setting | What it does | Default |
|---|---|---|
| **Production webhook URL (fired on every real press)** | The address from the Webhook node in n8n. | Empty |
| **Method** | **POST** sends the data in the body. **GET** sends it in the address. It must be the same as in n8n. | **POST** |
| **Wait for result** | On: the panel waits up to 25 seconds and shows the answer or the error. If no answer came by then, it says that the call was sent; the workflow may still finish. Off: the panel says at once that the call was sent. Nobody sees an error. | On |
| **Play test** | Sends test data to n8n, so that you can build the workflow. Only designers can use it. | |
| Test URL override | The address for the test, if it differs. Leave it empty in most cases. | Made from the address above |

How to test:

1. In n8n, open the workflow and click "Listen for test event". The hint of the button reminds you: **Fire the n8n TEST webhook (/webhook-test/…). Arm 'Listen for test event' in n8n first.** Without this step n8n does not listen.
2. Click **Play test** in the panel. While it runs, the button reads **Testing…**, then you see the answer.
3. If you read **No test URL — not an n8n /webhook/ URL, set an override below**, the panel cannot make the test address. Type it yourself. With the mouse over it you read **Not an n8n /webhook/ URL — set an override below**.

What is sent: the names of the page, widget and button, the table, the person and the role, the time, and on a record card also the number of the record and its fields. The test has the same data and one extra mark that says it is a test.

Rules of the server:

- The address must start with `https://`.
- The address uses the standard port, without a user name or password in it, and has no spaces or backslashes. Write a space as `%20`.
- The n8n server must be on the list of allowed servers. The person who runs your edablo server keeps this list. See [Integrations](../administration/integrations.md).

### The result window

When the workflow answers with a description of a window, edablo shows it instead of a short "Done" message. It can hold a title, lines of text, small tables and one download link. It stays open until you close it with its button or with Esc; a click outside does not close it, so a summary cannot vanish by accident. The link opens only if it starts with https. All text is shown as plain text. The size is limited: 50 lines, 10 tables, 500 rows and 12 columns per table.

## Action: Create record (form)

Opens a form for a new record.

| Setting | What it does |
|---|---|
| **Table (where the record is created)** | The table. The list starts with **Select table...**, and any table of your workspace can be used. |
| **Form** | The form to open. Without a choice the button opens nothing. **+ New form** makes a new one and opens the designer of forms. |
| **Manage forms** | The icon with two sliders. Opens all forms of the table. |

On a record card, the form can link the new record to the open one. See [default values in forms](forms.md#fields-of-a-form).

## Action: Set field values

Writes prepared values into fields. One press can do what would take several clicks: set Status to Returned and the return date to today.

1. Click **Add field** and choose a **Field**. You can use text, number, date, checkbox and single select. Other fields are grey and say why.
2. Choose the **Value** that the button writes into it.
3. Repeat for other fields. The cross **Remove this field** takes one out.

| Value | What is written | Offered for |
|---|---|---|
| **A fixed value** | What you type or pick. | All |
| **Checked**, **Unchecked** | Sets or removes the tick. | Checkbox |
| **— clear the field —** | Empties the field. | Single select |
| **Today (when pressed)** | The day of the press. | Date |
| **Tomorrow (when pressed)** | The next day. | Date |
| **Next Monday (when pressed)** | The first Monday after today. On a Monday it is a week later. | Date |
| **In one week (when pressed)** | The day 7 days later. | Date |
| **1st of next month (when pressed)** | The first day of the following month. | Date |
| **In one month (when pressed)** | The same day next month. If that day does not exist, the last day of the month: 31 January becomes 28 February. | Date |
| **Next Friday after the current date (extend)** | Takes the date that is in the field and moves it to the following Friday. If the date is empty or in the past, it counts from today. Press it every week to extend a rental. | Date |
| **One week after the current date (extend)**, **Two weeks after the current date (extend)**, **Four weeks after the current date (extend)** | Takes the date that is in the field and moves it by whole weeks, so a Friday stays a Friday. If the date is empty or in the past, it counts from today. | Date |
| **The value of another field** | Copies a field of the same record. Pick it under **Copy from**; it can be a formula. **no field of this kind** means that the table has no other field of the same kind to copy from. Example: *Paid* takes the value of *Amount*. | Number, text, date |
| **Now (when pressed)** | The date and the time of the press. Use it for a date field with time. | Date |
| **The person who pressed it** | The login of the person. | Text |

- Dates use the clock of the server. Weekends and holidays are not skipped.
- People do not need the right to edit the fields: see [Who may press may do all that the button does](#who-may-press-may-do-all-that-the-button-does).
- One press is one step for **Ctrl+Z**, for the person who pressed, within 24 hours. If somebody changed one of the records since, nothing is taken back and you read why.

### For selected rows of a table

On a table widget the same action works on the rows that are selected.

1. Add the button to the table and choose **Set field values**.
2. People select rows with the boxes at the left edge. The button is in the bar that appears.
3. One press changes all selected rows, at most 200. With more rows the server refuses and nothing changes. A value that counts from the current date uses the date of each row: ten orders with ten different end dates each get two weeks more.

### Also set in linked records

On a record card the same press can change the records that this record links to. Example: **Back now** on a hand-over writes the return time, sets the booking to Returned and the machine to Available.

1. Below the fields of the button, click **Add linked record** and choose the link in **Records linked in**.
2. Click **Add field** and choose the field and value for the linked record.
3. Repeat for other links. The bin **Remove this link** takes one out.

The person who presses must see those records. The server checks every linked record first. If one is not allowed, nothing changes. **Ctrl+Z** takes back the whole press. At most 50 linked records per link. A [form](forms.md) has the same setting.

## Action: Delete record

Deletes the open record. It is offered only on record cards. The question before it is switched on by itself. A deleted record can be brought back with **Ctrl+Z** or from [Recently deleted records](../database/editor-tools.md#recently-deleted-records).

## What the server checks

A button is more than a picture on the screen. At every press the server reads the button from the saved page and checks:

- The button still exists and is not hidden.
- The person has one of its roles.
- The person sees the record, and the condition of the button is true for it.
- For **Set field values**: the fields still exist, and there are at most 200 rows.
- For webhooks: the address is allowed.

In **Live** the published button counts. In Designer the draft counts.

## Good to know

- There is no limit for the number of buttons, but more than three or four in a bar are hard to read. Use dropdowns.
- While an action runs, its button does not react to a second press.
- On cards, people can also use [quick actions](interactions.md#quick-actions-on-cards): a swipe or a small button on each card.
