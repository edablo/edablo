<!-- covers: widget:calculator -->
<!-- settings: widgets/Calculator/Config.jsx, widgets/Calculator/index.jsx -->
# Calculator

The Calculator lets people type a few values and see results at once. You write the formulas. Nothing is saved.

![Rental price calculator with inputs and results](../../../screenshots/widget-calculator.png)

## When to use it

- For quick quotes and estimates.
- When people need an answer but no record.

## Add it

1. Add **Calculator** to the page. See [Designer](../designer.md).
2. Under **Data Source**, add **Inputs**, for example "Number of days" and "Daily rate".
3. Add **Results** and write a formula, for example Number of days times Daily rate.

## Inputs

![Four inputs of a calculator: three numbers and one choice](../../../screenshots/setup-calculator-inputs.png)

**Inputs** are the boxes people fill in. Press **Add** for a new one and **Remove** to delete it.

| Setting | What it does | Default |
|---|---|---|
| **Label** | The name of the input. Formulas use it too. | "Input 1", "Input 2" |
| Type | **Number** shows a box for a number. **Choice** shows a list. | **Number** |
| **Default** | The value at the start. | 0 |
| **Min** / **Max** | The allowed range of a number. A value outside it stops all results: "Results need every value within its range." | no limit |
| **Step** | How much the arrows in the box add or take away. | |
| Options | For **Choice**: the values, separated by commas. | empty |

## Results

![The formula of the result Net, with buttons for the inputs, signs and functions](../../../screenshots/setup-calculator-results.png)

**Results** are the numbers the widget shows.

| Setting | What it does | Default |
|---|---|---|
| **Label** | The name of the result. | "Result 1", "Result 2" |
| Formula | Click the buttons to build it: inputs, earlier results, numbers, the signs + - * / and brackets, the comparisons = ≠ < > ≤ ≥, and the functions below. It is checked while you type. "Formula OK" means it works. | empty |
| **Prefix** / **Suffix** | Text before and after the number, for example a currency. | empty |
| **Decimals** | Digits after the decimal point, 0 to 6. | whole numbers without decimals, others with 2 |
| **Number format** | The sign between thousands and before decimals, for example 1,000.00 or 1 000,00. The printed page uses the same. | the usual one in the language of your panel, for example **Comma / period (1,000.00)** in English |

| Function | What it gives |
|---|---|
| if | One of two values, by a condition. Example: `if(field('Days') >= 7, 10, 0)` gives 10 from 7 days on, otherwise 0. |
| and | True when all conditions are true. |
| or | True when at least one condition is true. |
| not | True when the condition is not true. |
| round | The number rounded. |
| abs | The number without its minus sign. |
| greatest | The largest of the values. |
| least | The smallest of the values. |

A result can use results that stand above it.

**Title & frame** holds the title, the frame and **Height** (**Auto** by default, or **Fixed**). **Access** and **Visible** work as in other widgets: see [visibility](../designer/visibility.md).

## On the page

Results change a moment after you type. **Reset** appears after a change and brings back the default values.

## Good to know

- Use a dot for decimals in numbers.
- An empty number box counts as 0.
- The Calculator never writes to your tables and cannot read from them. For a calculated value in each record, use a [formula field](../database/formulas.md).
