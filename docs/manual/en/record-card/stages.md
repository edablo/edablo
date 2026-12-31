<!-- covers: record:stages -->
<!-- settings: widgets/recordWidgets/StepperWidget.jsx -->
# Stages

Stages shows the record's progress as a row of steps. The current step is highlighted, and buttons below move the record to another step.

![A path of five stages with the fourth one highlighted](../../../screenshots/record-stages.png)

## When to use it

- A record goes through a process, such as booked, confirmed, handed out and returned.
- People should see at a glance where the record stands.
- You want to control who may make which move.

## Add it

Add it with the **+** button inside a section of the card, then choose the **Stage field** on the **Title & frame** tab of its setup. It is not offered on forms or in the strip at the top of the card. See [Record card](overview.md).

## Main settings

![The setup of a stage path](../../../screenshots/card-stages-setup.png)

**Stage path**
- **Stage field**: a single-select field. Its options are the steps, in the order you defined them.
- **No buttons without rules**: while the field has no rules, the path stands without the grey buttons under it. The ready templates have this on.

**Who may move it**
- Press **Add a move** for a rule. Each rule says which role may go from which stage to which. A rule without a target stage is not kept.
- With the first rule, two more are added for you: automations may make any move, and any role may give a new record the first stage. You can change or delete them.
- The rules belong to the field, not to this widget. They apply everywhere the field is edited, such as table cells and forms.

**Record who and when (optional)**
- **Moved by**: a field that receives the name of the person.
- **Moved at**: a date or time field that receives the moment.
- The two fields do not have to be on the card. If one of them cannot be saved, for example because your role may not edit it, the stage still moves and a red line under the buttons says why.

## Good to know

- Screen readers announce the path as **Record stage** with the name of the current step.
- The whole path is always shown. On a narrow screen it scrolls sideways.
- A move is saved at once.
- A move that your role may not make is greyed out.
- With no rules at all, this widget only shows the path. All its buttons stay greyed out, or are not there with **No buttons without rules**. The field can still be changed elsewhere, for example in a table.
- Once there are rules, only the listed moves are allowed. The owner can move to any stage.
