// SPDX-License-Identifier: AGPL-3.0-or-later
import { Check, X, PencilLine, Eye, Star, Heart, ThumbsUp, Flag, Circle, Bookmark, Flame, Crown, Sparkles, Award, Gem, Zap, Wallet, CircleDollarSign, Banknote, Coins } from 'lucide-react';

// Icons that look best with fill=active (solid shape when active/selected)
export const CB_FILLED_IDS = new Set(['star', 'heart', 'flag', 'dot', 'bookmark', 'flame', 'crown', 'award', 'gem', 'zap']);

export const CB_ICONS = [
  { id: 'check',      Component: Check      },
  { id: 'x',          Component: X          },
  { id: 'pencilLine', Component: PencilLine },
  { id: 'eye',        Component: Eye        },
  { id: 'star',       Component: Star       },
  { id: 'heart',      Component: Heart      },
  { id: 'thumbsUp',   Component: ThumbsUp   },
  { id: 'flag',       Component: Flag       },
  { id: 'dot',        Component: Circle     },
  { id: 'bookmark',   Component: Bookmark   },
  { id: 'flame',      Component: Flame      },
  { id: 'crown',      Component: Crown      },
  { id: 'sparkles',   Component: Sparkles   },
  { id: 'award',      Component: Award      },
  { id: 'gem',        Component: Gem        },
  { id: 'zap',        Component: Zap        },
  // T2478: money signs ("paid"). Outline on purpose -- filled, their inner lines
  // disappear, so none of them belongs in CB_FILLED_IDS.
  { id: 'wallet',           Component: Wallet           },
  { id: 'circleDollarSign', Component: CircleDollarSign },
  { id: 'banknote',         Component: Banknote         },
  { id: 'coins',            Component: Coins            },
];

// Rating shares the full checkbox pool. The picker previews every glyph at its
// real size, so the user decides what makes sense repeated N times — no
// hardcoded exclusion list to keep in sync when icons are added.
export const RATING_ICONS = CB_ICONS;

// T954: `active` (the filled glyph) rides the shared categorical tone; the
// `inactive` column stays as-is -- those are 100-level tints for the empty
// state, already quiet, and toning them would wash them into the surface.
import { categoricalTone } from '../../utils/categoricalColors';

export const CB_COLORS = [
  { id: 'green',   active: categoricalTone('#22c55e'), inactive: '#d1fae5' },
  { id: 'teal',    active: categoricalTone('#14b8a6'), inactive: '#ccfbf1' },
  { id: 'sky',     active: categoricalTone('#0ea5e9'), inactive: '#e0f2fe' },
  { id: 'blue',    active: categoricalTone('#3b82f6'), inactive: '#dbeafe' },
  { id: 'violet',  active: categoricalTone('#8b5cf6'), inactive: '#ede9fe' },
  { id: 'fuchsia', active: categoricalTone('#d946ef'), inactive: '#fae8ff' },
  { id: 'red',     active: categoricalTone('#ef4444'), inactive: '#fee2e2' },
  { id: 'orange',  active: categoricalTone('#f97316'), inactive: '#ffedd5' },
  { id: 'yellow',  active: categoricalTone('#eab308'), inactive: '#fef9c3' },
  { id: 'gray',    active: categoricalTone('#6b7280'), inactive: '#f3f4f6' }, // edablo-lint-allow-literal (checkbox palette data)
];

// Default styles
export const CB_DEFAULT_STYLE     = { icon: 'check', color: 'green' };
export const RATING_DEFAULT_STYLE = { icon: 'star',  color: 'orange' };

// T2396: the tints above are "quiet" only against a light surface. On a dark one a
// 100-level green is the BRIGHTEST thing in the row, so an unticked box read as ticked.
// --cb-off says how much of the tint is left: 100% in light, a fraction in dark.
const offTint = (hex) => `color-mix(in srgb, ${hex} var(--cb-off), var(--surface))`;

export function resolveStyle(style) {
  const s = style ?? CB_DEFAULT_STYLE;
  const ico = CB_ICONS.find(i => i.id === s.icon) ?? CB_ICONS[0];
  const col = CB_COLORS.find(c => c.id === s.color) ?? CB_COLORS[0];
  return { Component: ico.Component, icoId: ico.id, active: col.active, inactive: offTint(col.inactive) };
}

export function resolveRatingStyle(style) {
  const s = style ?? RATING_DEFAULT_STYLE;
  // Fallback resolves by id, never by index: RATING_ICONS now starts at `check`,
  // so RATING_ICONS[0] would silently change the rating default from star.
  const ico = RATING_ICONS.find(i => i.id === s.icon)
    ?? RATING_ICONS.find(i => i.id === RATING_DEFAULT_STYLE.icon)
    ?? RATING_ICONS[0];
  const col = CB_COLORS.find(c => c.id === s.color) ?? CB_COLORS.find(c => c.id === 'orange') ?? CB_COLORS[0];
  return { Component: ico.Component, icoId: ico.id, active: col.active, inactive: offTint(col.inactive) };
}

// Render checked or unchecked icon for a given checkbox style
export function renderCheckboxIcon(style, checked, size = 16) {
  const { Component, icoId, active, inactive } = resolveStyle(style);
  const fill = CB_FILLED_IDS.has(icoId);
  if (checked) {
    return <Component size={size} color={active} fill={fill ? active : 'none'} strokeWidth={2.5} />;
  }
  return <Component size={size} color={inactive} fill={fill ? inactive : 'none'} strokeWidth={2} />;
}
