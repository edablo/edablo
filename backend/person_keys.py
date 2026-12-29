# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/person_keys.py -- T2617: people in answers, without their sign-in address.
#
# A login IS an e-mail address and it is the stored key of a person: panel.audit_log.actor,
# panel.comments.author, data-mention in a comment body, panel.notifications.actor. The owner
# and a designer may see the addresses of colleagues (the maintainer, 2026-12-25); the user list itself
# (/api/provision/users) stays the owner's. Everybody else gets
#   ref(login)   "p-<20 hex>", the same for a person in every answer of the workspace, and
#   name(login)  the name to show (never an address).
# A person's own login stays as it is: they know it, and the screen compares with it.
#
# NOTHING STORED CHANGES. The key is made on the way out and turned back into the login on
# the way in (restore_mentions, logins_for), so old history and comments need no migration.
# It is an HMAC, not a plain hash: an address can be guessed and hashed, a keyed one cannot.
import hashlib
import hmac
import html
import os
import re
import secrets

_PREFIX = "p-"
_ADDRESS = re.compile(r"[^\s@<>()\"',;:]+@[^\s@<>()\"',;:]+\.[A-Za-z]{2,}")
_REF_RE = re.compile(r"^p-[0-9a-f]{20}\Z")
_FALLBACK = secrets.token_bytes(32)   # no FILE_TOKEN_KEY: keys then live as long as the process
_MENTION = re.compile(r'(<[^<>]*\sdata-mention=")([^"]+)("[^<>]*>)(@[^<]*)?')


def _low(v):
    return str(v or "").strip().lower()


def ref_for(tenant_id, login):
    """The neutral key of a login in one workspace."""
    key = (os.environ.get("FILE_TOKEN_KEY") or "").strip().encode("utf-8") or _FALLBACK
    msg = ("person|%s|%s" % (_low(tenant_id), _low(login))).encode("utf-8")
    return _PREFIX + hmac.new(key, msg, hashlib.sha256).hexdigest()[:20]


def short(text):
    """A text that may be an address, without the domain (as GET /api/view-as/users does)."""
    return str(text).split("@")[0] if "@" in str(text or "") else text


class People:
    """The people of the caller's workspace as THIS caller may see them."""

    def __init__(self, current):
        from .permissions_common import can_design, effective_roles, view_as_preview
        self.tenant = _low((current or {}).get("tenant_id"))
        self.me = _low(((current or {}).get("session") or {}).get("login"))
        # The rights of the REAL person, so View-As never widens it. A designer who previews a
        # role gets what that role gets, as everywhere else in the preview (gate_roles).
        # for_storage: set by our own code (never by a request) when the value read is going to be
        # STORED, as the old value in the change history. entry() hides it again on the way out.
        self.open = (current or {}).get("for_storage") is True or "owner" in effective_roles(current) or \
            (can_design(current) and not view_as_preview(current))
        self._names = None

    def names(self):
        """{login: name}, deactivated people too: their old entries keep their name."""
        if self._names is None:
            from .tenant_users import list_tenant_users
            self._names = {_low(u.get("email")): u.get("name") or "" for u in list_tenant_users(self.tenant)
                           if u.get("email")}
        return self._names

    def _hide(self, login):
        return not self.open and "@" in str(login or "") and _low(login) != self.me

    def ref(self, login):
        return ref_for(self.tenant, login) if self._hide(login) else login

    def address(self, login):
        """The address itself, or "" for a caller who may not have it."""
        return "" if self._hide(login) else login

    def name(self, login):
        """What to show for a login or any stored author text ('system', 'n8n' stay)."""
        if not login or "@" not in str(login):
            return login
        got = self.names().get(_low(login)) or login
        return got if self.open else short(got)

    def label(self, text):
        """A stored display text, which is an address for somebody without a name."""
        return self.name(text) if self._hide(text) else text

    def entry(self, e):
        """A history entry: the key as `actor`, the name beside it."""
        out = dict(e, actor=self.ref(e.get("actor")), actor_name=self.name(e.get("actor")))
        return out if self.open or "changes" not in out else dict(out, changes=self._cells(out["changes"]))

    def _cells(self, v):
        """Old and new values of a history entry. A person in a cell is stored as
        {id, name, email} when the change came through the API."""
        if isinstance(v, list):
            return [dict(x, email=self.address(x["email"]), **({"name": self.label(x["name"])} if "name" in x else {}))
                    if isinstance(x, dict) and "id" in x and isinstance(x.get("email"), str) else self._cells(x) for x in v]
        return {k: self._cells(x) for k, x in v.items()} if isinstance(v, dict) else v

    def sentence(self, said):
        """A sentence of ours that names somebody ("applied by ..."): the name instead.
        Always a string: a caller may pass the exception itself, and it goes into a JSON answer."""
        return str(said) if self.open else _ADDRESS.sub(lambda m: str(self.label(m.group(0))), str(said))

    def body(self, text):
        """A comment body with neutral keys in its mentions."""
        if self.open or not text:
            return text

        def one(m):
            login = html.unescape(m.group(2))
            if not self._hide(login):
                return m.group(0)
            said = m.group(4) or ""
            if _low(html.unescape(said[1:])) == _low(login):
                said = "@" + html.escape(str(self.name(login)), quote=False)
            return m.group(1) + self.ref(login) + m.group(3) + said
        return _MENTION.sub(one, str(text))

    def restore_mentions(self, text, also=()):
        """body() backwards, before a comment is stored. `also` = logins of the stored text,
        for people who are no longer in the workspace."""
        if not text or _PREFIX not in text:
            return text
        known = {ref_for(self.tenant, x): _low(x) for x in [*self.names(), *also]}

        def one(m):
            login = known.get(m.group(2))
            return m.group(0) if login is None else \
                m.group(1) + html.escape(login, quote=True) + m.group(3) + (m.group(4) or "")
        return _MENTION.sub(one, text)

    def logins_for(self, who):
        """The logins a login, a neutral key or a full name stands for (lower case)."""
        w = _low(who)
        if _REF_RE.match(w):
            return [x for x in self.names() if ref_for(self.tenant, x) == w]
        if not self.open and "@" in w and w != self.me:   # T2719: a key or a name, or one's own
            return []
        return [w, *(x for x, n in self.names().items() if x != w and _low(n) == w)] if w else []

    def proposal(self, row):
        """A stored proposal on its way out: who asked, who moved it, who gets a comment."""
        if self.open or not isinstance(row, dict):
            return row
        out = dict(row)
        for k in ("created_by", "status_by"):
            if self._hide(out.get(k)):
                out[k] = self.name(out[k])
        if isinstance(out.get("proposal"), dict):
            out["proposal"] = self._steps(out["proposal"])
        return out

    def _steps(self, proposal):
        ops = proposal.get("ops")
        if not isinstance(ops, list) or not any(isinstance(o, dict) and o.get("kind") == "comment.create" for o in ops):
            return proposal
        return dict(proposal, ops=[self._comment_step(o) if isinstance(o, dict) and o.get("kind") == "comment.create"
                                   else o for o in ops])

    def _comment_step(self, op):
        t, p = op.get("target") or {}, op.get("payload") or {}
        told = [dict(x, login=self.ref(x.get("login")), name=self.label(x.get("name"))) for x in t.get("notify") or []]
        return dict(op, target=dict(t, notify=told), payload=dict(p, body=self.body(p.get("body"))))
