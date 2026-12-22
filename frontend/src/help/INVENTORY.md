# Help text inventory — T1112 S1

Hand-reviewed classification of every user-facing explanatory string in
`frontend/src`. This is the migration worklist for S2–S6; it is a snapshot of
2026-08-22 (origin/dev @ d634083a), not a live index.

## Method

Extraction heuristic: sentence-shaped text (≥45 chars, contains a space, ends in
`.`/`!`/`?`) that is either a JSX text node inside an element styled
`text-fg-faint` / `text-2xs` / `text-fg-muted` / `--fg-faint`, or a bare string
literal of the same shape. `DevStatsPill.jsx` excluded (dev-only).

Raw yield: **370 candidates in 143 files.** Every one was read; the counts below
are after hand review, not raw grep output.

| Class | Count | Disposition |
|---|---|---|
| TIP — mechanics, safe to hide behind a trigger | ~170 | migrate (S3/S4) |
| WARN — a wrong choice costs silently | 12 | **stays inline** (S3/S4) |
| STATE — empty state, stale reference, error, permission | ~120 | **stays inline, never a tooltip** |
| DROP — not user-facing help | ~65 | out of scope |

Concentration: `widgetConfig` 92, `fieldEditor` 50, `automations` 23,
`table` 25, everything else a long tail across ~110 files.

## The classes

### WARN — always visible, never hover-only

Text whose absence is discovered through a leak, a blank column or a destroyed
relation. These stay as inline paragraphs even where the surrounding panel moves
to tooltips.

- `fieldEditor/MetaSections.jsx:332` — Visible to roles (security gate)
- `fieldEditor/MetaSections.jsx:345` — Editable by roles (write gate)
- `fieldEditor/MetaSections.jsx:50` — who may add options via "+New"
- `fieldEditor/catalog.js:126,128` — default value: rows inserted by n8n or the
  Baserow API do **not** get it
- `DefaultValuesPanel.jsx:210` — the same fact, second wording (see Duplicates)
- `fieldEditor/optionsPanels.jsx:394,395` — converting a link field permanently
  destroys the relation
- `fieldEditor/optionsPanels.jsx:509` — type change may drop values that do not fit
- `fieldEditor/optionsPanels.jsx:591` — removing an option clears it from records
- `ApiTokensPanel.jsx:598` — rotating a token breaks every n8n workflow (401)
- `widgetConfig/UserFiltersTab.jsx:170` — a dropdown a user cannot see does not
  filter for them **at all**, so they see *more* rows, not fewer
- `RecoveryTab.jsx:518` — a full-table restore deletes rows created after the backup

`UserFiltersTab.jsx:170` is the sharpest case in the codebase: the sentence
describes a security expectation that is the exact opposite of the intuitive one.
It must never be behind hover.

### TIP — migrate to the tooltip surface

The bulk of `widgetConfig` and the display/behaviour half of `fieldEditor`:
calendar scales and event sizing, gallery photo size, kanban swimlanes, pivot
axis filters and metric formats, list levels, chart colour/sort semantics,
master–detail pane widths, link-picker view shapes, button context payloads,
webhook/automation step semantics.

### STATE — inline, never a tooltip

Empty states ("No layouts yet…"), stale references ("Saved widget no longer
exists in this section."), unavailability ("This table has no single-select
field…"), permission notices ("This page is available to workspace owners
only."), transport errors ("Page not saved: connection problem…"). These answer
*why is this empty right now* — the user is already looking at the spot where the
answer belongs, and there is no control to hang a trigger on.

### DROP — not help text

Template-literal fragments the heuristic sliced out of expressions
(`table/EditableCell.jsx`, `TableBody.jsx`, `tableHelpers.jsx`,
`widgets/Kanban`, `widgets/Gallery`, `widgets/Timeline`), inline code comments,
and AI **prompt** literals that are sent to the model rather than shown to a user
(`RichTextAiAssist.jsx:25–28`, `widgetConfig/AiExtractTab.jsx:149`).

## Finding that changes the plan

**The gap is not missing text.** The original premise — that filters, link
filters, grouping, sort, colours, badges and interactions carry no description —
is wrong. They all have one: `GroupSortTabs.jsx:240` (sort),
`ChartSortCfg.jsx:52`, `ChartColorsCfg.jsx:91,114`,
`TableColorRulesEditor.jsx:199,254`, `BadgesTab.jsx:203,254`,
`LinkFilterModal.jsx:59`, `SectionUserFiltersCfg.jsx` (T1142; was
`SectionFiltersEditor.jsx:75`), `InteractionsTab.jsx`
(eight strings).

The real gap is two different things:

1. **Reachability.** The text exists but lives inside a sub-panel the user only
   opens once they already suspect the feature does what it does. Nothing
   announces it from the surface that is visible first.
2. **Per-control granularity.** A section has one paragraph; the four dropdowns
   inside it have none. `UserFiltersTab` describes Remember selection but not
   what an individual dropdown's operator does.

So S5 is not "write descriptions for features that have none". It is "raise
existing section-level text to the controls it actually describes, and give the
first-visible surface a trigger".

## Duplicates — the evidence for a registry

The same fact is already written more than once, in wordings that have drifted:

- **AI search fallback — 3 copies.** `LinkedWidgetConfig.jsx:305` and
  `FieldWidgetDisplayCfg.jsx:375` say "(small per-query cost)";
  `ColumnSettingsPopover.jsx:309` says "(small per-query cost, ~1s)". One of the
  three carries a latency claim the others do not.
- **Owner-only page notice — 7 copies**, one per page: `ApiAccessPage`,
  `AutomationsPage`, `RecoveryPage`, `RolesPage`, `SnapshotsPage`, `UsersPage`,
  `WebhooksPage`.
- **"How rows look in the dialog you pick them from."** —
  `FieldWidgetDisplayCfg.jsx:353`, `LinkedWidgetConfig.jsx:300`.
- **Default value caveat — 2 wordings.** `fieldEditor/catalog.js:128` and
  `DefaultValuesPanel.jsx:210`; the second adds that sending empty text counts as
  filling the field, the first does not.
- **Webhook definition — 2 wordings.** `WebhooksPage.jsx:120` carries the
  old/new-values transition example, `WebhookManagerModal.jsx:550` drops it.
- **"Page not saved" family — 3 sites, 10 strings.** `usePageEditor.js:154–159`,
  `InterfacePage.jsx:662–666`, `InterfacePublishControls.jsx:63–67` describe the
  same four failures in three different voices.

That is ~25 strings that are already copies of ~6 facts, drifting in the tree
today with no mechanism to notice. The registry is not speculative tidiness; it
is the fix for a defect that has already happened.

## Defects found in passing

- `SidebarSetupModal.jsx:367` ships a **Polish** UI string ("Tymczasowe — ton
  wykresów, ról i reguł kolorów…") in an English UI. Out of scope for T1112,
  worth its own ticket.
- None of these strings is translatable: 36 of 318 jsx files call
  `useTranslation`, and no file in scope is one of them.

## Regenerating this

The extractor was a throwaway script, deliberately not committed — a stale index
is worse than none. The heuristic is documented above in enough detail to rebuild
it in a few minutes, and after S3/S4 the registry itself becomes the index.
