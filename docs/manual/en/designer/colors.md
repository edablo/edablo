<!-- covers:  -->
<!-- settings: components/TableColorRulesEditor.jsx -->
# Colours

Colour rules mark records that need attention, for example overdue bookings in red. You set them on the **Colours** tab of the setup window. They work in tables, lists, calendars, kanban boards, galleries, timelines and on the cards of a link picker.

![Two colour rules of the table Bookings and the coloured rows behind](../../../screenshots/setup-colors.png)

## Two places for colour

| Part | What it colours | First colour |
|---|---|---|
| **Left border** | A thin line at the left edge of the row or card. | Orange |
| **Background colour** | The whole row or card, in a light shade, so the text stays readable. | Light yellow |

Both parts have their own rules. One record can have a border from one rule and a background from another.

## Add a rule

1. Go to **Colours** and click **Add colour rule** in the part that you want.
2. Open the rule and add conditions. They work as in [Filters](filters.md), including AND, OR and groups.
3. Click the coloured square and choose a colour.

Rules are checked from top to bottom. The first rule that matches wins, and the rest are ignored. Put the most important rule at the top. A rule without conditions does nothing and is marked as inactive.

## Controls of a rule

| Control | What it does |
|---|---|
| **Drag to reorder** | The handle. Move the rule up to make it more important. |
| **Expand rule**, **Collapse rule** | The arrow. Opens or folds the conditions. |
| **Pick colour** | The coloured square. Opens the colours. |
| **Remove rule** | The bin. Deletes the rule. |

In the colour window:

| Control | What it does |
|---|---|
| Colour squares | Ready colours that fit together. |
| **Custom** | Any colour that you choose yourself. |
| **Preview on row** | Shows how a row looks with this colour. |
| **Blinking** | Makes the colour pulse slowly. The hint is **This colour pulses** or **This colour sits still**, depending on the switch. It is off at first. Use it for very few things. |

## Colour by the option of a select

**Colour by single-select** uses the colour of the chosen option. If Status has a green option "Free" and a red option "Repair", the rows take these colours without any rule. Each part has its own choice.

Rules come first. A record that matches no rule takes the colour of its option. When the field is no longer a single select, the panel shows a warning. Choose another field or clear it.

## Copy rules to another widget

1. Click **Copy colour rules**. The rules of both parts are copied.
2. Open the other widget and click **Paste colour rules**. They replace all rules there.

**Copy** and **Paste** here work only in the same browser tab. When you have not copied anything, the button reads **Nothing to paste**, so copy first. If the other widget shows another table, check the conditions, because the fields can be missing.

## Good to know

- Colours use fields that are not shown as columns too.
- The colours also appear in the PDF.
- [Stat tiles](../widgets/stat.md), [badges](badges.md) and subtotals have their own rules, which look at the number and not at a record.
