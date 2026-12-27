<!-- covers: screen:snapshots, screen:recovery -->
<!-- settings: pages/SnapshotsPage.jsx, components/SnapshotsTab.jsx, components/SchemaDiffModal.jsx, pages/RecoveryPage.jsx, components/RecoveryTab.jsx -->
# Snapshots and Recovery

Snapshots let you look at the past. Recovery brings lost data back.

| | Snapshots | Recovery |
|---|---|---|
| What it is | A read-only copy of your databases | A backup opened next to the live data |
| Who can use it | Owner and designers | Owner only |
| Can it restore rows | Only the owner, with **Also restore data to this point** | Yes |
| Where it exists | Everywhere | Only on an installation we host |

Neither screen can be given to another role. A designer sees all data in a snapshot, like the owner.

## Snapshots

Open **Workspace → Snapshots**. The part is called **Read-only data snapshots**.

![Snapshots screen](../../../screenshots/screen-snapshots.png)

### Take a snapshot

1. Type a label if you like, for example "before price import".
2. Click **New**, the button next to the label.

It works in the background. Take one before an import, a bulk edit or a change of fields. A snapshot holds the rows, the structure, the pages, layouts and settings, and the automations of that moment (without the keys and secret addresses that edablo [recognises](my-copy.md)). Uploaded files are not copied. A restore from a snapshot brings back rows and fields only. The automations of a snapshot come back through [My copy](my-copy.md#automations-after-a-move): download the snapshot as a copy and put it back. A snapshot taken before automations were saved with it holds none, and its copy says so. One snapshot always covers all databases of your company at the same moment.

### Look into it

| Button | What it does |
|---|---|
| **Browse** | **Browse this snapshot**: the whole panel now shows the data of that moment. A banner says so. Nothing can be changed. Only you are in the past, others go on working. |
| **Live**, **Exit snapshot** in the banner, or **Exit** next to the snapshot in the list | **Back to live**: leaves the past and shows the current data again |
| **Structure** | Its tip reads **Structure changes since this snapshot**. It opens **Restore to this point**: first a preview of what a restore would do, then the button. See below. |
| **Download** | Only the owner sees it. Opens [My copy](my-copy.md), where the snapshot becomes one encrypted file. |
| **Delete snapshot** | Removes it after **Confirm**. A snapshot that a restore or an Undo took by itself can be deleted only by the owner, because Undo needs it. If the Undo of a restore still needs the snapshot, the panel names the date of that restore and asks again: after **Delete anyway** that Undo is no longer possible. Nothing can be deleted while a restore or an Undo is running. |

![The page Invoices with the data of a snapshot](../../../screenshots/admin-snapshot-browse.png)

### Restore to this point

**Structure** opens a preview. Nothing changes until you press the button at the bottom. The preview has three parts:

| Part | What it says |
|---|---|
| **What changes** | Each field that differs: **Comes back**, **Removed**, **Type changes**, **Renamed**, **Options** or **Settings**. Tick **Show unchanged** to see the rest. |
| **What you lose or what moves away** | Every field that disappears or converts, with the number of rows that hold a value in it, and where that value goes |
| **What stays** | What the restore does not touch |

A small mark next to a field says what putting it back costs:

- no mark: it comes back exactly, with its original id, and pages that use it keep working. A deleted field still in the trash comes out of it with the values it had when it was deleted, so edits made before the delete are kept.
- *new id*: the field and its values come back under a new id. Pages and layouts that pointed at the old one need fixing. Links of a link field recreated this way do not come back.
- *lossy*: the type is converted back. Values written since that do not fit the old type are removed from the live data.
- *blocked*: the field cannot be restored automatically, and the button is off.

#### A structure restore keeps your rows

**Restore to this point** without the data option brings back the fields only:

- A deleted field comes back with its values.
- A field added after the snapshot is removed. It goes to the trash with its values, so it can come back for some time: 30 days on your own server, unless you changed `BASEROW_TRASH_HOURS`.
- A select field gets its old options back. Options added since stay, so no cell loses its value.
- No row is added, changed or removed. Everything typed after the snapshot stays.

Before anything changes, the panel takes a snapshot of the current state, called "Before structure restore". It keeps every value the restore moves away, also after the trash is emptied.

#### Also restore data to this point (owner)

Only the **owner** can tick **Also restore data to this point**. It is off while the owner is in View-As, and designers never get it. The server checks this too.

Under the option it says **Every row of every table goes back to** the date and time of the snapshot:

- Rows created after the snapshot are removed, by whoever created them.
- Rows edited since go back to how they were.
- Rows deleted since come back.

The preview counts these rows per table and shows a red warning that starts with **Everything entered after** and the time of the snapshot. Ask your team to stop working first. To confirm, follow **Type the company name “** and the name the window shows, exactly, then press **Restore structure and data**.

Tables created after the snapshot are not touched. Tables that exist only in the snapshot are not brought back here: use **Databases**, recently deleted tables. Uploaded files are not part of a snapshot. A file cell that comes back points at the stored file, if it still exists.

A snapshot of the current state ("Before data restore") is taken first.

#### Undo

**Recent restores** at the bottom of the Snapshots screen lists your restores. Click **Undo**: before anything changes, the panel says how many cells go back and in which fields, which cells it keeps and why. **Undo now** runs it.

- Undo of a structure restore puts the fields back as they were just before (names, types, options, settings). A cell gets its earlier value back only if the restore itself changed it (for example a type change converted the value) and nobody edited it since. Every edit made after the restore is kept, and the panel counts these cells under "Cells edited since the restore, kept as they are".
- If a field goes back to an earlier type, an edited value that does not fit that type is emptied in the field. The panel names the field first, and the snapshot taken before the Undo keeps the value.
- Options that are in use are kept, even if the field did not have them before the restore ("options in use are kept").
- A field that the restore brought back goes to the trash again, together with its values.
- Values the panel cannot decide safely are left as they are, and the panel names the field: a restore made before this check existed, a field changed again after the restore, links and formulas.
- Undo of a data restore puts every table back to the moment just before the restore. Rows created after the restore are removed, and edits made after it go back too. The panel says how many rows come back, go back and are removed.

**Every Undo can be taken back.** Before an Undo writes anything, the current state is kept as the snapshot "Before Undo of restore #N". To take the Undo back, restore that snapshot with **Also restore data to this point**. If that snapshot cannot be made, the Undo does not run and nothing changes.

**An Undo needs the snapshot taken before the restore** ("Before structure restore", "Before data restore"). If it was deleted, the Undo says so and changes nothing. If an Undo stops halfway, with the fields back but not the values, click **Undo** again: it finishes the values and does not change the fields twice.

Only one restore or Undo can run at a time. If another one is running, the panel says so: try again when it has finished. Every restore and every Undo is written to the audit log.

### Automatic snapshots

Set how often under **Automatic snapshots** and click **Save**.

| Setting | What it does | Default |
|---|---|---|
| **Off** | No automatic snapshots | Chosen |
| **Hourly** | Makes one snapshot each hour | |
| **Daily** | Makes one snapshot each day | |
| **Weekly** | Makes one snapshot each week | |
| Keep last | How many automatic ones to keep, 1 to 50. The oldest is deleted first. | 10 |

Snapshots you made by hand are never deleted by themselves. You can keep up to 50; then delete one before you make another. Each snapshot needs disk space, about as much as the rows.

**A snapshot is not a backup.** It is in the same database on the same server. For a copy on your own computer use [My copy](my-copy.md).

## Recovery

On an installation that we host this screen is always there. On your own server it is an option that the person who runs the server switches on: `./recovery.sh nightly` for every night, `./recovery.sh minute` for any minute of the last days. See [Recovery in the panel](../../../../selfhosted/README.md#recovery-in-the-panel) for what each level costs in disk and memory. Until it is switched on, the screen is not in the menu. When it is on, the line **Backups of this installation** at the top says the level, since when you can go back, and warns when a backup could not be made. At level `minute` the database keeps 1 GB of its last changes on its own disk, a fixed amount, so that the record of changes has no gap after a large import.

On your own server Recovery brings back **rows**. Pages, users, roles, settings and uploaded files come back with `./backup.sh` and `./restore.sh`, which put the whole installation back. The first backup offers to encrypt itself; keep the key outside the server, because without it nobody can open the backup: see [Backup and restore](../../../../selfhosted/README.md#7-backup-and-restore).

Open **Workspace → Recovery**. Only the **owner** can do it. **Recovery** has the part **Restore data from a backup**. Live data is not touched until you press a restore button.

![Recovery screen](../../../screenshots/screen-recovery.png)

### 1. Open a backup

- **Recovery points** lists the nightly backups. Click **Open** at the last night before the damage. **Refresh** reads the list again.
- Point in time: choose the exact second, for example one minute before a wrong import. It takes longer. The panel shows how far back the history goes (it grows up to one year). Recent days are kept on the server and open fastest; older moments come from the offsite backup copy and take longer. After you choose a second, the panel says which copy it comes from and about how long it takes. If you read "Available again in a few minutes" here, the database was started a moment ago: wait, then click **Refresh**. If the history is not available for another reason, the panel says the reason instead. On your own server at level `minute` the panel shows from when to when you can go back; when the record of changes stands still (a full disk, for example) it says so, and the minutes up to that moment can still be opened.
- Opening a point never changes your live data. It builds a separate copy to look at. Bringing rows, tables or the whole workspace back is a separate step, and it asks you to confirm.

Only one recovery can be prepared at a time. If the panel says that one is already running, wait until it is finished.

The panel shows the steps while it works: **Queued**, **Decrypting the backup**, **Restoring the database copy**, **Replaying to the exact moment**, **Extracting this workspace**, **Cleaning up**. On your own server the second step is **Loading the backup**. If it fails, the reason stays for 7 days. **Dismiss** hides it.

The result is under **Open sandboxes**. A sandbox is a private copy that disappears after 24 hours.

| Button | What it does |
|---|---|
| **Restore rows** | Opens the tables with the differences. **Close** folds them. |
| **Browse** | **Browse read-only**: the whole panel shows the data of the backup |
| **Discard sandbox** | Deletes the copy now, after **Confirm** |

### 2. Find what is lost

Under **Tables** choose a table. Colours mark rows that are lost, changed or added since the backup. A changed row is one of the **Rows present in both, but the data differs**. **Show all** also lists equal rows. The screen shows at most 500 rows.

You can repair a row first. **Edit in sandbox (what-if — live untouched)** opens it and **Save to sandbox** keeps the change in the copy. **Add row** and **Remove from sandbox** also work only in the copy.

### 3. Restore

| Button | What it does |
|---|---|
| Restore to live | Writes the rows you ticked back into the live table. Lost rows return with their old number. Rows that you did not tick stay as they are. |
| **Restore entire table** | The whole table becomes what it was. Rows added since then are removed. |
| **Restore entire workspace to this point** | **Rewind EVERY table to this recovery point**. Type the name that the window asks for and press **Rewind workspace**. Everybody loses the work done since then. **Cancel** leaves everything. |

Always choose the smallest one that solves the problem.

**Links and choices come back too.** A restored row gets its links and its multiple select values again. Two things can be missing, and the message after the restore names them under "Not restored":

- a link to a record that no longer exists in the live data, or an option that was deleted,
- values that an older backup does not contain.

![Choosing lost bookings to restore](../../../screenshots/admin-recovery-rows.png)

### 4. Undo

A snapshot of the live data is taken before each restore. **Recent restores** lists them. **Undo** returns the table or the workspace to the state before the restore. The first click on **Undo** says what it will do, with the numbers of rows, **Undo now** runs it. Undo of rows you picked, or of a whole table, keeps every row somebody edited after the restore and says how many ("Rows edited since the restore, kept as they are"); if the recovery point no longer exists, the panel cannot tell them apart and says so. Undo of the whole workspace also removes rows that were created after the restore. Before every Undo the current state is kept as the snapshot "Before Undo of restore #N", so the Undo can be taken back. Undo is not possible while you are in View-As.

## Which copy for which purpose

| You want to | Use |
|---|---|
| See how the data looked before | A snapshot |
| Bring lost rows back | [Recently deleted records](../database/editor-tools.md#recently-deleted-records), or [Recovery](#recovery) (always there on an installation that we host; on your own server when it is switched on) |
| Try something on a copy that you can change | **Duplicate base** in [Tables](../database/tables.md#menu-of-a-database) |

## Other ways back

- A single wrong edit: Ctrl+Z, or the history of the record.
- A deleted table or field: **Recently deleted** in [Databases](databases.md). The time that is left stands next to it.
- A deleted record: **Ctrl+Z** right after you deleted it. Later, [Recently deleted records](../database/editor-tools.md#recently-deleted-records) in Databases. The time that is left stands next to it.
- A record that is no longer in that list: [Recovery](#recovery) on an installation that we host, or [Also restore data to this point](#also-restore-data-to-this-point-owner), which also takes back everything entered since that snapshot.
- A page: the versions in [Publishing](../designer/publishing.md).
