<!-- covers: view:prodtree -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/ProdTreeDisplayCfg.jsx, widgets/ProdTree/WorkView.jsx, widgets/ProdTree/index.jsx, widgets/ProdTree/prodTreeHooks.js, widgets/ProdTree/prodTreeModel.js, widgets/ProdTree/prodTreeParts.jsx -->
# Production tree
A production tree shows parts and assemblies together with the operations they need. It shows what can be started now and what is still waiting.

![Operations grouped by order, with what can start](../../../screenshots/view-prodtree.png)

## When to use it
- You make or repair products from parts, in steps such as cutting, welding and painting.
- The workshop needs to know what to do next.

## Before you start
The table of parts needs these fields:
- a link to the same table that says which assembly a part belongs to,
- for each operation, a field that says the operation applies (it is not empty),
- for each operation, a status field that says how far it is.

## Add it
1. In **Add widget**, pick **Production tree**. See [the designer](../designer.md).
2. Choose the table of parts under **Data Source**.
3. On the **Display** tab, set **Parent field** and **Assembly name**.
4. Under **Operations**, press **Detect** or **Add**. Then check the order of the operations: **Detect** cannot know the order of your work. Move them with **Earlier** and **Later**.

## Structure
![The Structure settings of a production tree](../../../screenshots/setup-prodtree-structure.png)

| Setting | What it does | Default |
|---|---|---|
| **Parent field** | The link from a row to its assembly, in the same table. Required. | not set |
| **Assemblies are rows where** | How to recognise an assembly. **Any row with children**, or a single select field. | **Any row with children** |
| **…equals** | The value that means "assembly" in that field. A row with children is an assembly too. Other rows are parts: they are counted inside their assembly. | empty |
| **Name starts with** | A field in front of the name, for example a project code. Useful on a page with all projects. | nothing |
| **Assembly name** | The name of the assembly. | primary field |
| **…followed by** | A second field after the name, for example the part name after the number. | nothing |
| **…or, when that is empty** | A field used when the second one is blank. | nothing |
| **Project** | The field that groups the work list in **By operation**. Records without a value are under **No project**. | one group |
| **Picture** | An attachment field. Its first file is shown small next to each assembly, and larger when you point at it or click it. | **— none —** |

## Operations
![The list of operations in the order of work](../../../screenshots/setup-prodtree-operations.png)

List the operations in the order the work is done.

| Setting | What it does | Default |
|---|---|---|
| **Detect** | **Finds every field that has a sibling named `<field> status`** and adds it as an operation. Operations named Part order, Material order, Laser cutting, Bending, Cut to size, Turning, Welding, Milling, Drilling and tapping, 3D printing, Galvanizing, Painting and Assembly come in this order with a ready icon; the first two are orders. | |
| **Add** | Adds an empty operation. | |
| **Operation marker** | How operations are marked everywhere: **Icon**, **Colour** or **Icon in colour**. | **Icon** |
| **Finished when the status is** | The status value that means finished. Empty means that any filled status is finished. | empty |
| **Skip rows where** | Rows that match are not counted, and nothing waits for them. Example: parts taken from stock. See [filters](../designer/filters.md). | none |
| **A skipped assembly** | **Greyed container** draws it as an empty card. **Hide, children up a level** does not draw it, and its sub-assemblies move up. | **Greyed container** |
| **A skipped assembly says** | The text on the greyed card. | "Not applicable" |

Each operation has its own line:

| Setting | What it does |
|---|---|
| **Icon** and **Colour** | The mark of the operation. Only the one that **Operation marker** uses is shown. |
| Name | The name on tabs and cards. |
| **Earlier** / **Later** | Moves the operation in the order of work. |
| **Remove** | Deletes the operation from the list. The fields in the table stay. |
| Applies and status fields | The field that says the operation applies, and the field with its status. |
| **Parallel with the operation above** | The operation does not wait for the one above it. |
| **This is an order (a purchase), not shop work** | **A purchase, not shop work: it shows its done / total only and is never marked "can start"**. You can then also pick the fields with the order status and the order number. |
| Person field | The link to the person who does this operation. |

