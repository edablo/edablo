# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2393 -- WHO answers the visibility gates when a public link adds a record.

A visitor has no role, and an empty role set is shut out of every table with a
"Who can see this table" setting and of every field with a roleAccess list. Since
every table created in the panel is born with that setting (T2060), a create link
on such a table refused every submission (403 inside, 502 outside).

The visitor is not the one to ask: the link is. Its authority is its AUTHOR's
(T2370: a person can only share what their own role reaches), so the author
answers -- with the roles they hold NOW, not at mint time:

  * the table-level setting shuts the author out -> refused, a designer included
    (require_table_reachable answers the mint the same way);
  * a field is hidden from the author            -> refused, except for an owner
    or a designer, whom the mint does not narrow by field either;
  * the author is gone or deactivated            -> judged as NO role: exactly the
    gate every submission met before this module.

What this does NOT decide: which fields may be written (the form's whitelist, the
submit handler), the field rules (validate_write still judges a stranger, T1756)
and who the write is attributed to. The author never enters those.
"""
from .observability.swallow import swallow


def author_principal(link: dict) -> dict:
    """The link's author as a permissions principal, read fresh from the tenant's
    users table. Never carries a session of theirs (no View-As, no draft)."""
    from .tenant_users import get_tenant_user
    tenant_id, login = link["tenant_id"], link.get("created_by") or ""
    pu = get_tenant_user(login, tenant_id)
    if not pu or not pu.get("active"):
        pu = {}
    return {
        "tenant_id": tenant_id,
        "session": {"login": login, "view_as": None},
        "user": {"roles": list(pu.get("roles") or []),
                 "designer": bool(pu.get("designer")),
                 "developer": bool(pu.get("developer"))},
    }


def _files_of(link: dict):
    """T2604: from here on this request is a submit of THIS link, so a file field
    takes only files uploaded through it (file_cell_guard). Both ways into a
    public write pass here first: author_write_gate (create) and
    update_author_wall (update). The author lends the table and the fields,
    never files."""
    from .file_cell_guard import public_scope
    public_scope(link.get("id"))


def author_write_gate(link: dict):
    """gate(table_id, field_titles): raises 403 unless the link's author may see
    the table and every one of these fields. Passed to create_row_core in place
    of its own caller check. Unreadable rules refuse (503)."""
    _files_of(link)
    def gate(tid, titles):
        from fastapi import HTTPException
        from .baserow_rows_common import _reject_hidden_write
        from .permissions_common import FieldMetaUnreadable, refuse_unreadable
        from .table_reach import hidden_for, unrestricted
        author = author_principal(link)
        try:
            shut = int(tid) in hidden_for(author)
        except FieldMetaUnreadable:
            refuse_unreadable('public_link_author.author_write_gate', tid=tid)
        if shut:
            raise HTTPException(status_code=403,
                detail="The author of this link has no access to its table.")
        if unrestricted(author):
            return
        # editRoles stays out, as on every form submit (T112 S3): the form's
        # whitelist is the write list here.
        _reject_hidden_write(author, None, None, tid, list(titles), skip_edit_roles=True)
        if not link.get("form_id"):
            # T2717: a plain field list was the author's own choice, so it lasts only as
            # long as they may edit those fields (context fields are shown, not written).
            shown = set(link.get("context_fields") or [])
            _reject_hidden_write(author, None, None, tid, [t for t in titles if t not in shown])
    return gate


def update_author_wall(link: dict, proj, dead_detail: str):
    """T2460 (R2-14): the gate of a link to ONE existing record (mode 'update'),
    asked on open AND on save. Such a link is a colleague's own access to that
    record, lent out: it ends when their account does (a create link is judged as
    "no role" instead, see the header), and it shows or writes nothing its author
    may no longer see, the record itself included (T2681: the row rules, asked as
    the author). A refused link answers the same 404 as a revoked one; rules that
    cannot be read answer 503. `proj` = the live form, None for a field list."""
    from fastapi import HTTPException
    from .tenant_users import get_tenant_user
    from .baserow_rows_common import _require_rows_in_scope
    if proj:
        names = list(proj["editable"]) + [n for n, _cfg in proj["locked"]] + list(proj["unsupported_free"])
    else:
        names = list(link["editable_fields"]) + list(link["context_fields"])
    try:
        pu = get_tenant_user(link.get("created_by") or "", link["tenant_id"])
        if not pu or not pu.get("active"):
            raise HTTPException(status_code=403, detail="The author of this link has no active account.")
        author_write_gate(link)(link["table_id"], names)
        if link.get("row_id") is not None:
            _require_rows_in_scope(author_principal(link), link["table_id"], [link["row_id"]])
    except HTTPException as exc:
        log_refused_save(link, exc)
        if exc.status_code in (403, 404):
            raise HTTPException(status_code=404, detail=dead_detail)
        raise


def log_refused_save(link: dict, exc: Exception):
    """The visitor reads one generic sentence; the operator needs the reason."""
    detail = str(getattr(exc, "detail", None) or type(exc).__name__)[:300]
    print(f"[form_link {link.get('id')}] save failed: tenant={link.get('tenant_id')} "
          f"table={link.get('table_id')} status={getattr(exc, 'status_code', '-')} "
          f"reason={detail}", flush=True)
    if getattr(exc, "status_code", None) is None:
        swallow("public_form.save", link_id=link.get("id"))
