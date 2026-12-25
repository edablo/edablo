<!-- covers: record:history -->
<!-- settings: widgets/recordWidgets/HistoryWidget.jsx -->
# History

History shows who changed the record, when, and what changed. Old values are struck through, with the new value next to them.

![Three changes of a booking: who made them, when, and the old and new value](../../../screenshots/record-history.png)

## When to use it

- You need to see who changed a price, a date or a status.
- People ask what the value was before.

## Add it

1. In the record layout designer, press **+** and pick **History**.
2. Place and size it as you like.

History cannot be added to a form.

## Main settings

![The setup of the history widget](../../../screenshots/card-history-setup.png)

- **Title & frame**: your own title and description. The default title is **Activity**. The picture shows a card where it was renamed.
- **Access**: which roles see it.
- **Visible**: show it only when the record matches a condition.

## Good to know

- Each entry is marked **Created**, **Updated**, **Deleted** or **Restored**.
- People are shown by name. Only an owner gets their sign-in e-mails.
- The search icon (**Filter activity**) searches the whole history, by person, action, field name and value. **Close filter** or Esc ends the search.
- The history loads 30 entries at a time. Press **Load more** for older ones.
- New changes appear without reloading the page.
- One entry shows up to 10 fields, then tells you how many more changed.
- Changes to fields you may not see show only a lock and **changed**.
- When someone deletes an option of a select field, every record that used it gets an entry: the old value, and **option removed in field settings**. If the deletion is undone, a second entry shows the value coming back.
- Changes made by automation or AI are marked as such.
- Very old entries about creating or deleting may have no details left.
