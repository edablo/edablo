<!-- covers: screen:my_copy -->
<!-- settings: pages/MyCopyPage.jsx -->
# My copy

One file with everything your company has in edablo, on your own computer. Only you can open it.

Open **Workspace → My copy**. Only the **owner** sees it. A designer does not, because the file holds all data, also what roles and hidden fields close.

![My copy screen](../../../screenshots/screen-my-copy.png)

## First, your key

A copy is locked with a key. The key is made in your browser and saved on your computer as the file `edablo-key-<company>.txt`. edablo never receives it.

1. Type your password, and the two-factor code if you use one.
2. Click **Create and save the key**.
3. Click **Choose the saved key file** and pick the file that was just saved. This checks that you really have it.

**If you lose the key file, nobody can open your copies, and we cannot help.** Keep it in a safe place, not next to the copies: a password manager or a USB stick in a drawer.

**New key** replaces it, for example when somebody else has seen the file. New copies open only with the new key. Keep the old file for the older copies. Every owner gets an e-mail when a key is set.

## Make and download a copy

1. Click **Make a copy now**. It works in the background, you can close the page. With many attachments it can take an hour.
2. When it is ready, the person who clicked gets an e-mail with a link to this page. If the copy could not be made, the e-mail says why. On your own server this needs [e-mail to be set up](../../../../selfhosted/README.md); without it, come back to the page.
3. Click **Download**. If the download breaks, the browser can continue it.

The server keeps the newest copy, and the daily ones, for 7 days. **Delete copy** removes it earlier. Copies of different companies are made one after another, so yours may wait for its turn.

To copy an earlier moment, open **Workspace → Snapshots** and click **Download** next to a snapshot. Then click **Make a copy from the snapshot of** and its date. Some snapshots hold data only, without pages and settings: older ones, and those made while the pages could not be read. The list says so. Attachments are always the files that are on the server now.

## Every day, by itself

edablo can make a copy every day, and a small program on your Windows computer downloads it. You set it up once.

1. Under **Every day** tick **Make a copy every day at** and choose the hour.
2. Click **Get the program for Windows** and type your password, and the two-factor code if you use one. The browser saves the file `edablo-copy-<company>.cmd`.
3. Open that file on the computer that should keep the copies. Windows may warn about a file from the internet: choose **More info**, then **Run anyway**.
4. Press Enter to accept the folder, or type another one. The program downloads the newest copy at once.
5. Delete the `.cmd` file. The program has its own copy of it.

From then on the program checks every 3 hours while you are signed in to Windows. A computer that was off gets the copy when it is on again. A broken download goes on from where it stopped.

In the folder you find:

- one `.zip.age` file per day. The 30 newest stay, older ones are removed
- a folder `files-…` with all attachments, each in its own encrypted file. Only new ones are downloaded, so the daily copy stays small. After **New key** they come again, into a new folder
- `log.txt`, with what was downloaded and when

The program can only download copies. It cannot read or change anything else in edablo, it does not need your key, and it cannot open the copies. The list under the button shows each program and its last contact. **Stop this program** cuts it off, for example when the computer is lost. To remove it from a computer, open the `.cmd` file again and type `R`.

When no copy was downloaded for 3 days, every owner gets an e-mail. Between 2:00 and 4:45 (Warsaw time) no daily copy starts. A copy set for that time is made right after.

## What is inside

| Folder or file | What it holds |
|---|---|
| `README.txt` | What is in this copy, and what is not |
| `data/` | Every table twice: `.csv` for Excel, `.jsonl` with every id for putting the data back. Comments too |
| `files/` | Attachments. `index.csv` says which record each one belongs to |
| `interfaces/` | Pages, record layouts, forms, the menu: the version your team sees and the draft |
| `settings/` | Roles, access rules, users, notification rules |
| `automations/` | Every automation: its trigger, all steps in order, branches, loops, conditions and formulas. It is the version the editor shows, with the newest edits |
| `schema.json` | Tables and fields with their settings, options and formulas |
| `manifest.json` | The list of everything, with row counts and a checksum of each file |

**Not inside:** passwords, two-factor sign-in, tokens and keys, values of password fields, webhook addresses in buttons, public links, the change history, the run history of automations. The manifest lists the buttons that lost an address. An address somebody typed into a record or a formula stays in the tables.

**Automations are inside without their secrets.** Left out are: the address of an **Incoming webhook** trigger, headers such as `Authorization`, a webhook address, keys in an address or in query and form fields, passwords and tokens in a body or another text, and the key of **Send email (edablo)**. Mail accounts and AI keys are not part of an automation and are not copied. `manifest.json` and `README.txt` list every setting that was left out, by automation and step, without its value.

**edablo recognises a secret by its shape or by the name next to it.** Now and then it takes out an ordinary number that looks like a key; it is on the list, so you can type it in again. The other way round, a secret that looks like ordinary text (a short code, a password inside a sentence) cannot be recognised and stays in the copy. Keep keys in a header of the step, where the value is always left out, and look through the folder `automations/` before you give an opened copy to anyone. The same is true for the automations inside a snapshot.

A copy made from a snapshot holds the automations as they were when the snapshot was taken. A snapshot taken before edablo saved automations with it, or at a moment when they could not be read, holds none: the copy says so in the list, in `README.txt` and in the manifest, and never fills in the automations of today.

## Open a copy

