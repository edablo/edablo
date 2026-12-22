// SPDX-License-Identifier: AGPL-3.0-or-later
// T1199: Tailwind 4 no longer ships its own PostCSS plugin under the
// `tailwindcss` key -- it lives in the separate `@tailwindcss/postcss` package.
// Autoprefixer is gone on purpose: v4 handles vendor prefixing itself (it
// targets modern browsers via Lightning CSS), so keeping it would be a second
// pass doing work the first one already did.
export default {
  plugins: {
    '@tailwindcss/postcss': {},
  },
};
