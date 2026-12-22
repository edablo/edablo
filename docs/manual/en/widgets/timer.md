<!-- covers: widget:timer -->
<!-- settings: widgets/Timer/Config.jsx, widgets/Timer/EntryList.jsx, widgets/Timer/index.jsx, widgets/Timer/useTimerEntries.js -->
# Timer

The Timer records how long you work. **Start** creates a row and **Stop** saves the end time.

![Timer with today's work entries](../../../screenshots/widget-timer.png)

## When to use it

- To log service, repair or project time.
- To see what was done today.

## Add it

1. Add **Timer** to the page. See [Designer](../designer.md).
2. Choose the **Table** where entries are saved, for example Service work. Each stretch of work is one row.
3. Choose **Start time**, and **End time** or **Duration**, or both.
4. If each person should see only their own entries, add a condition with the current user on the **Filters** tab. See [filters](../designer/filters.md).

## Settings

![The Data Source tab of a timer](../../../screenshots/setup-timer-data.png)

**Data Source**

| Setting | What it does | Default |
|---|---|---|
| **Table** | Where the rows are saved. Changing it clears the fields below. | not set |
| **Start time** | A date field with time. Filled when you press **Start**. Required. | not set |
| **End time** | A date field with time. Filled when you press **Stop**. | not set |
| **Duration** | A duration or number field. Filled with the length when you press **Stop**. | not set |

**Entry details** holds what else is saved with each entry:

| Setting | What it does | Default |
|---|---|---|
| **Note** | A text field for what you do. You can type it before you press **Start**. | not set |
| **Working on** | A link to another table, for example the service job or the machine. | not set |
| **Filter the choices** | Narrows the list of records in **Working on**, for example to open jobs. | none |
| **List today's entries under the clock** | Shows the work of today below the clock. The hint says: **Rows whose start time is today, narrowed by the Filters tab; the total sums them.** | on |

**Display** > **Number unit** is used only if **Duration** is a plain number field. It says what is saved: **minutes** (default) or **hours (2 decimals)**.

![The unit of a number duration field](../../../screenshots/setup-timer-display.png)

Other tabs: **Interactions** has **Open record from an entry** (on) with the record layout. **Filters** and [user filters](../designer/user-filters.md) apply to today's list. [Colours](../designer/colors.md), [buttons](../designer/buttons.md), **Title & frame**, **Access** and **Visible** work as in other widgets.

## On the page

![A running clock and today's entries, with the two stretches of one repair open](../../../screenshots/daily-timer-running.png)

**The clock**

| Control | What it does |
|---|---|
| **Start** | **Start the clock (a row is created now)**. Enter in the note box does the same. |
| **Stop** | **Stop and save the end time**. The duration is filled in too. |
| The bin next to the clock | Use it after a wrong start: **Throw this stretch away (the row is deleted; undo restores it)**. |
| **Start next** | **Note down something else and start it; this stretch is closed then**. Opens a second note box. There, the start button reads **Start this and close the stretch that is running**, and the other one **Keep working on what is running**. |

While the clock runs, you can still change the note and the record you work on.

**Today's entries**

**Today** shows the total time. Entries with the same note and the same record are shown as one line with their number. **Show the single stretches** opens the line and **Hide the single stretches** folds it.

| Control | What it does |
|---|---|
| Click an entry | **Open the entry** in the record layout. |
| Click its times | **Correct these times**. Then use **Save these times** or **Leave them as they were**. Not for the entry that is running. |
| **Do this again** | Starts the clock with the same note and record. |
| **Delete this entry (undo restores it)** | Deletes the row. |
| **Add entry** | **Add a stretch you did not clock**. Type the times from and to, then press **Add**. **Never mind** closes the box. |

### Undo

Ctrl+Z takes back the last step. The undo history in the top bar names the steps of the timer like this:

| Name of the step | What you did |
|---|---|
| **Started timer** / **Stopped timer** | You pressed **Start** or **Stop**. |
| **Switched task** | You used **Start next**. |
| **Changed the running entry** | You changed the note or the record while the clock was running. |
| **Discarded timer entry** | You threw the running stretch away. |
| **Added a time entry** | You added a stretch by hand. |
| **Corrected a time entry** | You changed the times of an entry. |
| **Deleted time entry** | You deleted an entry. |

## Good to know

- A running timer is kept in this browser until you press **Stop**, so a page reload does not lose it.
- The list in **Working on** holds all records of the other table. Use **Filter the choices** to make a long list shorter.
- The list of today shows at most 200 entries.
- People who should use the timer must be allowed to add and edit rows in the table.
