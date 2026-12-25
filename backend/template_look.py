# SPDX-License-Identifier: AGPL-3.0-or-later
"""The colour of the side menu a template brings along (T2593, asked for in T2601).

    "look": {"globalColor": "teal", "sidebarTone": "tint", "accentColor": "orange"}

The words are the menu's own (router_sidebar._FULL_KEYS); the colours are the ids of
frontend/src/components/sidebarColors.js. The look is a first dress for an EMPTY workspace:
a workspace with a look or with menu sections of its own keeps what it has, always."""
import re

KEYS = ('globalColor', 'sidebarTone', 'accentColor')
_COLOR = re.compile(r'^[a-z]{2,20}$')


def problems(look):
    if look is None:
        return []
    if not isinstance(look, dict) or not look.get('globalColor'):
        return ['look: needs a "globalColor"']
    out = [f'look: "{k}" is not known' for k in sorted(set(look) - set(KEYS))]
    out += [f'look: {k} must be the id of a colour' for k in ('globalColor', 'accentColor')
            if k in look and not _COLOR.match(str(look[k]))]
    if look.get('sidebarTone', 'tint') not in ('tint', 'dark'):
        out.append('look: sidebarTone is "tint" or "dark"')
    return out


def is_empty(menu):
    """No colour chosen, and no section of its own ("tint" is what the setup stores by default)."""
    return (not menu.get('globalColor') and not menu.get('accentColor') and menu.get('sidebarTone') in (None, 'tint')
            and not any(isinstance(s, dict) and not s.get('system') for s in menu.get('sections') or []))


def put_on(menu, look):
    """Dresses `menu` (changed in place) when it is empty -> what take_off needs, else None."""
    if not look or not is_empty(menu):
        return None
    had = {k: menu[k] for k in KEYS if k in menu}
    menu.update({k: look[k] for k in KEYS if k in look})
    return {'set': dict(look), 'had': had}


def take_off(menu, note):
    """Undo of put_on, unless somebody has chosen another colour since."""
    if note and all(menu.get(k) == v for k, v in note['set'].items()):
        for k in note['set']:
            menu.pop(k, None)
        menu.update(note['had'])
