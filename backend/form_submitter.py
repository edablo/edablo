# SPDX-License-Identifier: AGPL-3.0-or-later
"""The SUBMITTER of a record form, as a field value (T51 S3b, T1931).

A form field set to Auto = currentUser is written from the session, never from
the client draft. Two field kinds can hold a person: a collaborator field takes
the submitter's Baserow account, and a link to the workspace's declared People
table takes the submitter's own row there. Split out of router_recordform.
"""
from fastapi import HTTPException


def resolve_current_uid(tenant_id, user):
    """S3b: the submitting user's own Baserow auth_user.id, for a currentUser
    collaborator default. Reuses the T53 write-path identity exactly: resolve the
    actor's id and, if they have not been provisioned a Baserow account yet,
    lazy-provision one (idempotent), then resolve again. Fail-closed -> 503; never
    returns None, so a currentUser field can never be written empty or wrong."""
    from .router_baserow import _acting_login, _ensure_acting_token
    from . import baserow_identity
    login = _acting_login(user)
    if not login:
        raise HTTPException(status_code=503, detail="No signed-in user for the current-user field.")
    # T2434: THIS tenant's identity (token store), never "the first account with
    # that e-mail" -- the same login can be a person in another company.
    uid = baserow_identity.baserow_user_id(tenant_id, login)
    if uid is None:
        _ensure_acting_token(tenant_id, login)   # idempotent provision (503 if it cannot)
        uid = baserow_identity.baserow_user_id(tenant_id, login)
    if uid is None:
        raise HTTPException(status_code=503, detail="Could not resolve your Baserow identity for the current-user field.")
    return int(uid)


def resolve_person_link(tenant_id, user, fld):
    """T1931: the currentUser value of a LINK field -> ([{'id': row}], None),
    (None, None) when this account has no person row (a shared workshop login:
    the person filling the form picks the name), or (None, message) to refuse.

    Same source of truth as a row-scope rule (people_map, T1762): the link must
    point at the table the workspace declared as its people table, and the
    account is matched to one row there by login e-mail, never by name. Two rows
    with one e-mail, a missing mapping and a failed lookup all refuse."""
    from . import people_map
    from .pg import pg_connect
    if not people_map.is_people_table(tenant_id, fld.get('link_row_table_id')):
        return None, ('This field is filled with the signed-in person, but it does not link to '
                      'the People table of this workspace. Ask the owner to check Workspace > Roles.')
    conn = pg_connect()
    try:
        state, rid = people_map.person_of(conn.cursor(), tenant_id, user)
    finally:
        conn.close()
    if state == 'missing':
        return None, None
    if state == 'duplicate':
        return None, ('Two people in the People table have your sign-in e-mail. '
                      'Ask the owner to correct it.')
    if state != 'found':
        return None, 'Could not check who you are in the People table. Nothing was saved; try again.'
    return [{'id': int(rid)}], None


def fill_submitter(widgets, by_id, data, tenant_id, user, person_link_titles=None):
    """Write the submitter into every currentUser field of the form, in place.
    -> (widgets, errs). `errs` is {field_id: (title, message)} for person links to
    refuse; the caller skips the ones it hides. `widgets` is what the later passes
    must judge: for an account with no person row the link is an ordinary field
    with no default there, so editRoles, required and the link checks all apply to
    the value the person picked (twin: usePersonForm in hooks/useCurrentPerson.js).
    Titles filled through a person link are added to `person_link_titles`."""
    # A collaborator field set to Auto=currentUser is
    # filled server-side with the SUBMITTING user's own Baserow account id,
    # regardless of locked: it is security-bearing, so the client draft (which a
    # non-locked field would otherwise keep, and a tampered one could forge) is
    # never trusted. Fail-closed: resolve_current_uid raises 503 rather than let
    # an empty or wrong collaborator be written.
    # T1931: a LINK to the people table takes the submitter's own person row. A
    # failure is held in _person_errs and raised in pass 2, because a field the
    # visibility rules hide must not block the submit.
    _cur_uid = None
    _person_errs = {}
    out = dict(widgets)
    for wid, w in widgets.items():
        if not isinstance(w, dict) or w.get('type') != 'field':
            continue
        cfg = w.get('config') or {}
        if cfg.get('defaultMode') != 'dynamic' or cfg.get('dynamicSource') != 'currentUser':
            continue
        fld = by_id.get(cfg.get('fieldId'))
        if not isinstance(fld, dict):
            continue
        title = fld.get('name')
        if not title:
            continue
        if fld.get('type') == 'link_row':
            _val, _msg = resolve_person_link(tenant_id, user, fld)
            if _val is None and _msg is None and not cfg.get('locked'):
                _plain = {k: v for k, v in cfg.items() if k != 'dynamicSource'}
                out[wid] = {**w, 'config': {**_plain, 'defaultMode': 'none'}}
                continue
            data.pop(title, None)         # otherwise never the client's word
            if _msg is None and _val is None and cfg.get('required'):
                _msg = ('Your account is not a person in the People table, and this field '
                        'cannot be changed here. Ask the owner to unlock it.')
            if _msg:
                _person_errs[cfg.get('fieldId')] = (title, _msg)
            elif _val is not None:
                data[title] = _val
                if person_link_titles is not None:
                    person_link_titles.add(title)
            continue
        if 'collaborator' not in (fld.get('type') or '').lower():
            continue  # currentUser applies to a collaborator or a person link only
        if _cur_uid is None:
            _cur_uid = resolve_current_uid(tenant_id, user)
        data[title] = [{'id': _cur_uid}]
    return out, _person_errs
