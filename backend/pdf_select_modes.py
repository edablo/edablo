# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_select_modes.py -- T2151 (audit S-28d): how a multi-select field widget
# prints, per the mode the designer set (T2031, MultiSelectControl.jsx):
#   selectMode 'list'  -- every option, the selected ones ticked
#   selectMode 'chips' -- every option; selected = its colour, the rest a muted outline
#   valueLayout 'stacked' (dropdown mode) -- the selected chips one under another
# Both 'list' and 'chips' show ALL options even read-only: that is why a designer
# picks them, and a sheet that prints only the selected ones says something else.
from .pdf_common import _esc


def _chip_html(txt, bg, fg, extra=''):
    return '<span class="chip" style="background:%s;color:%s;%s">%s</span>' % (_esc(bg), _esc(fg), extra, _esc(txt))


def multi_select_html(chips, option_colors, cfg):
    """-> the value's HTML, or None for the default drawing (a row of selected chips)."""
    mode = cfg.get('selectMode') or 'dropdown'
    selected = {t: (bg, fg) for (t, bg, fg) in (chips or [])}
    if mode in ('list', 'chips') and option_colors:
        rows = []
        for title in option_colors:
            on = selected.get(title)
            if mode == 'list':
                rows.append('<div>%s %s</div>' % ('&#9745;' if on else '&#9744;', _esc(title)))
            elif on:
                rows.append(_chip_html(title, on[0], on[1]))
            else:
                rows.append('<span class="chip" style="background:none;color:#6b7280;box-shadow:inset 0 0 0 1px #d1d5db">%s</span>' % _esc(title))
        return ''.join(rows)
    if cfg.get('valueLayout') == 'stacked' and chips:
        return ''.join('<div>%s</div>' % _chip_html(t, bg, fg) for (t, bg, fg) in chips)
    return None
