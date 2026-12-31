<!-- covers:  -->
<!-- settings: components/automations/RunHistoryPanel.jsx, components/automations/TraceBits.jsx, components/automations/TestRun.jsx -->
# Runs: test, history, repair

Each time an automation starts, edablo keeps a record of it. Here you see what happened and why something failed. The owner and designers can see it.

The records contain real data from your rows, also from fields that are hidden from some roles.

## Test run

Test a new automation before you publish it.

1. Click Save draft. The test uses the saved draft.
2. Click **Test run**. The automation now waits up to 5 minutes.
3. Do the real thing: change a row, or call the address.
4. The result shows on the steps.

While it waits, **stop** ends the waiting without a run.

With a Periodic or a Manual trigger the button is called **Run now**. Its hint is **Run the saved draft once, now**: the draft starts at once, and there is nothing to wait for.

![The result of a test run](../../../screenshots/auto-test-run.png)

**A test does real work.** It really creates rows and sends mails. Use your own address, and a test customer.

## Run history

Click History in the line of an automation. The window **Run history** lists the runs, newest first. The two numbers at the top count the successful and the failed ones.

![A failed run in the history: the HTTP request got no good answer](../../../screenshots/auto-run-history.png)

Click a run to open it.

| Part | What it shows |
|---|---|
| Time and length | When it started and how long it took |
| test | It was a test run |
| **rows left out** | The run ended well, but more rows matched than a list step read. The message says how many it read |
| Message | The error, if there was one. **An email was not sent** gives the reason why the mail was refused. |
| **Steps** | Each step with its result and, if it failed, the message. An HTTP step with an answer like **HTTP 404** does not make the run fail. What a step read or wrote also stands in the editor, see below. |
| **No step details** | This run kept no details of its steps, for example because it stopped before the first one |
| **Triggered by** | The data that started the run. A scheduled run has none. |

In the editor the last runs can also be shown on the steps. Choose a run in the list **Execution trace** there. In the graph, click a step to see what it read or wrote. The colours mean ok, failed, running, **trying again** and skipped. **— off —** hides it. If you changed the automation after the run, the panel says that the steps do not match the current version.

## When a run fails

| What you see | Usual reason | What to do |
|---|---|---|
| A step that compares or calculates is red | A number is empty | Check for empty first with a Router, or give the field a default |
| The mail step is red, and the run failed | The mail was refused. The reason stands in the step: no valid address, an empty subject, or too many mails in one hour | Repair the address. If it may be empty, add a condition "E-mail is not empty" |
| The HTTP step is red, or it shows an answer like **HTTP 404** | The other program is down or refused the key | Open the step and read the answer |
| A row step is red | The row or the field was deleted, or the option does not exist | Choose the table and fields again |
| **rows left out** next to the status | More rows match than the list step may read | Raise **Rows at most** (up to 1000), or add a filter that leaves out the rows that are done, so that the next run takes the rest |
| **Stopped: one run may do at most … steps** | A loop with many rows and many steps. Each row counts once for every step inside the loop. The rows before that point are done | Let the list read fewer rows, with a filter that leaves out the rows that are done, or put fewer steps in the loop |
| No run at all | It is a draft or paused, or the trigger watches another table | Look at the state in the list and publish |
| It runs, but does nothing | No branch of the Router fits | Open the run and look at the data under **Triggered by** |

A failed run is not repeated. Only a single step can be tried again within the run, see [If this step fails](actions.md#if-this-step-fails). In the history each try is a line of its own, and a try that was followed by another one says **retried**. Steps that were done stay done. Repair the automation, publish it, and start it again by changing the row. If it failed for many rows, use a bulk edit on a helper field to start it for all of them.

After many failures in a row an automation can be switched off. It then shows Disabled.