Under **Open a copy** follow the three steps: choose the downloaded file, choose the key file, then click **Open and save**. A copy becomes an ordinary `.zip`, an attachment from the `files-…` folder becomes the original file. You can choose many files at once. `files/index.csv` in the copy says which record each attachment belongs to and its name there. It happens in your browser, nothing is sent. Chrome and Edge write a large copy straight to the disk. Firefox and Safari hold it in memory first, so for a copy of several gigabytes use Chrome or Edge.

It also works without edablo, with the free program [age](https://age-encryption.org):

    age -d -i edablo-key-acme.txt -o copy.zip edablo-acme-2027-01-15-0800.zip.age

## Restore a copy

For a new installation, or when you want tables or pages of an earlier day next to the present ones. To return the values of existing records, use [Recovery](snapshots.md) instead.

**Restoring a copy only adds.** New tables are created and nothing you have now is overwritten. A table whose name is taken gets the date of the copy in its name. Pages and the menu go to the draft, so your team sees them after you publish. Automations come in as new ones, switched off and not published, whatever they were before. An automation whose name is taken gets the date too.

You need two files: the copy and its key. Under **Restore a copy** the page leads you through three steps and marks the one that is next:

- **Step 1, the copy:** click **Choose the copy (.age)**. It is the file you downloaded from this page, or one the Windows program saved. Its name ends in `.zip.age`.
- **Step 2, the key file:** click **Choose the key file**. It was saved on your computer when the copies were set up, as `edablo-key-<company>.txt`. A copy opens only with the key that was in use when it was made.
- **Step 3, check and restore:** click **Check and continue**. The browser opens the copy and sends it, and the server compares all checksums. Nothing changes yet.

A chosen file shows its name with a tick. When you choose the wrong kind of file, for example the key in place of the copy, the page says so at once. While something is missing, the button is off and the line next to it says what.

After the check:

1. Read the preview: whose copy it is, its date, and how many tables, rows, pages and automations it has. A copy made before automations were part of it goes in as before, and the preview says that it holds none.
2. A daily copy keeps its attachments apart. Click **Choose the files-… folder** and pick that folder on your computer.
3. Answer the question **Save the present state before restoring?**
   - **Save the present state and restore**: a snapshot of the data and the pages comes first. If it fails, nothing is restored.
   - **Restore without saving**: you confirm it once more.

   In an empty company there is nothing to save first, so the question is not asked. Click **Restore this copy**.
4. Restoring runs in the background, you can leave the page. If it fails half way, everything it added is removed.

Then read the remarks in the report. They name what came in differently or not at all:

- automatic numbers keep their values but become ordinary number fields, password fields are empty
- dates of creation and last change are those of the restore
- people are not created: the report lists who to invite
- notification rules come in switched off, webhook addresses in buttons have to be set again
- when this company has other roles than the copy, only owners see the new tables until you choose roles
- **What a role sees** is switched on if the copy had it on and nobody here would see less by it; otherwise the report says to switch it on in Workspace > Roles
- settings that point to a table or field that is not in the copy
- filters and row rules that picked a record which is not in the copy. Such a row rule is not set, and only owners see its table until you set the rule again

**Remove what was restored** takes away everything the restore added, automations too, also what was written into it since. The rest of the company is not touched. You can do it as long as the report is on the page, that is until the next restore.

## Automations after a move

Automations come in last, after tables, rows and pages. Count up to ten seconds for each one: ten automations take one to two minutes, on a small server more. The page shows how many are done, and everybody else can go on working meanwhile.

After a restore the report has a part **Automations**. It says how many came in and lists each one with a link and with what you have to fill in. Nothing runs yet: no mail was sent, no other program was called, no schedule is counting.

1. Click the name of an automation in the report. It opens in the editor. You also find all of them in **Workspace > Automations**, each marked as a draft.
2. Fill in what the report lists for it:
   - **Header, query field, form field, body, address**: a key, token or password was there. Enter it again.
   - **This trigger has a new address**: an **Incoming webhook** gets a new secret address on every installation. Copy it from the trigger and give it to the program that calls the automation.
   - **Choose the mail account again**: for **Send email** with its own mail server.
   - **Choose the table, set the fields again, choose the option again**: the step used something that is not in the copy. The step is there, the setting is empty. It never points at another table.
   - **Limited to a view**: views are not in a copy. Set a filter in the step instead.
   - **Its settings were not accepted**: edablo checks every step of a restored automation the same way as when you save it by hand. A step that did not pass, for example an address inside the server's own network, is there but empty.
3. **Send email (edablo)** needs nothing: it got a new key by itself.
4. Run a test: **Test run** for a table trigger, **Run now** for a schedule. Look at the result in **History**.
5. Click **Publish**. Only now does the automation run by itself.

**Do not let the same automation run on the old and on the new server.** Both would send every mail and make every change twice. Before you publish on the new server, pause or delete the automation on the old one, or switch the old server off. The same holds when you restore a copy into the same company: the automation it came from is still there and still running, so publish the restored one only if you want it twice.

An automation that was published on the old server comes in with its newest edits. They can be newer than the version that ran there: edablo cannot read the running version out of the automation engine. The report says so for each such automation. Check it before you publish.

The opened copy lies on the server only for the time of the restore, at most 24 hours. The key stays in your browser.

Every key that is set, every restore, and every copy made by hand, downloaded or deleted, and every change of the daily copy is written to the audit log.

See also: [Snapshots and Recovery](snapshots.md).
