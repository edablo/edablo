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
2. Click **Get the program for Windows**. The browser saves the file `edablo-copy-<company>.cmd`.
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
| `schema.json` | Tables and fields with their settings, options and formulas |
| `manifest.json` | The list of everything, with row counts and a checksum of each file |

**Not inside:** passwords, two-factor sign-in, tokens and keys, values of password fields, webhook addresses in buttons, public links, automations, the change history. The manifest lists the buttons that lost an address.

## Open a copy

Under **Open a copy** choose the downloaded file and the key file, then click **Open and save**. A copy becomes an ordinary `.zip`, an attachment from the `files-…` folder becomes the original file. You can choose many files at once. `files/index.csv` in the copy says which record each attachment belongs to and its name there. It happens in your browser, nothing is sent. Chrome and Edge write a large copy straight to the disk. Firefox and Safari hold it in memory first, so for a copy of several gigabytes use Chrome or Edge.

It also works without edablo, with the free program [age](https://age-encryption.org):

    age -d -i edablo-key-acme.txt -o copy.zip edablo-acme-2027-01-15-0800.zip.age

## Put a copy back

For a new installation, or when you want tables or pages of an earlier day next to the present ones. To return the values of existing records, use [Recovery](snapshots.md) instead.

**An upload only adds.** New tables are created and nothing you have now is overwritten. A table whose name is taken gets the date of the copy in its name. Pages and the menu go to the draft, so your team sees them after you publish.

1. Under **Put a copy back** choose the downloaded file and the key file, then click **Check the copy**. The browser opens the copy and sends it. The server compares all checksums. Nothing changes yet.
2. Read the preview: whose copy it is, its date, and how many tables, rows and pages it has.
3. A daily copy keeps its attachments apart. Click **Choose the files-… folder** and pick that folder on your computer.
4. Answer the question **Make a copy of the present state before the upload?**
   - **Yes, make it and upload**: a snapshot of the data and the pages comes first. If it fails, nothing is uploaded.
   - **Upload without a copy**: when the company already has data, you confirm it once more.

   In an empty company there is nothing to copy first, so the question is not asked. Click **Upload**.
5. The upload runs in the background, you can leave the page. If it fails half way, everything it added is removed.

Then read the remarks in the report. They name what came in differently or not at all:

- automatic numbers keep their values but become ordinary number fields, password fields are empty
- dates of creation and last change are those of the upload
- people are not created: the report lists who to invite
- notification rules come in switched off, webhook addresses and automations have to be set again
- when this company has other roles than the copy, only owners see the new tables until you choose roles
- settings that point to a table or field that is not in the copy

**Remove what was uploaded** takes away everything the upload added, also what was written into it since. The rest of the company is not touched. You can do it as long as the report is on the page, that is until the next upload.

The opened copy lies on the server only for the time of the upload, at most 24 hours. The key stays in your browser.

Every key that is set, every upload, and every copy made by hand, downloaded or deleted, and every change of the daily copy is written to the audit log.

See also: [Snapshots and Recovery](snapshots.md).
