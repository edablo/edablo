# Changelog

All notable changes of the self-hosted edablo are recorded here, one entry per release.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
version numbers follow [Semantic Versioning](https://semver.org/): MAJOR asks you to do
something when updating, MINOR adds features, PATCH fixes things.

## [Unreleased]

### Added

- **Show on public form** also for the fields a public form cannot edit: links to other records, people, formulas. When it
  is off, a link that updates one record sends neither the name nor the value of the field. Your saved forms keep showing
  these fields until you turn the switch off and publish. New forms, and fields you add to a form, start with it off.
- **Forms**: a field can start with a value of the record the form was opened from (**Default**, **Auto**).
- **Forms**: the value taken from the record a form was opened from can also be a choice, an e-mail address or a phone
  number, and a date can start with **Tomorrow's date**.
- **Timer**: a status of the record in **Working on** can change when the clock starts.
- **Stage path**: **No buttons without rules** shows only the path while nobody may press a button under it. The templates
  have it on.
- **Quick actions on cards**: an action that sets a status can be switched off for chosen values.
- **AI proposals**: when the server is busy and saves only the first steps, the proposal says how many were saved and how
  many were not sent, and **Apply the rest** runs only those.

### Changed

- **Undo messages**: only the last one is shown, and it goes away when you open another page. Ctrl+Z still takes back the
  steps before it.
- **Templates**, for new installations. Warehouse: **Order more** starts with the article and its usual quantity, and
  **Start** is off on a packed order. Construction: material has the date from the supplier, and **Expected** is filled as
  soon as it is ordered. Agency: starting the timer moves a task to **In work**. Construction and agency: **Left for us**
  is on the card only when the work is finished.
  Equipment rental: after **Serious damage** the return has the button **Order the repair**, which writes the service order
  and sets the machine to **In service**; the automation for serious damage does both, too. The page **Service** has **New
  service order**. The sample bookings are named by number and customer, because a booking can move to another machine.
  Retreats: a retreat reads **Full** by itself when its last place is confirmed. After **Confirm** the registration
  offers **Expect the deposit** and **Expect the balance**, already filled in. A finished pick-up can no longer be set to
  **On the way** by mistake.
  Kitchen: ingredients, suppliers and recipes, and a **Shopping list** for the next three days from the planned portions.
  **Change from tomorrow** on a running order leaves the past as it was, and a finished event can no longer be confirmed.
  Production: **Order it** on a missing part makes the purchase, and **Arrived** puts the quantity into the stock and sets
  the part aside. A job reads **Can start** by itself when the one before it is done and no part is missing. An order
  offers only its next steps, and one dragged to **Delivered** stays on the board.
  Property: **New lease** starts with the name, rent and service charge of the unit, an enquiry has **Add as tenant**, and
  a unit that is let no longer offers a lease. Clinic: the note about health data is shown on the form **Booking request**.
- **Buttons** on a record: when the conditions of all buttons of a block say no, the block is not shown. Until now it read
  "No buttons".
- **Picking linked records**: a search that finds only records you have already linked says so.
- **Buttons**: the message after a press reads "Back now: done".
- **Links that update one record** show a locked field only when **Show on public form** is on for it. Until now every
  locked field of the form was shown with its value. If visitors should still see one, turn the switch on and publish.
- **Send email (edablo)**: a line under the text names your company, for example "Sent by Northfield Rental", in the
  panel language of the person who saved the step. Steps saved earlier show only the name until you save and publish the
  automation.
- **Send email (edablo)**: one value from a record in **To** gives at most one address. If it holds more, the mail is not
  sent and the run history says why. You can still type several addresses. Steps saved earlier work as before until you
  save the automation.
- **Clinic template**: dentists and hygienists now also see the patients they have a visit with, not only the ones they
  treat. All other patient records stay hidden. This applies to new installations; an app that is already installed does
  not change.
- **Satellite maps** with Esri: all workspaces of a server share 60,000 pictures a day, at most 5,000 for one, so that
  one workspace cannot use up the free monthly allowance. When the day is used up, maps and printed routes show the
  normal map until midnight instead of an error.
- **Several records are saved together.** This concerns AI proposals and their Undo, the connector, an import that updates
  existing records, moving a bar with its chain on the Timeline, and buttons that set values in selected or linked records.
  Until now they were saved one after another. Rights, rules and history still apply to every record on its own. When some
  records cannot be saved, the panel names them. When Undo cannot cover some of them, the message says which.
  - A table with a switched-on automation that starts from a changed or a new record is still saved record by record, as
    before.
  - **Webhooks:** such a change now sends one event for up to 50 records, all of them in `items`, as bulk edits already did.

- **Installation from one file**: `AI_MONTHLY_LIMIT_USD` in `.env` now works. It must be a number, for example `50`: with
  anything else edablo does not start and says why in its log. Without it there is no limit, as before.

### Fixed

- **Service template**: **Finished** on a visit now also sets the device to **Works**. The checklist fits on a phone.
- **Timer**: after a reload, the note and the record in **Working on** are there again.
- **Buttons on cards**: a double click no longer presses the button of the next card when the first one leaves the list.
- **Lists with a fixed height**: an empty list no longer keeps the space of a full one.
- **A copy of a database**: a table with restricted access starts visible to the owner only, also when another table of
  the database has the same name.
- **Import** that adds and changes records at once: the filter of a link field is checked for every changed record.
- **Large 3D models**: when too many models of your company are waiting, the window says that this one has no place in the
  queue yet.
- **Profile pictures**: at the daily limit the message says to try again tomorrow, not in a few minutes.
- **My copy**: a computer is in the list as soon as its program is downloaded.

## [2.0.0] - 2026-12-31

First published as the beta `2.0.0-beta.1`. How to try a beta, and how to come back to the finished versions: section 6 of
the self-hosted guide.

### Before you update

This version changes who may do and see some things. Look at these points first.

**Somebody can do or see more:**

- **Buttons.** Every button works for everybody who sees it, also when it writes a field that is locked for their role.
  Until now such a press was refused. Open the buttons that **set field values** or **open a form** in Designer. Where
  **Roles** says **All roles** and the button writes a locked field, choose the roles that may do this, and publish.
  - To find them, ask the new version. It only reads, and your panel keeps running. In the installation folder:
    `sudo env EDABLO_VERSION=stable docker compose pull panel`, then
    `sudo env EDABLO_VERSION=stable docker compose run --rm --no-deps -T panel button-rights`. For the beta write
    `EDABLO_VERSION=beta` in both.
  - After the update, at any time: `sudo docker compose exec panel edablo button-rights`. With the one-file installation:
    `edablo button-rights` in a terminal of the container `panel`.
- **Row visibility rules with "has none of" the current user** on a link to the People table give the role everybody
  else's rows and the rows where the link is empty. Until now they gave the person's own rows.

**Somebody can do or see less:**

- **Rules and filters with "is exactly" or "has only" the current user** give the rows where the person is alone. A record
  shared with somebody else is left out.
- **New options of a select field** can be added only where **Allow +New value from picker** is on for the field, and by the
  owner and designers. The server checks it now.
- **The picker filter of a link field** also holds from the linked record, for links saved from a record card and for an import.
- **"Editable by roles" on a link field** also holds when the same link is edited from the linked record.
- **Max files** of a file field is checked by the server too. A record that already holds more keeps its files.
- **Show when** of a button on a record card, and of its section, is checked by the server for a button that sets values,
  opens a form or deletes. A condition based on a number of records, and a section on a page, still only decide what the
  screen shows; use **Roles** to say who may press.
- **A duplicated database**: tables that had access settings are first seen by owners and designers only, until you open them.
- With many companies on one server, only its administrator sees the sizes of the server's disks.

**You are asked for your own password** (and your two-factor code, if you use one) when you:

- change how a designer or developer signs in: e-mail, password, new link, two-factor reset;
- take Owner, Designer or Developer from another person;
- add a computer for the daily copies.

**New limits**, far above ordinary use: 700 new route plans a day for one person (`GEO_ROUTE_NEW_DAILY_USER` in `.env`),
10 copies of a database a day, 10 invitations an hour to one address, an hourly number of notification mails per sender and
per company. Two exports started by one person run one after the other.

The files of the installation folder changed: `./update.sh` brings them.

### Added

- **A password on a public link.** Visitors type it before they see the form. You set it when you make the link, and you can
  add, change or remove it later.
- **`./update.sh beta`** takes the newest beta and stays with the betas; **`./update.sh stable`** goes back to the finished
  versions. The one-file installation takes the same two words at the end of its line. The notice in the panel speaks of
  finished versions only, never of a beta.
- **If this step fails**: a step of an automation can be tried again, up to 5 times. It needs Baserow 3 on the server; the
  package brings Baserow 2.4.1, where the setting is not shown.
- **The button field of Baserow** works in tables and on record cards. Its actions run in Baserow, in the name of the person
  who pressed.
- edablo works with Baserow 2.4 and with Baserow 3.0.

### Changed

- **One rule for every button: whoever may press it may do all that it does**, also when a field is locked for their role.
  You lock Status for Stores, give them the button **Picked**, and they can set that one value and nothing else. A button
  with chosen roles works for these roles, a button for all roles for everybody who sees it, old and new buttons alike.
  By hand, through the API and with a token the field stays locked. This holds for buttons that set field values or open a
  form. The button editor says under **Roles** which locked fields a button opens.
- **Preview on a phone or tablet**: a button **Exit preview** closes it, and the arrow back stands beside the device, only
  when there is a page to go back to.
- **Large tables** answer the mouse faster: moving over them draws two rows again, not the whole table.
- **Printing** works with Gotenberg 8 and 9.

### Fixed

Buttons and forms

- A widget's buttons and link controls work on the tables that widget shows, and a linked record shows no buttons that would
  be refused.
- A button that got no answer from the database reads the records again: what was written has its history, its Undo and its
  notifications.
- A public link made from a list of fields stops saving when its author may no longer edit them, and the public links of a
  suspended company rest with it.

Roles

- A row rule "person field is the current user" matches the signed-in account, also when two people share a name.
- AI fill follows the hidden fields of the role and the link field's filter.
- Export switched off, the PDF roles of a record card's linked list and section rules are applied by the server too.
- The page sent to a role no longer carries the titles of its hidden fields in filters and sorts. A pivot column that is not
  visible to a role comes without its numbers, on screen, in exports and in the PDF.
- A field copied with its values keeps the role settings of the original. An assignment notice names a record only to
  somebody who may see it.
- Clinic template, new installations: a practitioner sees no balances and no phone numbers on visits.

Tables, filters and exports

- Exports (CSV, XLSX) and printing no longer stop on an unusual text in one cell. In a CSV, text after a semicolon or a line
  break stays text in a spreadsheet.
- A filter on a text field or a lookup no longer fails on a value that is no number or date, and a very long search ends with
  a message.
- A table's remembered search text no longer passes to another person on the same browser.
- An address that does not exist is shown as not found on the map, no longer as a failure of the service.

Accounts, mails and keys

- Sign-in and public forms: limits are counted per visitor, so one visitor's use does not hold up the others. The sign-in
  form accepts posts from the panel's own pages only.
- An invited person gets no notification mail before the first sign-in. The invitation goes out as before.
- A second account attacked from the same address raises its own alert, at most three an hour for one address.
- Revoking an API key says so when it could not be done, and the key stays in the list. The lists of public links and of
  automation keys show every one that still works; only ended ones are cut off.
- Live windows end by themselves after the person signs out.
- Error reports, developer statistics and the change history keep less: addresses of one-time pages are shortened and
  password values are masked.

Copies, files and AI

- A restore leaves password fields empty, and a duplicated database no longer shows a copy of the user list.
- An upload refused because of the company's daily limit no longer counts for the person.
- Very large photos are printed at a reduced size.
- Large 3D models: when the server runs out of memory, the programs that convert the model are the first to be stopped, not
  the converter service that reports the failure.
- The AI connector takes only a few very large uploads at a time. The MCP server reads no local folder
  (`EDABLO_MCP_FILES_DIR`) when every client sends its own token.

Your own server

- `update.sh` works with Docker Compose 2.20 and 2.21 again. A full disk can no longer cut `.env`, and the way back also
  works for a moving version other than `stable` and for your own copy of the image.
- The one-line update checks the signature of the new image with the checker of the installed version.
- `./update.sh` follows `EDABLO_VERSION` in `.env` when you changed it there.

## [1.4.0] - 2026-12-29

The files of the installation folder changed: `update.sh` is new.

### Added

- **Update with one command**: `./update.sh` in the installation folder backs up, checks the new image and starts it.
  With version 1.3.0 and older, paste the one line from section 6 of the self-hosted guide.
- **The installation from one file updates with one line too**: paste it in a terminal of the server, from any folder.
  It backs up first, keeps your variables and takes the newer compose file. The notice about a new version shows the line.
- A file field can have size limits: **Max size per file** and **Max total size** (MB, next to **Max files**; empty by default).
- **Password change and Sign out everywhere** have a tick box **Also revoke my access tokens** (off by default).
- **A quick action on a card can write down the day too**: next to **Set a value** choose a date field under **Also write
  today into**. One press then changes the status and the date, and **Undo** takes both back.

### Fixed

- **Template gallery on a phone or tablet**: the live preview can be seen again. The details scroll as one page, and **Live preview**,
  **Use this template** and Back stay at the top.
- **Add, duplicate, import and delete** work through a list only where they are switched on in that list, for every role.
  Until now a list where nobody had chosen roles was not strict enough about requests made outside the page. Nothing changes on
  the screen, and you have nothing to set. People can still undo what they have just added.
- **AI connector** (MCP): one long call no longer keeps the other people waiting, and very heavy workbooks are
  read in a separate process.
- **Record history**: a record with an unusually large history opens with its newest entries.
- **Removing a designer**: the "Send email" steps they added get a new key without mail stopping. Users names the
  automations you still have to publish.
- **Storage**: there are now generous ceilings on files added in one day and on snapshots kept by one company, so
  one company cannot take the space the others need. A file listed twice in a cell is copied once on Duplicate.
- **Row rules**: a lookup of any column of a linked row that the role does not see reads "No access".
- **Steadier server under load**: pictures from other websites, code sheets, long route plans and PDF previews have firmer time and memory limits.
- **Ready templates "Simple CRM" and "Orders & production"**: the page **Deals** speaks of deals and lists company,
  stage, value and expected close; the page **Orders** lists customer, status, amount and due date. This holds for
  templates added from now on.
- **Changes through an AI connector** (MCP): `confirm=true` saves only the change that was shown in the preview just before.
- **Pages deleted or taken back through an AI connector**: the menu and the page are compared with the draft as it
  is now.
- **Lists and calendars that offer only Create record** add records through the form.
- **Public links to one record** work while their author sees that record.
- **Two-factor setup** asks for your current password first.
- **Password change and Sign out everywhere** tell you when access tokens of your account stay active.
- **Deleted accounts and changed e-mail addresses**: personal access tokens of the old address are revoked and the
  assistant chats follow the person (or go with the account).
- **Export settings of roles**: the column settings and the **Button visible to** choice of a role now apply to every
  export the same way.
- **Ready templates with roles**: a button on a card or a list is shown only to the roles that may do what it does. Before,
  a role could see a button and get "No access" when pressing it.
  A role that may change only some fields of a table, or only read it, can no longer add, copy, import or delete its
  records through a direct request. This holds for templates added from now on.
- **Form buttons on a list**: a button that adds a record to another table works also when people may not add to the list
  itself. Before, it was refused.
- **Sign-in limits**: they count more evenly, and after an hour without wrong passwords the waiting time starts short
  again.
- **What a role sees**: the menu settings, record history, due-date reminders, lookups of linked names and record
  forms keep to the role's settings.
- **Very large imports** sent at the same time now wait for their turn company by company.
- **File limits**: very large PDF pages are drawn smaller in previews, a restore accepts only a copy of a plausible
  size once unpacked, and a file added from a link is limited to 1024 MB (with the new installation files).
- **Database limit of a plan**: several requests sent at the same time count one after another.
- **Switching to many companies again** after an interrupted attempt sets the operator account to the current owner.
- **Restoring a copy** switches **What a role sees** on again when nobody in the company would see less by it,
  and says so in the report otherwise.
- **Totals that take too long**: the footer and the pivot say so and ask you to narrow the filter.
- **Very long texts and many requests**: cards and calendar entries print at most 1000 characters of one value, and a
  large link picker or many avatar changes in a row wait for their turn.
- **Two-factor sign-in**: you get a mail when the code step of your account starts to wait after wrong codes.
- **Add file from a link**: web pages, SVG and XML files are not copied this way; upload them from your computer.
- **Forms that update a matching record**: a blank required field is refused as for a new record, and only the fields
  of the form are written.
- **Public links**: a value that must be unique is answered with the general "could not be saved" sentence.
- **Files sent through a public link** but never submitted can be removed by the clean-up after one day.
- **Link cells** show "No access" for a linked record that a row rule hides from your role; the link stays.
- **Filters** understand an option whose name contains a comma.
- **Forms** do not ask for a required field that your role is not shown.
- **Restoring a copy**: page filters that call a link field by its name pick the same records too.
- **Installed role templates** get the rules for the other side of their links once after the update, only where no
  rule was set. The access audit lists them.
- **Live updates**: a login with a row rule can hold 60 open streams; beyond that a window refreshes the ordinary way.
- **AI proposals** take at most 200 steps, and preparing a large one no longer pauses other requests.
- **Totals** (footer, tabs, pivot) stop after 30 seconds with a message.
- **A busy server**: large reads, bulk changes, AI buttons and new thumbnails take turns, so other requests keep
  being answered.
- **Pictures**: only the usual picture formats are opened for thumbnails, avatars and print.
- **Very large results have a limit**, far above ordinary use: the text a Text widget builds, a chart with more than a
  million categories by series, and the size of one rollup's filter and aggregation formula. A printed matrix or
  scheduler paints each lane once and shortens a very long card text.
- **Long texts** in a Text widget, an automation step or a page configuration are read in the time their length
  suggests.
- **Restoring a copy**: filters and row rules that picked linked records pick the same records after the restore.
- **Copies and recovered structures**: a slow table copy, a recovered field and a role template on the other side of a
  link keep the access settings you would expect.
- **Restore** (`./restore.sh`): the images and Compose settings of the installation stay as they are, as the version
  already did. On a new server every image the backup names is shown before it runs.
- **A server with several companies**: a recovery leaves the company list and the usage history as they are, and an
  API key reads them but does not change them.
- **Large requests**: very long name lists, filters and file lists are limited, and a repeated sort column counts once.
- **Sign-in**: changes are accepted only from your workspace's own pages. A program that sends the session cookie
  from another address has to use an API token instead.
- **Recovery**: values edited in a restored copy are checked like other edits.
- **Uploaded files**: web page, SVG and XML files are stored as plain files; their name and download are unchanged.
- **Public demo**: sign-ins from one address are paced, and a demo session is always a short one.
- **Password fields** show only whether a value is set, in lists, on records and in exports.
- **Route map**: a tooltip shows a record's text exactly as it is written.
- **Sign-in**: a browser that has signed in to an account before has its own attempt count. The two-factor code step
  waits after many wrong codes in a row. With `EDABLO_TLS=external` each visitor is counted by their own address.
- **Settings and AI proposals**: a table or record number that is not a number is refused.
- **Buttons**: a page and a record card send a person who does not design only what the screen needs about them.
- **Public forms have size limits for one answer and for the files a link takes in one day**, far above ordinary use.
  A link that updates matching records answers a refused change with one general sentence.
- **The ready templates: a person who may add a record can now save the form.** The crew in **Construction and
  installation**, the technician in **Service and repairs** and the studio in **Agency and projects** could open a form
  and not fill in a required field. A project or a site added by somebody who does not see the hourly cost gets the usual
  one, and buttons in lists write down the day, as those on the card do. Workspaces installed earlier stay as they are.
- **What a role can open follows what its pages show** more closely: filter dropdowns, lists on record cards, levels of
  a tree list and the link picker. For a linked table no page leads to, the picker searches record names only.
- **Fields and sections hidden from a role stay hidden** in the settings of a form, in the label of a link and in the
  answer of a timeline move.
- **A row rule that names a person or an option that no longer exists shows no rows** to the role, until the owner
  corrects the rule.

## [1.3.0] - 2026-12-28

### Added

- **The template Warehouse and trade** replaces the simple warehouse template: 16 pages for a firm that buys, stores
  and sells goods, with stock counted from movements, a picking list, scanning, barcode labels and a list of what to order.
  It is also a ready example on the public demo page. Workspaces installed from the old template stay as they are.
- **The template Construction and installation**: 17 pages for a building firm: sites, crews in a calendar, materials, site
  diary, photos, defects, changes, handover and payments, all on one project card. It is also a ready example on the public
  demo page.
- **The template Agency and projects**: 17 pages for an agency or a studio: my day with a work timer, week plan, projects on a
  board, tasks, drafts for the client, extra wishes, hours, budget against hours, enquiries and invoices. It is also a ready
  example on the public demo page, which now has ten.
- **Buttons that always stand on a card.** The quick actions of lists, galleries, boards and trees can now be shown on
  every card all the time, on a phone too (**Show as buttons**: **Always, on a phone too**). The templates use it.
- **The template Service and repairs** replaces the simple service template: 13 pages for a firm that looks after
  devices at its customers, with the technician's day, visits by the hour, a signature on the phone and a PDF report.
  It is also a ready example on the public demo page. Workspaces installed from the old template stay as they are.

### Changed

- **A new number field shows a space between thousands** (1 234,50). Before, it started without a sign. A new
  rollup or count with a condition does the same. Fields you already have do not change, and **Number format** in the field window offers the other ways, also none.
  Columns that an Excel import creates get the space when the numbers have decimals; whole numbers
  stay plain, because they are often years or codes.
- **Every webhook address is read by the same rules**: the standard port, no user name or password, no spaces or
  backslashes (write a space as `%20`). It holds for buttons, table webhooks and the HTTP step of an automation,
  and the message says what to correct. Buttons and table webhooks need https; an HTTP step may also use http.
- **Workspace > Users: actions on an owner's account ask for your own password**, and for the two-factor code
  if you use one: a new invite link, a two-factor reset, a change of the e-mail (your own too) and
  giving somebody the role owner. The API asks for the same when it sets another owner's password. For ordinary users
  nothing changes. Your own password and two-factor sign-in are changed in **Settings > Account**.
- **An invite or reset link ends when the account changes**: a new password, a new e-mail or **Sign out everywhere**.
- **After a switch to many companies you sign in to the operator's panel the way you do at the company**: with the
  same password and the same two-factor code. If the company requires two-factor sign-in, the operator's panel does too.
- **The field a lookup or rollup with a condition shows must be a field of the linked table.** If it is not, the field
  window says so and nothing is saved. An uploaded copy leaves out conditions whose fields are not in the copy and lists them in its report.
- **One answer in a public form can have at most 10,000 characters.** If a text is longer, the form says so at the field.
- **Automations, Send email (edablo) in HTML: values from records are inserted as text.** For a value that holds
  formatting, choose **Insert as HTML** in the step. A step you already have works as before until you save it again.
- **An AI proposal that was started and never finished is closed after an hour** as failed, with a sentence why. Until
  then a person can release it after ten minutes, as before.
- The preview of a very large Excel sheet keeps the page width of the file; smaller ones are still fitted to one page.
  A file that cannot be drawn is tried again after ten minutes, not on every view.
- **Links in the table, on the record card, in a form, an import, a bulk edit and a copy work from one list**: the
  records that the link picker offers. A link that is already there stays.
- **The e-mail column of the People table is filled in by the owner or a designer.** It says which login belongs to
  which person. A change counts at once.

### Fixed

- An e-mail field takes up to 320 characters, and a title or file name built from a template up to 1000. Signing out when you are already signed out records nothing.
- **Settings that name a table or a column are checked more closely.** **What this role sees** lists the tables of your
  workspace only, and saving a rollup with a condition or converting a column keeps the columns that are protected
  elsewhere, with a message that says why.
- **A stat tile with the filter "current user" on a link to the People table counts only that person's records**,
  the same as the table beside it. Before, it counted everybody's. The same holds for the filter of one pivot
  value and for the filter of a linked field in a chart, a pivot and a tree.
- **"Not the current user" on a link to the People table shows everybody else's records**, with the ones where
  the link is empty. Before, it showed the person's own. The window that picks a linked record now also follows
  an option filter with "current user"; before, it offered every record. Row visibility rules did not change.

### Security

- **We recommend this update to everybody who runs edablo on their own server.** After two reviews of the whole code
  we closed several gaps in the checks of input, links, invitations and settings. The entries above say what changes
  for you. We know of no case in which one of them was used. Update as usual: README, section 6.

## [1.2.0] - 2026-12-28

### Added

- The setup page of the one-file installation says when the server has its real certificate, and why the
  browser can still show "Not secure" then: it remembers the warning you accepted. A private (incognito)
  window is free of it at once; your normal one after you have closed the whole browser and opened it again.
- **AI writes the text of a record card.** In the setup of a Text widget on a record card,
  **AI assist** above **Description** turns a request in your own words into a text with
  fields, conditions and functions, or changes the text that is there; **Explain** says in
  words what a text shows. The answer is a proposal, shown for the open record, and nothing
  changes before **Accept**. A field or function that does not exist never reaches the text:
  AI says what is missing. For owners and designers; needs AI switched on. Manual: "Text",
  "Let AI write the text".
- Manual: the chapter **"Your own server, without a terminal"**. Get a server at a provider, start edablo
  on it from one file in the provider's control panel, finish in the browser. README, "Without a terminal".

### Changed

- **My copy: restoring a copy is three numbered steps**: the copy, the key file, then **Check and continue**.
  Each step says what the file is and where you have it, a wrong kind of file is named at once, and the
  button that does the work says restore. "Put a copy back" is now "Restore a copy"; what it does is the
  same: the copy is added next to your data, nothing is overwritten. "Open a copy" has the same steps.
  The snapshot taken first is now named "Before restoring a copy" (older ones are shown under this name
  too), and the messages about a restore that failed are in your language.
- **The panel opens faster**: the first load is about half as large. Tables, record windows, forms and
  dialogs come right after the first drawing, and browsers that take Brotli get smaller files.

### Fixed

- Text on a record card: the **Preview** in the setup shows a location as its address, as the card and the
  PDF do, and no longer as stored data.
- Text on a record card: **Add function…** adds the function to the last value in the text. After a
  condition it no longer writes it into `{{end}}`.
- `./backup.sh --nightly` with a wrong hour (`3:00`) no longer loses the nightly backup you had: everything
  is checked before anything changes.
- `./routes.sh import` works when root has a strict `umask` (077).
- My copy: a refused part of an upload is explained in your language instead of `HTTP 404`.

### Security

- **The images are signed, and you can check it.** The release workflow of the public repository signs
  both images (GitHub build provenance, no key that somebody keeps), and the text of each release names
  their digests. The installer prints the digest of the image; when `cosign` is on the server it also
  checks the signature and stops before anything out of a wrong image runs. `EDABLO_VERIFY=1` checks
  without installing anything, `EDABLO_VERSION=sha256:...` installs exactly one image, `./verify.sh`
  checks an update before you start it. The new files of the folder are needed for `./verify.sh`.
  Manual: "Check what you install".
- **The installer never writes your start password down in clear text.** Until now it stood in `.env` until
  the first start was finished, and stayed there when the installation was stopped, failed, or was only
  prepared (`EDABLO_NO_START=1`). Now `.env` gets only its hash, and that is removed too once the account
  exists. **Did an installation of yours end early?** Run the installer again: it removes a password left in
  `.env`. An older image cannot make the hash; the installer then gives you a one-time link instead.
- **Backups: a key is offered.** The first `./backup.sh` at a terminal, and `./backup.sh --nightly`, offer to
  encrypt the backups, and use the key only after you have shown that you copied it. Without encryption
  a backup holds the secrets of the installation in readable form; that stays possible. Scripts are not
  asked. README, section 7.
- **The one-command installer no longer puts your user into the group `docker`.** Until now it did so
  when it installed Docker, and only said it afterwards. Whoever is in the group `docker` has full
  control of the server. The installer now works with `sudo`, and the commands it prints, the README
  and the manual start with `sudo`. How to use Docker without `sudo`, if you want to, is in the
  README, section 2.1.
  **Installed before?** You are still in the group. To leave it: `sudo gpasswd -d $USER docker`, then
  sign out and in again. If the nightly backup is on, unpack the new files first (below) and then run
  `./backup.sh --nightly 03:00` once more: the backup moves to the crontab of root.
- **You switched on the nightly backup in 1.1.0 or older? Check that it really runs**: look at the end of
  `backups/backup.log`. `Backup written` = it works, nothing to do. `permission denied` or `a terminal is
  required` = it never ran: it was switched on without `sudo` by a user who is not in the group `docker`,
  and the update alone does not repair it. Unpack the new files (README, section 6), then switch it on
  once more, with your hour:

      cd ~/edablo
      ./backup.sh --nightly 03:00

  It asks for your `sudo` password and offers to encrypt the backups.
- `./backup.sh`, `./restore.sh`, `./recovery.sh` and `./routes.sh` work for a user who is not in that
  group: they ask for your `sudo` password once, at the start. What they make still belongs to the
  owner of the installation folder. A backup and its key are readable by that owner only, also in a
  folder whose access rules (default ACLs) say otherwise. **The files of the installation folder changed**: unpack them when
  you update (README, section 6).

## [1.1.0] - 2026-12-27

### Added

- **Recovery in the panel, as an option.** The owner opens a night, or any minute of the
  last days, in **Workspace → Recovery**, sees which rows were lost or changed since, and
  brings back the ones they pick; every bring-back has an Undo. Three levels, set in the
  installation folder: `off` (the default: nothing runs, nothing is stored), `nightly`
  (`./recovery.sh nightly`: a compressed copy of the database every night, 7 stay) and
  `minute` (`./recovery.sh minute`: also every change is recorded, any second of the last
  3 days). No level restarts the database, and the panel gets no access to Docker.
  `./recovery.sh` says what the chosen level costs in disk before it switches on. Recovery
  brings back rows; pages, users, settings and files still come back with `./backup.sh`
  and `./restore.sh`. README, "Recovery in the panel".

### Changed

- Recovery, point in time: "Available again in a few minutes" is shown only when the
  database was started a moment ago; otherwise the panel says why the history is not
  available.

### Updating

- **The files of the installation folder changed** (`docker-compose.yml`, `db-setup.sh`,
  new: `recovery.sh`, `recovery-worker.sh`): unpack them (README, section 6). An
  installation that leaves Recovery off works with the old files too.

## [1.0.1] - 2026-12-27

### Added

- **The one-file installation runs next to Traefik.** Some server providers put this program in front
  of every app, and it holds the ports 80 and 443. `selfhosted/easy/traefik/docker-compose.yml` is the
  same installation for such a server; other apps on it keep working. It needs this version or a newer one.
- The setup page says, while it prepares, that the setup code appears in the log at the end.

### Security

- **Public forms are protected against programs that send them.** The page of the form gets a code that
  works once, for one link and 30 minutes, and solves a small calculation for it; a box that people cannot
  see catches programs that fill in everything. Your own server does it: no other company, no key, nothing
  to set up. Programs that sent data to the address of a form directly are now refused; let them use the
  API. Somebody who has a form open during the update has to load the page again.
- **A limit for each public link and day**, 200 submissions unless you change it (**Max per day**). When it
  is reached, visitors are asked to come back tomorrow, and the owners get one notification.

## [1.0.0] - 2026-12-27

First self-hosted release.

**If you installed from an earlier build:** unpack the files of this folder again
(`selfhosted/README.md`, section 6) and run `docker compose up -d`. The networks changed and
there is a new small service, `print-gate`; your data and `.env` stay as they are.

### Security

- Every service reaches only what it needs. The PDF service reaches nothing at all, not even the
  panel; the MCP server no longer shares a network with the database and Baserow.
- The containers run without the rights they do not use, the panel's program files are read-only,
  and memory has ceilings (`PANEL_MEMORY`, `PDF_MEMORY`).
- `restore.sh` reads the file archives of a backup first and refuses names, links and special
  files that would leave the volume. The database password no longer appears on a command line.
- `backup.sh` and `restore.sh` never run at the same time, and a restore no longer starts the image a
  backup names before you agreed to it.
- The MCP server answers only to the host name in `EDABLO_MCP_ALLOWED_HOSTS`, by default
  `EDABLO_DOMAIN`. Your own proxy serves `/mcp` under another name? Put that name there.
- The installer checks every answer before it writes `.env`, and leaves no copy of it behind.
- `routes.sh` looks into an imported map before unpacking it, tests it without rights and within
  limits, downloads over https only, and never leaves a copy of `.env` behind.
- The included Caddy keeps the secret address of the MCP server out of its log and answers on
  `/mcp` only at the main address. New headers: `Permissions-Policy`, `form-action`.
- A backup does not contain `EDABLO_ADMIN_PASSWORD`, and the log reminds you to clear it.
- A new `.env` has a monthly AI ceiling of 50 USD.

### Added

- **Install with one command:** `curl -fsSL https://edablo.com/install.sh | sh`. The script
  checks Docker and Compose, takes the installation files out of the release image, asks
  five questions (a typed password twice, any printable characters), runs `init-env.sh`, starts everything and prints the address
  and how to sign in. Run again, it only starts the existing installation. No telemetry. The manual
  steps stay in `selfhosted/README.md`. On a server with less than 6 GB of RAM and little or no
  swap it offers to add a 2 GB swap file (`EDABLO_SWAP=1` or `0` answers in advance); how to
  remove it: `selfhosted/README.md`, section 1.

- **My copy.** The owner downloads the whole company (tables, attachments, pages, settings) as
  one file, encrypted with a key that is made in the browser and never reaches the server.
  Workspace > My copy, and **Download** next to a snapshot. Snapshots now also hold the
  pages and settings of their moment. **Every day** does it by itself: the server makes a copy
  at the chosen hour, a small Windows program fetches it and the new attachments, and the
  owners get an e-mail after 3 days without a download. Files wait in `/data/copies` for at most 7 days.
  **Put a copy back** checks a copy, shows what is in it, snapshots the present state and adds
  the tables and pages next to what is there; one click removes them again.
  The person who asked for a copy gets an e-mail when it is ready, or when it could not be made.
  **Automations are in the copy too**, without the keys, tokens, passwords and secret addresses
  that can be recognised in them (a secret that looks like ordinary text cannot);
  the copy lists what was left out. Put back, they come in switched off and not published, and
  the report says what to fill in for each one. Snapshots hold the automations of their moment.
  Manual: "My copy".

- **Encrypted backups of the server, by themselves.** `./backup.sh --new-key FILE` encrypts every
  backup with a key the server does not keep, `./backup.sh --nightly 03:00` makes one every
  night and deletes the old ones, `./restore.sh --key FILE` puts an encrypted one back.

- **Your own AI assistant (MCP).** The image contains an MCP server (compose profile `mcp`):
  Claude Desktop, claude.ai, Claude Code or any MCP client reads and changes records as one
  person, with that person's personal token and within that person's role. With a designer
  token (`edablo designer-token create|list|revoke`, for an owner, always with an end date)
  the assistant also proposes tables, fields and pages. Off by default. Manual: "Connect
  your AI (MCP)" and "Designer token".

- **Attribution on public forms.** A form opened through a public link shows "Built on edablo
  by EDAB Automation" under it. The licence requires it (NOTICE, additional term 1); with a
  commercial licence `EDABLO_COMMERCIAL_LICENCE` in `.env` removes it. The same line in
  **Settings > About** and on the sign-in page now also links to the website.

- **Preview on a phone or tablet.** Next to the mode switch a designer opens the current page in
  the size of a phone or tablet, upright or turned, also as another role. Manual: "Preview on a
  phone or tablet".

- **Help answers from the manual.** The question mark in the top bar opens the whole manual
  for everybody. Owners and designers can also ask a question in any language and get an
  answer with links to the chapters it comes from. Asking needs your Anthropic key. The same
  manual is open to your own AI: `GET /api/docs/search` and `GET /api/docs/page` with a
  personal token. Manual: "Help in the panel".

- Optional rule in **Workspace → Users**: require two-factor sign-in for owners and designers.
  Off by default; API tokens and connectors are not affected. For emergencies on your own
  server: `EDABLO_TWOFA_RULE=off` suspends the rule, `edablo reset-2fa <e-mail>` removes one
  person's lost second step.

- Docker package: the edablo panel, Baserow 2.4.1 and Postgres, started with
  `docker compose up -d`. The first start creates the organisation and its owner account.
- The panel connects to Postgres as its own role `edablo_panel`, which is **not a
  superuser**: it reads and writes the records, and cannot reach the database server's
  files, other roles or other databases. The service `db-setup` creates the role on every
  start (its password lives in the volume `db_secret`, not in `.env`). An installation made
  before this is switched over by the next `docker compose up -d` with the new files.
- **One company or many.** `./init-env.sh` asks. One company is the default. Many
  companies is for a group of your own companies: an operator's panel where you add them,
  each with its own address, database and users. An installation that started with one
  company can be switched later in **Settings → About**; the panel copies the whole database
  to `/data/backups` first and does not switch if that fails. The README says what the licence
  allows.
- Your data in tables, and pages you design in the panel: tables, boards, calendars,
  charts, record forms and layouts, file attachments.
- Users with roles and permissions, invitations, two-factor authentication.
- E-mail over your own SMTP server (Gmail, Microsoft 365, web hosting) or through a
  webhook, with a test button in **Workspace → Integrations**.
- Interface in English, Polish, German, Spanish and Italian.
- AI features on your own Anthropic API key, with an optional monthly cost ceiling
  (`AI_MONTHLY_LIMIT_USD`).
- **Previews of Office files and a 3D view of large STEP files** (optional, off by default):
  the compose profiles `office` and `cad`. Without them the panel says that they are switched
  off and how to change that. Each runs alone, without a way to the internet or the database, and with
  a memory ceiling (`OFFICE_MEMORY`, `CAD_MEMORY`). README: "Previews of Office files and
  large models".
- PDF export and printing (Gotenberg), optional HTTPS with an automatic certificate (Caddy).
- Updates with `docker compose pull && docker compose up -d`; database migrations run at
  start. The owner is told when a newer release exists (optional, can be switched off).
- `backup.sh` and `restore.sh` for the database, the files, the settings and `.env`.
- Optional fixes for Baserow, built on your server (`baserow-patch/`).
- Rollup fields can join the linked values into one text, with a separator. With the image from
  `baserow-patch/` you also choose the order: one or more fields of the linked table.
- **Workspace → Integrations**: which outside services are connected, how to connect the
  others, a test of each one, and the addresses for n8n. Every setting is described in
  `.env.example`.
- `edablo api-token`: a token for another program, such as n8n.
- **Your own route server** (optional): `./routes.sh` builds a road map of the area you choose
  and switches on the included OSRM, so the coordinates of your stops stay on your server. It
  checks memory and disk first, and can take a map built on another machine.
- Licence notices of the third-party software inside (`THIRD_PARTY_NOTICES.md`).
- **Licence: GNU AGPL, version 3 or later** (`LICENSE`, `NOTICE`), with a trademark policy
  for the name and the logo (`TRADEMARKS.md`). **Settings → About** and the sign-in page
  link to the source code.

### Not included

- n8n, self-service recovery from inside the panel.
