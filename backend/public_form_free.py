# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2744: "Show on public form" for a field the public page cannot edit (a link to
another table, a person, a formula). Such a field is read-only on a link that updates
one record, so the visitor sees somebody's data; its author decides with the same key
a locked field has (`showLocked`, T2479 / T2740).

What an ABSENT `showLocked` means depends on the age of the form, and the form says it:
  - a form carrying `publicOptIn` (every form made since T2744): hidden;
  - a form without it (saved before): shown, as it always was. Nothing may vanish from
    a link that is already out.
On disk a missing key means the older form. A reader who may write the form back gets an
explicit `false` (told), so a duplicate, an undo or a restore of an older form still says
what it is; a form that arrives under a new id saying nothing is a new one (settle)."""

OPT_IN = "publicOptIn"


def shown(form: dict, cfg: dict) -> bool:
    """Does the update page list this free, uneditable field?"""
    own = cfg.get("showLocked")
    return own if isinstance(own, bool) else form.get(OPT_IN) is not True


def told(env: dict) -> dict:
    """A copy of the envelope in which every form says which rule it follows."""
    return {**env, "forms": [{**f, OPT_IN: f.get(OPT_IN) is True} if isinstance(f, dict) else f
                             for f in env.get("forms") or []]}


def settle(env: dict, stored) -> dict:
    """The rule of each form about to be written, in place. A form once hidden by
    default stays so, whatever an old copy of it says."""
    before = {f.get("formId"): f for f in (stored or {}).get("forms") or [] if isinstance(f, dict)}
    for f in env.get("forms") or []:
        was, says = before.get(f.get("formId")), f.pop(OPT_IN, None)
        if (was.get(OPT_IN) is True) if was else (says is not False):
            f[OPT_IN] = True
    return env