### Order states
Shown when at least one operation is an order. The states say which words in your order status field mean what. Type the values, separated by commas.

![Order states for purchased parts](../../../screenshots/setup-prodtree-orders.png)

| Setting | What it does |
|---|---|
| **Not ordered yet** | Statuses that mean nobody has ordered it. An unknown status also counts here. |
| **Ordered** | Statuses that mean it is on the way. |
| **Delivered, to check** | Statuses that mean it arrived and waits for a check. |
| **Order completed** | Statuses that mean it is finished. |
| **Problem** | Statuses that need attention, such as a complaint. |
| **Back to the defaults** | Brings back the built-in lists. The built-in words are English (In preparation, Ordered, Delivered for checking, Completed, Complaint, **Attention - update**), so replace them if your statuses are in another language. |
| **Counts as done when the order status is** | The operation is finished when all orders of the row have one of these, even if its own status is empty. Empty means only its own status counts. |
| **Ignore orders whose status is** | Such orders do not count, for example cancelled ones. |

## Operation bar, tabs and people
![The operation bar and the status tabs](../../../screenshots/setup-prodtree-bar.png)

**Operation bar** is the row of operations above the list. Each tile can show counters. Tick the ones you want, change their icon and name, and use **Drag to reorder**. On at first: can start, waiting and ticked too early. Off at first: done and total, percent, and in order.

| Setting | What it does | Default |
|---|---|---|
| **First tab** | The name of the tab that shows all operations. | **Everything** |
| **Hide operations with nothing left to do** | Removes finished operations from the bar. | on |
| **Status tabs and person** > **Opens on the status** | The tab that is open at first. | **Can start** |
| **Tab names** | Your own names for the status tabs. Empty keeps the name shown in grey. | empty |
| **Order field words** | Finds the fields next to an order operation by the operation name plus these words: the ending of the sent field (**sent**), the start of the order status field (**Order status**) and of the order number field (**Order number**). | **sent**, **Order status**, **Order number** |
| **Person field prefix** | Finds the person field of each operation by its name: this text plus the name of the operation. The built-in text is **Person - **. | built-in text |
| **Person filter words** | The words of the person filter: its name, the entry for yourself and the entry for nobody. | "Person", "Me", "Unassigned" |

## Layout
![The Layout settings of a production tree](../../../screenshots/setup-prodtree-layout.png)

