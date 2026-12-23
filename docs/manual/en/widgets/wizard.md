<!-- covers: widget:wizard -->
<!-- settings: widgets/Wizard/Config.jsx -->
# Multi-step form

A Multi-step form splits a long form into steps. When the last step is sent, a new record is created.

![Booking form in four steps](../../../screenshots/widget-wizard.png)

## When to use it

- For long entries such as bookings or requests.
- To guide people who fill in a form only now and then.

## Add it

1. Create a form with several sections. See [forms](../designer/forms.md).
2. Add **Multi-step form** to the page. See [Designer](../designer.md).
3. Choose the **Table** and the **Form**.

## Settings

![The Data Source tab of a multi-step form](../../../screenshots/setup-wizard-data.png)

| Setting | What it does | Default |
|---|---|---|
| **Data Source** > **Table** | Sending the form creates a row in this table. | not set |
| **Data Source** > **Form** | Which form to use. **Default form** is the standard form of the table. If the table has no forms, the list reads **— no forms yet —**. | **Default form** |

**Title & frame**, **Access** and **Visible** work as in other widgets. See [widgets](../designer/widgets.md) and [visibility](../designer/visibility.md).

Fields, required values, default values and texts are set in the form itself, not here. You shape forms in the window **Record layouts and forms**: open it with **Manage layouts** in a widget setup, or from **Workspace → Databases**. See [Record layouts](../designer/record-layouts.md).

## On the page

- Each section of the form is one step. The section title names the step. A section without a title is called "Step 1", "Step 2" and so on. An empty section is an empty step, so delete sections you do not need.
- **Next** checks the required fields of the current step. **Back** returns to the step before.
- On the last step, **Create** sends the form and **Clear form** empties it. After sending, the form is empty again and starts at the first step.

## Good to know

- A form with one section has only one step.
- If somebody leaves the page before the last step, nothing is saved.
- To give the form to people without an account, use a [public link](../designer/forms.md#public-links).
