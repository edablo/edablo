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

Stages is in beta, so the **+** menu offers it only on the beta channel. Once it is on a card, it works for everybody, on the beta channel or not. Add it with the **+** button inside a section of the card, then choose the **Stage field** in its setup. It is not offered on forms or in the strip at the top of the card. See [Record card](overview.md).

## Main settings

![The setup of a stage path](../../../screenshots/card-stages-setup.png)

**Stage path**
- **Stage field**: a single-select field. Its options are the steps, in the order you defined them.

**Who may move it**
- Each rule says which role may go from which stage to which.
- The rules belong to the field, not to this widget. They apply everywhere the field is edited, such as table cells and forms.

**Record who and when (optional)**
- **Moved by**: a field that receives the name of the person.
- **Moved at**: a date or time field that receives the moment.

## Good to know

- Screen readers announce the path as **Record stage** with the name of the current step.
- The whole path is always shown. On a narrow screen it scrolls sideways.
- A move is saved at once.
- A move that your role may not make is greyed out.
- With no rules at all, this widget only shows the path. All its buttons stay greyed out. The field can still be changed elsewhere, for example in a table.
- Once there are rules, only the listed moves are allowed. The owner can move to any stage.
