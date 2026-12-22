// SPDX-License-Identifier: AGPL-3.0-or-later
/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    // T210: whole rounded-* scale multiplies by --radius-factor (user "corner
    // roundness" setting, 0..1, default 1 = stock Tailwind values). rounded-full
    // stays a hard 9999px — pills/circles are identity shapes, not corner style.
    borderRadius: {
      none: '0px',
      sm: 'calc(0.125rem * var(--radius-factor, 1))',
      DEFAULT: 'calc(0.25rem * var(--radius-factor, 1))',
      md: 'calc(0.375rem * var(--radius-factor, 1))',
      lg: 'calc(0.5rem * var(--radius-factor, 1))',
      xl: 'calc(0.75rem * var(--radius-factor, 1))',
      '2xl': 'calc(1rem * var(--radius-factor, 1))',
      '3xl': 'calc(1.5rem * var(--radius-factor, 1))',
      full: '9999px',
    },
    extend: {
      // T1603: one value for how much of the window a screen-owning box may
      // cover. Resolves via --overlay-max-w in index.css, same pattern as the
      // shadow and colour tokens below, so the decision moves in one edit.
      maxWidth: {
        overlay: 'var(--overlay-max-w)',
      },
      // T1488: the layer scale, same numbers as `Z` in src/constants.js -- one for
      // a className, one for an inline style, and they must not drift. The gate
      // backend/scripts/check_zindex.py refuses a NEW hand-picked value >= 100;
      // below 100 is local stacking inside one component and is left alone.
      zIndex: {
        panel:    '1000',
        modal:    '9000',
        overlay:  '9600',
        popover:  '9999',
        dialog:   '10000',
        inspector:'10400',
        dropTarget:'10500',
        drag:      '10600',
        alert:     '50000',
        toast:    '99999',
        skiplink: '100000',
      },
      // T964: elevation tokens. Two levels for the whole app -- `shadow-menu`
      // for any floating list, `shadow-modal` for a centred dialog. Values
      // resolve via CSS vars (index.css :root / html.dark), same pattern as the
      // semantic colours below, so dark mode themes the shadow too. Defined
      // under `extend` on purpose: the raw shadow-sm..2xl classes still have
      // ~140 live uses and must keep working until their sweep lands.
      boxShadow: {
        menu:  'var(--shadow-menu)',
        modal: 'var(--shadow-modal)',
        card:  'var(--shadow-card)',
        raised: 'var(--shadow-raised)',   // T2304: Card frame of a widget / section
        // T1199: Tailwind 4 SHIFTED the stock shadow scale by one step -- what v3
        // called `shadow-sm` is v4's `shadow-xs`, and v4's `shadow-sm` is v3's
        // plain `shadow`. Nothing errors: the classes still exist, they just draw
        // a heavier shadow. That matters here because `shadow-sm` has 44 live uses
        // and this project uses it as a HAIRLINE, a substitute for a border
        // (INSTRUKCJA, styl) -- tripling it would restyle cards and tables app-wide
        // as a side effect of a dependency bump. The v3 values are pinned back so
        // the migration changes the ENGINE and nothing about how the app looks.
        // These stay raw values, not tokens, precisely because they are legacy:
        // the token path is shadow-menu/shadow-modal/shadow-card above.
        sm:     '0 1px 2px 0 rgb(0 0 0 / 0.05)',
        DEFAULT:'0 1px 3px 0 rgb(0 0 0 / 0.1), 0 1px 2px -1px rgb(0 0 0 / 0.1)',
        md:     '0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1)',
        lg:     '0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1)',
        xl:     '0 20px 25px -5px rgb(0 0 0 / 0.1), 0 8px 10px -6px rgb(0 0 0 / 0.1)',
        '2xl':  '0 25px 50px -12px rgb(0 0 0 / 0.25)',
        inner:  'inset 0 2px 4px 0 rgb(0 0 0 / 0.05)',
        none:   'none',
      },
      // T971: the meta size. 11px is the SECOND most common interface size
      // (499 uses at measurement) and was the only one without a name, so
      // every use inherited a random line-height from context; the token
      // fixes it at 15px. There is NO base fontSize section in this config,
      // so `extend` only adds -- the stock Tailwind scale is untouched. The
      // interface speaks three sizes: sm (content), xs (default), 2xs (meta).
      fontSize: {
        // T975: the three interface sizes resolve through CSS variables so
        // the Display parameters window can retune them live. Defaults in
        // index.css are the stock values (14/20, 12/16, 11/15), so this is
        // a no-op until a slider moves.
        sm:    ['var(--fs-sm)',  'var(--lh-sm)'],
        xs:    ['var(--fs-xs)',  'var(--lh-xs)'],
        '2xs': ['var(--fs-2xs)', 'var(--lh-2xs)'],
      },
      // T1199: Tailwind 4 changed the DEFAULT ring width from 3px to 1px, so a
      // bare `ring` (54 uses here -- focus rings and selection glows) would draw
      // a third as thick without anything erroring. Pinned back to the v3 value:
      // this migration replaces the engine, it does not restyle the app.
      ringWidth: {
        DEFAULT: '3px',
      },
      fontFamily: {
        // T211: resolves via --font-ui (index.css :root default = Inter);
        // ThemePicker Font section overrides the var on <html>.
        sans: ['var(--font-ui)'],
      },
      colors: {
        // Kolor akcentowy Northwind — orange-400 Tailwind to #fb923c, nasz to #f47c20
        northwind: {
          DEFAULT: "#f47c20",
          dark:    "#d96a14",
          light:   "#fde8c0",
        },
        // Dark-mode semantic tokens (X1 slice 0) - values resolve via CSS vars (index.css :root / html.dark)
        canvas:      "var(--canvas)",
        surface:     "var(--surface)",
        "surface-2": "var(--surface-2)",
        chip:        "var(--chip)",
        popover:     "var(--popover)",
        backdrop:    "var(--backdrop)",   // T1489: the wash behind a dialog -- one value, with a deeper variant in dark
        "danger-bg":  "var(--danger-bg)",
        "success-bg": "var(--success-bg)",
        "info-bg":    "var(--info-bg)",
        fg:          "var(--fg)",
        "fg-2":      "var(--fg-2)",
        "fg-muted":  "var(--fg-muted)",
        "fg-faint":  "var(--fg-faint)",
        line:        "var(--line)",
        "line-2":    "var(--line-2)",
        accent:      "rgb(var(--accent-rgb) / <alpha-value>)",
        "accent-fg": "var(--accent-fg)",
        "accent-bg": "var(--accent-bg)",
        "accent-tint": "rgb(var(--accent-tint-rgb) / <alpha-value>)",
        "accent-strong": "var(--accent-strong)",
        danger:      "var(--danger)",
        success:     "var(--success)",   // T1490: the third of the family -- --danger and --warn already had one
        warn:        "var(--warn)",          // T1112: help text whose wrong value costs silently
        "warn-bg":   "var(--warn-bg)",
        "warn-line": "var(--warn-line)",
      },
    },
  },
  plugins: [],
};
