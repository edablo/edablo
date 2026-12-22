# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1744 -- the {{currentUser}} token vocabulary. The Python half.

A row-visibility rule must not name a person, or it stops being a rule the day
somebody is hired. It names the CALLER instead: "Assigned to = {{currentUser}}".
This module is the whole vocabulary and the whole substitution, stdlib-pure and
in ONE place for the same reason date_tokens.py is: the filter editor offers
these tokens on the client and the compiler resolves them on the server, and if
the two ever disagree about what a token means, the same saved rule answers one
thing on screen and another in the data. The JS twin is
frontend/src/utils/userTokens.js -- change both or neither.

THREE TOKENS, because three different columns hold "who this is":

  {{currentUser}}        the caller's display NAME, falling back to their email
                         when the account has none. This is the one that works
                         against a link to a people table, a collaborator field,
                         a CreatedBy field and a plain text "owner" column,
                         because filters_user._user_ids already resolves a user
                         by NAME OR EMAIL and the link/text builders compare the
                         label they see on screen.
  {{currentUser.email}}  the login address, verbatim and lowercased.
  {{currentUser.name}}   the display name, EMPTY when the account has none --
                         the explicit form of the first token, for a rule that
                         must not quietly fall back to an address.

WHY SUBSTITUTION AND NOT A NEW OPERATOR. Every operator in filters_sql is a
(field kind, operator) pair, and "is me" would have to be written once per kind
-- link, collaborator, CreatedBy, text, select -- five builders that all mean
the same thing and can drift apart. A token is one substitution ABOVE the
dispatch: the compiler keeps exactly the operators it has, and every one of them
gains "me" for free the moment the value carries the token.

WHY substitute() RETURNS AN `ok` FLAG, and why the caller must honour it.
An identity that cannot be resolved is the dangerous case, not the rare one: a
token replaced by the empty string turns `Assigned = {{currentUser}}` into
`Assigned = ''`, which matches every UNASSIGNED row -- a filter that was meant
to narrow to one person WIDENS to a set nobody asked for. So substitution
reports failure instead of producing a value, and both callers (filters_sql's
compiler and row_scope) turn that failure into "matches nothing". Narrowing on
an unknown identity is a visible bug; widening on one is a leak.
"""
import re

# Accepts {{currentUser}}, {{ currentUser }}, {{currentUser.email}} and the
# same with any casing -- a token typed by hand in a rule editor is not going
# to be spelled the way the docs spell it.
TOKEN_RE = re.compile(r"\{\{\s*currentUser(?:\s*\.\s*(name|email))?\s*\}\}",
                      re.IGNORECASE)

# The canonical spellings, for the UI's insert menu and for the docs. Order is
# the order the menu offers them: the useful one first.
TOKENS = ("{{currentUser}}", "{{currentUser.email}}", "{{currentUser.name}}")


def identity(name, email):
    """The caller's identity in the shape substitute() wants. Both halves are
    normalised here so no call site has to remember to: the name is stripped,
    the email is stripped and lowercased (auth_user.email comparisons in
    filters_user are ILIKE, but a stored rule is compared as text elsewhere)."""
    return {"name": (name or "").strip(),
            "email": (email or "").strip().lower()}


def identity_of(current) -> dict:
    """Identity of the request user (`current` as get_current_user returns it).

    The email is the SESSION LOGIN, not a field on the user record: the login is
    what the account is keyed by in every tenant, and tenant_auth only copies a
    name into the user dict. A malformed session yields an empty identity, which
    substitute() then refuses to resolve -- the fail-closed path, deliberately,
    rather than an identity of nobody that matches empty cells."""
    if not isinstance(current, dict):
        return identity("", "")
    user = current.get("user") if isinstance(current.get("user"), dict) else {}
    sess = current.get("session") if isinstance(current.get("session"), dict) else {}
    return identity(user.get("name"), sess.get("login") or user.get("email"))


def has_token(value) -> bool:
    return isinstance(value, str) and bool(TOKEN_RE.search(value))


def substitute(value, ident):
    """-> (resolved_value, ok).

    `ok` is False when the value CARRIED a token that resolved to nothing. The
    returned string is still the best effort, so a caller that logs can show
    what it would have been, but no caller may USE it: see the module header.
    A value with no token is returned unchanged with ok=True, so this is safe to
    run over every condition in a tree."""
    if not isinstance(value, str) or not TOKEN_RE.search(value):
        return value, True
    ident = ident if isinstance(ident, dict) else {}
    name = (ident.get("name") or "").strip()
    email = (ident.get("email") or "").strip()
    resolved_all = [True]

    def _one(m):
        which = (m.group(1) or "").lower()
        if which == "email":
            v = email
        elif which == "name":
            v = name
        else:
            v = name or email
        if not v:
            resolved_all[0] = False
        return v

    return TOKEN_RE.sub(_one, value), resolved_all[0]


def substitute_tree(node, ident, deny_leaf=False):
    """Deep copy of a FilterControl filter tree with every condition `value`
    resolved. -> (tree, ok); ok is False when ANY condition failed to resolve.

    Walks the same two shapes build_group() walks -- `filters`/`conditions` for
    leaves and nested groups, plus the legacy sibling `groups` list -- because a
    token inside a nested group is the same token. Anything that is not a dict
    or list is returned as-is: this is a value rewriter, not a validator.

    `deny_leaf` decides what an unresolvable leaf becomes. False (the default)
    leaves the leaf alone and only reports through `ok`, which is what a
    row-scope rule wants: one broken condition there invalidates the whole rule
    and the caller denies outright. True rewrites that single leaf into the
    `always_false` literal condition the compiler already understands (T111-S4
    writes the same thing), so ONE unresolvable condition inside a client filter
    narrows to nothing without taking the other conditions with it."""
    ok = [True]

    def _walk(n):
        if isinstance(n, list):
            return [_walk(x) for x in n]
        if not isinstance(n, dict):
            return n
        out = {}
        leaf_failed = False
        for k, v in n.items():
            if k == "value":
                nv, good = substitute(v, ident)
                if not good:
                    ok[0] = False
                    leaf_failed = True
                out[k] = nv
            elif isinstance(v, (dict, list)):
                out[k] = _walk(v)
            else:
                out[k] = v
        if leaf_failed and deny_leaf:
            # `operator` wins over `type` in the compiler's own
            # `cond.get("operator") or cond.get("type")`, so setting it is
            # enough for both the FilterControl and the legacy shape.
            out["operator"] = "always_false"
        return out

    return _walk(node), ok[0]


def resolve_filters(filters, ident):
    """A serialized filter envelope with {{currentUser}} resolved -> a
    serialized filter envelope. Pass-through when there is no token in it.

    This is how the CLIENT-side filter gets its tokens, and it deliberately
    happens OUTSIDE filters_sql: the compiler stays a compiler, and the one
    place that has to know who is asking is the one place that already has the
    request user. A malformed envelope is returned untouched -- filters_sql has
    its own answer for that (an empty WHERE, T1300) and two modules guessing
    differently about the same broken input is worse than one."""
    if not filters or not has_token(filters):
        return filters
    import json as _json
    try:
        tree = _json.loads(filters)
    except (ValueError, TypeError):
        return filters
    resolved, _ok = substitute_tree(tree, ident, deny_leaf=True)
    return _json.dumps(resolved)