| Setting | What it does | Default |
|---|---|---|
| **Opens as** | **Simple**: one line for each operation with a bar. **Advanced**: the tree of assemblies. **By operation**: every element that still needs an operation, grouped by project. | **Simple** |
| **Opens on the tab** | The operation that is selected at first. | first tab |
| **Rows in Simple** | **Group by assembly** shows one line for each assembly. **List elements** shows every element on its own line. | **Group by assembly** |
| **Group line** | The text of an assembly line. `{name}` is the assembly, `{count}` the number of its elements, `{elements}` the word below. | `in {name} · {count} {elements}` |
| **Element word (one / many)** | Your word for one element and for many. | "element", "elements" |
| **Group icon** | The icon of an assembly line. | layers |
| **Advanced view drawn as** | **Tree** draws cards joined by lines. **Outline** draws an indented list. | **Tree** |
| **Advanced view on open** | How much is open: **Top assembly only**, **One level open**, **Two levels open**, **Three levels open** or **Everything open**. | **One level open** |
| **A click on an operation lists its records** | Opens the list of records behind an operation. | on |
| **Open records with** | The record layout for a click on a name, a picture or a row. Without it, names cannot be clicked. | not set |
| **Widget height** | **Auto**, **Fixed** or **Fill**. See [widget height](../designer/widgets.md#widget-height). | **Auto** |

The [user filters](../designer/user-filters.md) tab adds more filters for people, such as a project status.

## Example: one work list for all projects
A worker who only mills wants one list for the whole workshop.

1. Add **Production tree** to a page and choose the table of parts of all projects.
2. Set the structure and the operations.
3. Set **Project** to the field that names the project, and **Name starts with** to the same field, so that every line says where it belongs.
4. Set **Opens as** to **By operation**, and **Opens on the tab** to the operation that most people need.
5. On **User Filters**, add a dropdown for the project status with a default, for example In production. Then finished projects stay out of the list.

For the tree of one project, add the same view to the [linked records](../record-card/linked.md) of its card. There, leave **Name starts with** empty.

## On the page
![The tree of assemblies with operations that can start](../../../screenshots/daily-prodtree-advanced.png)

Status tabs narrow the list:

| Tab | What it shows |
|---|---|
| **All** | Every operation, whatever its status. |
| **Can start** | Operations that wait for nothing. |
| **Waiting** | Operations that wait for an earlier one or for a part, and purchases that are not ordered yet. |
| **Ordered** | Purchases on the way. |
| **Delivered, to check** | Purchases that arrived. |
| **Problem** | Purchases with a problem. |
| **Done** | Finished operations. |

- A click on an operation in the bar shows only that operation, in every view. The first tab shows all of them again.
- **Operation**, **Status** and the person filter are in the top row. **Reset this filter to default** undoes your choice. Choices are remembered in your browser.
- If the person filter says **Your account has no row in the people table, so nothing is yours yet**, your login is not linked to a person there.
- The arrow before an assembly is **Expand** or **Collapse**. **Expand all** and **Collapse all** work on the whole tree.
- **Show the elements** and **Hide the elements** open and fold the parts of one assembly.
- In the tree, **Fit to width** makes it fit the screen, and **Actual size** returns to full size.
- **Full page** uses the whole window. **Close the full page** or Esc returns.
- A click on a name is **Open the record**.

### What waits for what
- Inside one part, the operations follow the order of the list in the setup. Two operations that are parallel do not wait for each other.
- The last operation of a part feeds the first operation of its assembly. So an assembly waits until its parts are ready.
- The last operations of a sub-assembly feed the first operation of the assembly above it.

If you change the order of the operations in the setup, you change what waits for what.

### Read a card of the tree
Each card is one assembly. Each line on it is an operation with two numbers, for example 3/5: 3 of 5 rows are finished. The rows are the assembly itself and its parts. An operation that nobody in the assembly needs is not drawn.

| Look | Meaning |
|---|---|
| Dashed frame with a play icon | At least one element can start now |
| Grey with a tick | Everything is finished |
| Plain | It waits for an earlier step. Started and not started look the same. |

- Point at an operation to read what it waits for.
- A closed card says how many parts below it can start, for example "8 parts can start". Purchases are not counted. Without such a text, nothing below can start.
- A click on an operation lists its rows. Each row says its own state: "can start", "done", or "waits for:" with the name of the step. Rows that are not finished come first.

### Read the list By operation
- Each project has a line with its counts, for example "2 can start · 4 waiting". A click folds it.
- In a project, elements that can start come first.
- An element that waits says for what. If that step cannot start either, the line also says what that one waits for, after an arrow.
- A line also shows the value of the operation's own field, for example the contractor, and the number and status of the order if the row has them.

### Purchases
A purchase is finished when the row itself is marked as done, or when its order has a status from **Counts as done when the order status is**. Until then, the status of its order is shown:

| Text | Meaning |
|---|---|
| "not ordered" | There is no order, or it is not sent yet |
| "ordered" | It is on the way |
| "to check" | It arrived and waits for a check |
| "ordered, not ticked" | The order is completed, but nobody marked the row as done |
| "problem" | The order needs attention |

If a status is in none of the lists under **Order states**, it counts as not ordered. Point at the operation: the text "unmapped" names the status, so that you can add it to a list.

## Good to know
- Orders are never framed as "can start". They show their delivery and order state.
- A warning mark means that an operation is marked as done while something below it is not. It blocks nothing. The tab **Problem** lists these elements too.
- Parts that belong to no assembly are in a group called **Parts without an assembly**.
- The tree is only as good as the statuses. If the team marks all operations at the very end, few steps show as ready to start.
- The [PDF](../designer/print-export.md) shows what is open on the screen, with the same counts. The tree is printed as an indented list.
