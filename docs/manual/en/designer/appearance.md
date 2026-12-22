<!-- covers:  -->
<!-- settings: components/SidebarLogoSetup.jsx, components/SidebarSetupLook.jsx, components/SidebarSetupModal.jsx, components/FontField.jsx, components/ThemePicker.jsx, components/DisplaySettingsModal.jsx -->
# Appearance

You can give the panel the look of your company: logo, colours, font and rounded corners. These settings are for everybody. Each person also chooses a light or dark theme for themselves.

![Logo, colours, corners and font in Sidebar Setup](../../../screenshots/setup-appearance.png)

## Open the settings

1. Switch to **Designer**.
2. Click the pencil **Edit sidebar** at the bottom of the menu.
3. Use the upper part of the **Sidebar Setup** window.

You see each change at once. It is saved to the draft when you close the window. Your team and the sign-in page get the new look after you [publish](publishing.md).

## Logo

The logo stands at the top of the menu. Two previews show it on a **Light** and on a **Dark** background.

| Control | What it does | Default |
|---|---|---|
| **Light logo** (**Upload** / **Replace**) | The logo for a light menu. Takes a PNG, SVG, WebP or JPG file up to 2 MB. PNG or SVG with a transparent background looks best. The button reads **Replace** once a file is there. | edablo logo |
| **Remove light logo** (bin) | Removes the light logo. If you have no dark logo either, the place at the top of the menu stays empty and the previews say "No logo". | |
| **Dark logo** (**Upload** / **Replace**) | The logo for a dark menu or the dark theme, for example with white letters. Works on its own, you do not need a light logo first. Same file types and size as the light logo. | The light logo, in white |
| **Remove dark logo** (bin) | Removes the dark logo. The light logo is used again. | |

Set one or both. If only one is set, it is used for both looks (a light logo is turned white on a dark menu; a dark logo is turned black on a light menu).

The upload itself is saved at once, not when you close the window.

## Colours

| Setting | What it does | Default |
|---|---|---|
| Sidebar colour | 36 colours for the menu on the left, from Orange to Graphite. The last choice returns to the default. | Default colour |
| Sidebar tone | **Light**: a pale shade with dark text. **Dark**: a deep shade with white text. | Light |
| Accent colour | The colour of buttons, links and marked items. The default **Same as sidebar** has the hint **Accent follows the sidebar colour**. Or choose one of 12: Orange, Amber, Red, Pink, Purple, Indigo, Blue, Sky, Teal, Emerald, Green, Slate. | **Same as sidebar** |

The panel changes the text colour on buttons by itself, so that people can read it on every accent colour. Colours of options, charts and rules are not touched.

## Corners

The slider **Corner roundness** sets how round buttons, cards and windows are: from 0% (square) to 100%, in steps of 5%. The default is 50%, shown as "Default".

## Font

1. Click the field **Font**. The list **Fonts** opens. Each name is written in its own font, with the sample **Aa**.
2. Type in **Search fonts** if you know the name. The matching fonts appear under **Results**.
3. Click a font.

| Group | Fonts |
|---|---|
| Sans | 18 plain fonts, for example Inter (the default), Open Sans, or System, which is the font of the device |
| Serif | Lora, Merriweather, Roboto Slab, Source Serif 4 |
| Mono | IBM Plex Mono, JetBrains Mono, Space Mono |
| Handwriting | Caveat, Comic Relief, Comic Sans (system), Patrick Hand, Shantell Sans |

The note **no capital ß** beside a font marks fonts that have no capital form of the German letter ß (the capital ẞ is rare and easy to mistake for a B). Choose another font if you write German words in capital letters.

## Light and dark, for each person

Everybody chooses their own theme. It is remembered in this browser and does not change the panel for others.

![Appearance menu with the themes](../../../screenshots/daily-theme-picker.png)

Click the sun or moon icon in the top bar. The menu **Appearance** opens.

| Choice | Look |
|---|---|
| **System** | Follows your device: light by day and dark at night, if the device does that. |
| **Light** | White background. |
| **Soft** | Light, with an off-white background instead of pure white. |
| **Dark** | Dark grey. |
| **Dim** | A lighter and cooler dark grey. |
| **Black** | A pure black background. |
| **Navy** | A dark blue background. |
| **High contrast** | A switch that makes text and lines stronger. It works with every theme. |

## Display parameters

This window is for people with the developer right. It is used to try out sizes and shadows on one computer. The icon with sliders stands in the top bar in **Designer**.

![Display parameters window](../../../screenshots/setup-display-parameters.png)

| Group | Settings with their defaults |
|---|---|
| Shadow depth | A light and a dark value for each: menus and drop-downs 0.10 / 0.45, dialogs and drawers 0.25 / 0.60, widget cards 0.10 / 0.35, edge of frozen columns 0.07 / 0.30 |
| Text size | Content and dialogs 14, default interface 12, labels 11 |
| Icon size | Top bar 16, toolbars and menus 14, marks inside text 12 |
| **Categorical tone** | Tries other shades for the colours of options and charts. It lasts only until you reload the page. |

- A changed value has a colour. Hover it to read its state: **Default** or **Changed from the default**.
- **Restore defaults** returns everything. **Close** hides the window.
- The values stay in this browser only. Nobody else sees them, and a publish does not include them.

## Good to know

- Colours of one widget, for example its background, are in [Title & frame](widgets.md#frame-and-export). Colours that depend on data are in [Colours](colors.md).
- If somebody else changed the menu or the look while your window was open, your save is refused. Reload the page first.
