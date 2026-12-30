# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/audit.py
# Append-only audit log for panel writes -> panel.audit_log (postgres_baserow).
# Fail-open: a logging error must never block a user's write.
import json
import os
import threading
import time
from .pg import pg_connect, PgError
from .schema_lookup import HIDDEN_VALUE, SECRET_MODELS   # T2719
# T2071: "who asked for this write" -- a request-scoped provenance parsed from
# the X-Edablo-Origin* headers an AI feature's apply sends. stamp() folds it into
# the row's `changes` under PROVENANCE_KEY ('__origin__') and the source column
# becomes 'ai'; a request without the headers is a human click and the row is
# written exactly as before. The key is re-exported so HistoryWidget's mirror
# constant has one name to keep in step with (same arrangement as PRUNED_KEY).
from .provenance import PROVENANCE_KEY, get_provenance, stamp as _stamp_provenance  # noqa: F401

# ── Retention (T1146) ────────────────────────────────────────────────────────
# The table had none and never has. It is 85% payload: `changes` is 9525 kB of
# an 11 MB heap, and delete+create carry 91% of those bytes on 43% of the rows,
# because both log a FULL row snapshot (updates log diffs and average 88 B --
# they are the half people actually read, and they are never touched here).
# Since T1116 S2 a bulk delete writes one row per deleted row, so a single
# 4000-row delete adds ~5 MB of snapshots. This is prevention, not a rescue.
#
# Two stages, because the snapshot and the record of the event stop being useful
# at different times:
#   * SHRINK_AFTER_DAYS strips `row` from delete/create entries. This is the real
#     product decision (the maintainer, 2026-08-23), not a disk one: /api/trash/restore
#     step 3 rebuilds a fully purged row FROM that snapshot with no time limit of
#     its own, so the day it goes is the day such a row stops being restorable.
#   * PURGE_AFTER_MONTHS drops the row entirely -- who / what / when is the audit
#     trail and outlives the payload by a lot.
# What must survive: T1102's _own_recent_delete reads actor + ts within 24 h and
# never looks at `changes`, so both windows clear it by a wide margin. Asserted
# rather than commented, because the numbers are the one thing likely to be
# edited later by someone who has not read this paragraph.
SHRINK_AFTER_DAYS = 14
PURGE_AFTER_MONTHS = 12
_SNAPSHOT_ACTIONS = ("delete", "create")   # the only actions carrying a `row`
# Marker left behind by the shrink, so the history widget can say "the details
# were removed" instead of rendering an event that looks like it changed nothing.
# Deliberately dunder-shaped: top-level keys in an UPDATE payload are field keys,
# and router_audit._redact_changes matches them against field TITLES -- a plain
# name like "pruned" could collide with a real field.
PRUNED_KEY = "__pruned__"
_PURGE_EVERY_S = 3600      # at most once an hour per process
_last_purge = 0.0
_purge_lock = threading.Lock()

assert SHRINK_AFTER_DAYS >= 2, "shrink must clear T1102's 24 h restore window"
assert PURGE_AFTER_MONTHS * 28 > SHRINK_AFTER_DAYS, "purge must never outrun the shrink"


def _actor(current):
    """Return the login (username string) of the actor — never the full user dict."""
    try:
        if not isinstance(current, dict):
            return None
        session = current.get("session") or {}
        return session.get("login") or None
    except Exception:
        return None


def _tenant(current):
    """Return the actor's tenant_id (e.g. 'northwind'), or None. Mirrors _actor():
    deps.get_current_user sets tenant_id at the top level (session fallback).
    Never raises (audit must stay fail-open)."""
    try:
        if not isinstance(current, dict):
            return None
        tid = current.get("tenant_id")
        if not tid:
            tid = (current.get("session") or {}).get("tenant_id")
        tid = (tid or "").strip().lower()
        return tid or None
    except Exception:
        return None


def _storable(v):
    """T2718: jsonb takes no NUL and no half of a surrogate pair, and a refused entry is a lost one."""
    if isinstance(v, str):
        return v.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")
    if isinstance(v, dict):
        return {_storable(k): _storable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_storable(x) for x in v]
    return v


def _j(v):
    return json.dumps(_storable(v), default=str, ensure_ascii=False)


def audit_new_value(key, sent, echo):
    """T1429: what to log as the NEW value of one written field.

    The rule stays T85's -- log what the CALLER SENT -- with one exception, and
    the exception exists because a file field breaks that rule's assumption. For
    a file the caller does not send the value; it sends a REFERENCE to it
    ({name, visible_name}, exactly what the attachment and signature widgets
    post). Size and mime live only on the stored object. History therefore read
    the OLD side from storage (with the size) and the NEW side from the payload
    (without), so one value showed up as two different kinds of thing:
        "signature-T1440.png (8 kB) -> protokol-odbioru.png"
    Measured on a live record while verifying this ticket, not deduced.

    So a file list logs the ECHO -- what was actually stored, the same source the
    old side comes from. Everything else is untouched: a re-save of an identical
    value still logs like bulk-patch does, which is what T85 decided.

    Falls back to the sent value whenever the echo cannot be trusted to be about
    the same thing (key absent, different length). A WRONG value in an
    append-only log is worse than a thin one.
    """
    if not (isinstance(sent, list) and sent
            and all(isinstance(x, dict) and "name" in x for x in sent)):
        return sent
    got = (echo or {}).get(key)
    if isinstance(got, list) and len(got) == len(sent):
        return got
    return sent



# ── T1773: the action REGISTRY -- one source, next to the writer ─────────────
# An audit action used to be any string you felt like passing, with its
# classification (does it belong in a row-scoped stream?) living in a different
# file, in router_audit. So adding an action was one edit and classifying it was
# another, in a place the author had no reason to open -- and the only thing that
# noticed was CI, twenty minutes later, on a job that blocks the WHOLE branch
# (rule 24: nobody closes a ticket without a green run containing their commit).
#
# It happened twice on 2026-09-19 alone: `transition_denied` (T1756, morning) and
# `automation_email` (T1746, evening), the second time with a LEARNINGS entry
# about the first already in the repo. Two in one day is a class, not luck: the
# note is read while hunting a red build, and it is needed while writing the call.
#
# So the classification moves HERE, beside log_change, where the author already
# is. Each entry says what it is and, where the answer is not obvious, WHY it is
# on the side it is on -- those reasons are the ones that were written in
# router_audit and would otherwise have been lost in the move.
#
#   rows=True   the action IS a change to one row, and belongs in the
#               record timeline / activity stream.
#   rows=False  an ADMIN act. Excluded from the row stream, still recorded and
#               still visible in the owner-facing audit query.
#   label       the human word for it. Consumers must never render the raw key;
#               check_audit_actions.py holds this and the i18n file together.
AUDIT_ACTIONS = {
    # ── row-level: the record's own history ──────────────────────────────────
    "create":  {"rows": True,  "label": "Created"},
    "update":  {"rows": True,  "label": "Updated"},
    "delete":  {"rows": True,  "label": "Deleted"},
    "restore": {"rows": True,  "label": "Restored"},

    # ── uwierzytelnianie: kto wszedl, kiedy i skad (T1788, audyt P-05) ──────
    # rows=False: to nie sa zmiany WIERSZA, wiec nie moga trafic do strumienia
    # historii rekordu -- `excluded_actions()` odsiewa je automatycznie i nie
    # trzeba dopisywac niczego do router_audit.
    # ⚠ DO 2026-09-20 ZADNE Z TYCH ZDARZEN NIE BYLO ZAPISYWANE. `record_login`
    # nadpisywal dwa pola na wierszu uzytkownika, wiec pamietal WYLACZNIE ostatnie
    # wejscie, a nieudane proby zyly w liczniku w pamieci procesu i znikaly przy
    # restarcie. Po przejeciu konta nie dalo sie ustalic, kiedy napastnik wszedl,
    # z jakich adresow i ile razy probowal wczesniej.
    "auth.login":             {"rows": False, "label": "Signed in"},
    "auth.login_failed":      {"rows": False, "label": "Sign-in failed"},
    "auth.login_deactivated": {"rows": False, "label": "Sign-in refused (account deactivated)"},
    "auth.login_unavailable": {"rows": False, "label": "Sign-in refused (user store unavailable)"},   # T2605
    "auth.login_2fa_unavailable": {"rows": False, "label": "Sign-in refused (two-factor check unavailable)"},   # T2437
    "auth.2fa_passed":        {"rows": False, "label": "Second factor passed"},
    "auth.2fa_failed":        {"rows": False, "label": "Second factor failed"},
    "auth.2fa_policy":        {"rows": False, "label": "Two-factor rule changed"},
    "auth.2fa_reset":         {"rows": False, "label": "Two-factor sign-in reset"},
    "auth.2fa_enabled":       {"rows": False, "label": "Two-factor sign-in switched on"},        # T2403
    "auth.2fa_disabled":      {"rows": False, "label": "Two-factor sign-in switched off"},       # T2403
    "auth.2fa_disable_failed": {"rows": False, "label": "Two-factor switch-off refused (wrong code)"},   # T2403
    "auth.invite_accepted":   {"rows": False, "label": "Password set from an invite or reset link"},   # T2399
    "auth.invite_deactivated": {"rows": False, "label": "Invite or reset link refused (account deactivated)"},   # T2399
    "auth.logout":            {"rows": False, "label": "Signed out"},
    "auth.logout_everywhere": {"rows": False, "label": "Signed out everywhere"},
    "auth.password_change":   {"rows": False, "label": "Password changed"},

    # ── admin acts. No table_id today, so a table-scoped query drops them
    #    anyway -- listed so that stops being an accident. ─────────────────────
    "installation.switch_to_many": {
        "rows": False, "label": "Installation switched to many companies",
        "why": "T2358: a self-hosted installation went from one company to many. "
               "One-way, so the record has to say who did it and when."},
    # T2443: written by the router itself (admin_audit.audited_routes).
    "user.create":           {"rows": False, "label": "User added"},
    "user.role":             {"rows": False, "label": "User role changed"},
    "user.capabilities":     {"rows": False, "label": "Designer or developer right changed"},
    "user.email":            {"rows": False, "label": "User e-mail changed"},
    "user.active":           {"rows": False, "label": "User activated or deactivated"},
    "user.profile":          {"rows": False, "label": "User name or picture changed"},
    "user.invite":           {"rows": False, "label": "Invitation link created"},
    "user.2fa_reset":        {"rows": False, "label": "Two-factor sign-in reset by the owner"},
    "user.delete":           {"rows": False, "label": "User deleted"},
    "database.add":          {"rows": False, "label": "Database added"},
    "database.clone":        {"rows": False, "label": "Database copied"},
    "database.detach":       {"rows": False, "label": "Database detached"},
    "customer.create":       {"rows": False, "label": "Customer created"},
    "customer.active":       {"rows": False, "label": "Customer suspended or activated"},
    "customer.settings":     {"rows": False, "label": "Customer limits or plan changed"},
    "customer.send_reset":   {"rows": False, "label": "Password reset sent to a customer"},
    "snapshot.schedule":     {"rows": False, "label": "Snapshot schedule changed"},
    "snapshot.create":       {"rows": False, "label": "Snapshot created"},
    "snapshot.delete":       {"rows": False, "label": "Snapshot deleted"},
    "copy.key":              {"rows": False, "label": "Key for copies set"},               # T2436
    "copy.create":           {"rows": False, "label": "Copy of all data started"},         # T2436
    "copy.download":         {"rows": False, "label": "Copy of all data downloaded"},      # T2436
    "copy.daily":            {"rows": False, "label": "Daily copy changed"},               # T2436
    "copy.upload":           {"rows": False, "label": "Upload of a copy started"},         # T2436
    "copy.upload_result":    {"rows": False, "label": "Upload of a copy ended"},           # T2436
    "copy.upload_undo":      {"rows": False, "label": "Upload of a copy undone"},          # T2436
    "copy.delete":           {"rows": False, "label": "Copy of all data deleted"},         # T2436
    "table_access.set":      {"rows": False, "label": "Table access changed"},
    "field_roles.set":       {"rows": False, "label": "Field roles changed"},   # T2256
    "roles.set":             {"rows": False, "label": "Roles changed"},
    "interface.publish":     {"rows": False, "label": "Interface published"},
    "interface.deleted_table_files_remove":     {"rows": False, "label": "Leftovers of a deleted table removed"},
    "record_layout.save":    {"rows": False, "label": "Record layout saved"},
    "sidebar.save":          {"rows": False, "label": "Menu saved"},
    "sidebar.unlinked_page_delete": {"rows": False, "label": "Unlinked page deleted"},
    "sidebar.logo_set":      {"rows": False, "label": "Logo changed"},
    "sidebar.logo_delete":   {"rows": False, "label": "Logo removed"},
    "page_config.save":      {"rows": False, "label": "Page saved"},
    "page_config.duplicate": {"rows": False, "label": "Page duplicated"},
    "integration.test":      {"rows": False, "label": "Integration tested"},
    "webhook.create":        {"rows": False, "label": "Webhook created"},
    "webhook.update":        {"rows": False, "label": "Webhook changed"},
    "webhook.delete":        {"rows": False, "label": "Webhook deleted"},
    "webhook.reactivate":    {"rows": False, "label": "Webhook reactivated"},
    "api_token.mint":        {"rows": False, "label": "API token minted"},
    "api_token.permissions": {"rows": False, "label": "API token permissions changed"},
    "api_token.regenerate":  {"rows": False, "label": "API token regenerated"},
    "api_token.reveal":      {"rows": False, "label": "API token revealed"},
    "api_token.revoke":      {"rows": False, "label": "API token revoked"},
    "api_token.scope_sync":  {"rows": False, "label": "API token took in new tables (All tables)"},
    "ai.settings": {
        "rows": False, "label": "AI settings changed",
        "why": "T1805: the AI kill-switch and the three budgets. A SAFETY control, "
               "so the question it has to answer is 'who turned this off, and when' "
               "-- and until this route existed the only writer was an operator "
               "editing tenant_settings/ai.json on the machine, which leaves no "
               "trace at all. Carries no table_id, so listing it here is what keeps "
               "a table-scoped query dropping it a DECISION rather than an accident.",
    },
    "widget_boundary.panel": {
        "rows": False, "label": "Widget boundary switched",
        "why": "T2161: the per-workspace switch that makes a widget's designer filter a "
               "boundary on every panel read. A DATA-ACCESS control: turning it on cuts "
               "what every role reads, turning it off opens it again, so 'who switched "
               "it, and when' must be answerable. No table_id.",
    },
    "ai.profile": {
        "rows": False, "label": "AI company profile changed",
        "why": "T2110: the industry / about / vocabulary text the in-panel assistant is "
               "told about the company. Owner-written context that steers every answer, "
               "so 'who changed what it was told' must be answerable. No table_id."
    },
    "ai_proposal.status": {
        "rows": False, "label": "AI proposal status changed",
        "why": "T2072: applying / applied / undone / rejected / failed of a stored AI "
               "proposal (panel.ai_proposals). An admin act about a PROPOSAL, not a "
               "row: the ops it ran are audited by the routes that ran them, each "
               "carrying source='ai' and the origin (T2071), so listing this one in a "
               "row stream would count every AI change twice.",
    },
    "ai_proposal.part_removed": {
        "rows": False, "label": "AI proposal: part taken out",
        "why": "T2519: a reviewer took one step out of a waiting proposal with linked steps "
               "(POST /api/ai-builder/proposals/{id}/drop). Nothing in the data changes; the "
               "line says who made the proposal smaller before it was applied.",
    },
    "automation.create":      {"rows": False, "label": "Automation created"},
    "automation.delete":      {"rows": False, "label": "Automation deleted"},
    "automation.publish":     {"rows": False, "label": "Automation published"},
    "automation.test_arm":    {"rows": False, "label": "Automation test armed"},
    "automation.update":      {"rows": False, "label": "Automation updated"},
    "automation.node.create": {"rows": False, "label": "Automation step added"},
    "automation.node.delete": {"rows": False, "label": "Automation step deleted"},
    "automation.node.update": {"rows": False, "label": "Automation step updated"},
    "automation_email": {
        "rows": False, "label": "Email sent by an automation",
        "why": "T1746: carries no table_id, so a table-scoped row stream would "
               "drop it silently; listing it makes that a decision. The send "
               "stays in the owner-facing audit query, which is where 'what did "
               "this workspace email out' is actually asked.",
    },

    # ── recovery DOES carry a table_id (measured 2026-09-10: restore_schema 12,
    #    undo_restore 10, restore_rows, sandbox_*), so without an explicit
    #    decision an owner-level restore would appear in every technician's
    #    stream. This is the case that makes "everything with a table_id" wrong.
    "recovery_restore_rows":   {"rows": False, "label": "Rows restored"},
    "recovery_restore_schema": {"rows": False, "label": "Schema restored"},
    "recovery_restore_table":  {"rows": False, "label": "Table restored"},
    "recovery_restore_tenant": {"rows": False, "label": "Workspace restored"},
    "recovery_sandbox_add":    {"rows": False, "label": "Recovery sandbox: row added"},
    "recovery_sandbox_delete": {"rows": False, "label": "Recovery sandbox: row deleted"},
    "recovery_sandbox_edit":   {"rows": False, "label": "Recovery sandbox: row edited"},
    "recovery_undo_restore":   {"rows": False, "label": "Restore undone"},

    "transition_denied": {
        "rows": False, "label": "Stage move refused",
        "why": "T1756: it carries a table_id AND a row_id, so a naive filter "
               "would ride it into every row stream -- and it is not a change to "
               "that row: nothing happened. Two reasons to keep it out. A "
               "record's history that lists attempts alongside edits stops "
               "answering 'what is this record' honestly, and the row would tell "
               "every reader that somebody TRIED a move they were not allowed, "
               "which is a different disclosure from what a history is for. Kept "
               "for the operator's question 'why can't I move this' (T1756 S5), "
               "which is a query, not a feed.",
    },
    "form_link_mint": {"rows": False, "label": "Public link minted"},
    "automation_key.create": {"rows": False, "label": "Automation key created"},   # T2426
    "automation_key.revoke": {"rows": False, "label": "Automation key revoked"},
    "form_link_submit": {
        "rows": False, "label": "Public form submitted",
        "why": "Measured 2026-09-10: a public submit writes TWO entries -- the "
               "row change as a normal `create`, already carried, and this one as "
               "provenance -- so including it would double every submission.",
    },
}


class UnknownAuditAction(ValueError):
    """Raised for an action that is not in AUDIT_ACTIONS -- see _check_action."""


# ⚠ STRICT IS OPT-IN, AND THAT IS DELIBERATE. log_change is fail-open on purpose:
# a hiccup in the audit path must never fail the user's request, and refusing an
# unregistered action at RUNTIME would turn a missing dictionary entry into a 500
# on a live write -- trading a silent audit gap for a visible outage, which is a
# worse trade than the one it fixes. So the serving path stays loud-but-open, and
# the HARD failure lives where the mistake is made: check_audit_actions.py (run by
# edablo-lint on any file containing log_change, and by CI) sets AUDIT_STRICT=1
# and gets an exception. The registry is the single source either way.
_STRICT = os.getenv("AUDIT_STRICT") == "1"


def _check_action(action):
    """Registry membership. Raises under AUDIT_STRICT, otherwise says so loudly
    and lets the row through -- losing the audit row helps nobody."""
    if action in AUDIT_ACTIONS:
        return
    msg = (f"unregistered audit action {action!r} -- add it to AUDIT_ACTIONS in "
           f"backend/audit.py with rows=True (a change to one row) or rows=False "
           f"(an admin act), and a label")
    if _STRICT:
        raise UnknownAuditAction(msg)
    print(f"[AUDIT] {msg}")


def row_actions():
    """Actions that belong in a row-scoped stream."""
    return tuple(a for a, m in AUDIT_ACTIONS.items() if m["rows"])


def excluded_actions():
    """Actions deliberately kept OUT of a row-scoped stream."""
    return tuple(a for a, m in AUDIT_ACTIONS.items() if not m["rows"])


def action_label(action):
    """Human word for an action; the raw key is never a label."""
    entry = AUDIT_ACTIONS.get(action)
    return entry["label"] if entry else str(action or "").replace("_", " ").replace(".", " ").capitalize()


def _with_provenance(changes, source):
    """T2071: (changes, source) with the request's AI provenance folded in.
    `source` is overridden only from its default: a row an automation or the
    auth path labels itself is not a human click wearing an AI header."""
    prov = get_provenance()
    if not prov:
        return changes, source
    return _stamp_provenance(changes), ("ai" if source == "panel" else source)


def write_source(current):
    """T2629: the `source` of a write that came in with a personal token (n8n, a script):
    'token'. An AI proposal applied through a token stays 'ai' (_with_provenance)."""
    pat = ((current or {}).get("session") or {}).get("pat") if isinstance(current, dict) else None
    return "token" if pat and not get_provenance() else "panel"


def _secret_fields(cur, table_id):
    """[(id, name)] of the password fields of a table."""
    if table_id is None:
        return []
    cur.execute(
        "SELECT f.id, f.name FROM django_content_type c JOIN database_field f ON f.content_type_id = c.id "
        "WHERE c.model = ANY(%s) AND f.table_id = %s", (list(SECRET_MODELS), int(table_id)))
    return cur.fetchall()


def secret_cols_of(cur, table_id):
    """'field_<id>' of the password columns of a table (T2719)."""
    return {f"field_{r[0]}" for r in _secret_fields(cur, table_id)}


def secret_field_keys(cur, table_id):
    """The same fields under both names a history snapshot may use: 'field_<id>' and,
    in one from before T85, the title (T2726)."""
    return {k for fid, name in _secret_fields(cur, table_id) for k in (f"field_{fid}", name)}


def mask_secrets(changes, cols):
    """History keeps that a password changed, never the value (T2719). Handles both
    shapes: {col: {old, new}} and {"row": {col: value}}."""
    if not cols or not isinstance(changes, dict):
        return changes

    def hide(v):
        if isinstance(v, dict) and ("old" in v or "new" in v):
            return {k: hide(x) for k, x in v.items()}
        return HIDDEN_VALUE if v not in (None, "") else v

    out = {k: hide(v) if k in cols else v for k, v in changes.items()}
    if isinstance(out.get("row"), dict):
        out["row"] = mask_secrets(out["row"], cols)
    return out


def log_change(action, table_id, row_id, changes, current=None, source="panel"):
    """Insert one append-only audit row. Swallows all errors (fail-open)."""
    _check_action(action)
    try:
        changes, source = _with_provenance(changes, source)
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                changes = mask_secrets(changes, secret_cols_of(cur, table_id))
                cur.execute(
                    "INSERT INTO panel.audit_log (actor, tenant_id, action, table_id, row_id, changes, source) "
                    "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)",
                    (
                        _actor(current),
                        _tenant(current),
                        action,
                        int(table_id) if table_id is not None else None,
                        int(row_id) if row_id is not None else None,
                        _j(changes),
                        source,
                    ),
                )
        finally:
            conn.close()
    except Exception as e:
        print(f"[AUDIT] log failed: {e}")


# T1788: KTO PISZE DO DZIENNIKA -- jedna lista, czytana przez DWA narzedzia:
# backend/scripts/check_audit_actions.py (bramka, edablo-lint) i
# backend/scripts/test_audit_stream.py (ten sam skan w CI). Oba skanuja AST
# szukajac literalu w pierwszym argumencie. Gdy doszedl `log_auth`, nauczylem
# o nim tylko bramke -- i test w CI zaczerwienil sie na tym samym pliku
# dwadziescia minut pozniej. Stad lista TUTAJ: dwie kopie nazw to dwie okazje,
# zeby nastepny wrapper znowu rozjechal te dwa narzedzia.
AUDIT_WRITER_FUNCS = ("log_change", "log_changes_bulk", "log_auth", "admin_act")   # admin_act: T2443, admin_audit.py


def log_auth(action, login, tenant_id, ip=None, **extra):
    """T1788: jedno zdarzenie uwierzytelnienia. Fail-open jak `log_change`.

    ⚠ ISTNIEJE, BO PRZY LOGOWANIU NIE MA `current`. `_actor`/`_tenant` wywodza
    aktora z sesji, a przy PROBIE logowania sesji jeszcze nie ma -- i przy
    NIEUDANEJ nie bedzie wcale. Bez tego kazde z pieciu miejsc wolajacych
    musialoby skladac atrape slownika samo, a piec kopii tej samej atrapy to
    piec okazji, zeby jedna z nich zapisala `None` zamiast loginu.

    `ip` to adres z OSTATNIEGO przeskoku X-Forwarded-For (`attempt_guard.client_ip`),
    ten sam, na ktorym opiera sie limiter prob -- wczesniejsze wpisy pochodza od
    klienta i dalyby sie podrobic (T1424).
    """
    current = {"session": {"login": login, "tenant_id": tenant_id},
               "tenant_id": tenant_id}
    changes = {"ip": ip or None}
    changes.update({k: v for k, v in extra.items() if v is not None})
    log_change(action, None, None, changes, current=current, source="auth")


def log_changes_bulk(action, table_id, row_ids, changes_by_id, current=None, source="panel"):
    """Insert MANY audit rows in one transaction (T1116 S2).

    log_change() opens a pooled connection and commits per call, so a 431-row
    bulk delete meant 431 checkouts and 431 commits inside the request. T1104
    measured that whole panel-side overhead at 4-30% of a batch write, so this is
    hygiene rather than the cure for latency -- but it is free hygiene.

    Same fail-open contract as log_change: audit plumbing must never block or
    fail a write that already happened. The actor still comes from `current`,
    i.e. the human -- T1102's scoped trash restore decides "your own deletion"
    from this column, so a background worker must pass the requesting user's
    `current` through rather than identify as itself.
    """
    if not row_ids:
        return
    _check_action(action)
    try:
        actor, tenant = _actor(current), _tenant(current)
        tid = int(table_id) if table_id is not None else None
        _, source = _with_provenance({}, source)
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                secret = secret_cols_of(cur, tid)
                rows = [(actor, tenant, action, tid, int(rid),
                         _j(mask_secrets(_with_provenance((changes_by_id or {}).get(rid, {}), source)[0], secret)), source)
                        for rid in row_ids]
                cur.executemany(
                    "INSERT INTO panel.audit_log (actor, tenant_id, action, table_id, row_id, changes, source) "
                    "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)",
                    rows,
                )
        finally:
            conn.close()
    except Exception as e:
        print(f"[AUDIT] bulk log failed ({len(row_ids)} rows): {e}")


ACTIVITY_WINDOW_DAYS = 30   # T1966: how far back the Users list counts changes


def actor_activity(tenant_id, days=ACTIVITY_WINDOW_DAYS):
    """T1966: per-person activity for the owner's Users list, in one grouped read.

    Returns {login: {"last": epoch, "d7": n, "d30": n}} for every actor of this
    tenant with at least one entry in the window. Auth events (`source='auth'`,
    written by log_auth) are left out on purpose: sign-in already has its own
    column (`last_login`), and counting it here would make a person who only
    looks at the panel read as "active" in the same way as one who edits it.

    The window is the whole query, not a filter on top of it -- the
    (tenant_id, ts) index answers it without touching older rows, so the list
    costs the same on a tenant with a year of history. A person with no change
    in the window is simply absent (the caller reads that as "none"), which is
    also why "last" here means "last change in the window", never "ever".

    Fail-soft: the Users list must still load when the audit read fails -- the
    caller gets {} and every person reads as "no recent changes"."""
    key = (tenant_id or "").strip().lower()
    if not key:
        return {}
    try:
        conn = pg_connect(connect_timeout=3)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT lower(actor), extract(epoch FROM max(ts))::bigint, "
                    "       count(*) FILTER (WHERE ts > now() - interval '7 days'), "
                    "       count(*) "
                    "FROM panel.audit_log "
                    "WHERE tenant_id = %s AND actor IS NOT NULL "
                    "  AND source IS DISTINCT FROM 'auth' "
                    "  AND ts > now() - make_interval(days => %s) "
                    "GROUP BY 1",
                    (key, int(days)))
                rows = cur.fetchall()
        finally:
            conn.close()
    except PgError as e:
        print(f"[AUDIT] actor_activity failed for {key}: {e}")
        return {}
    return {login: {"last": int(last), "d7": int(d7), "d30": int(d30)}
            for login, last, d7, d30 in rows if login}


def annotate_activity(users, tenant_id):
    """T1966: stamp lastChange / changes7d / changes30d onto each user dict of
    GET /api/provision/users (in place) and return the extra top-level keys of
    that response. Lives here, not in the router, so the route stays one line
    (router_provision.py is at its size cap) and the window has one owner."""
    activity = actor_activity(tenant_id)
    for u in users:
        a = activity.get((u.get("email") or "").lower()) or {}
        u["lastChange"] = a.get("last")   # newest change in the window, or None
        u["changes7d"] = a.get("d7", 0)
        u["changes30d"] = a.get("d30", 0)
    return {"activityWindowDays": ACTIVITY_WINDOW_DAYS}


_RESERVED_ROW_KEYS = ("id", "Id", "order")


def rekey_changes(d, title_to_col):
    """T85-S0: re-key a flat changes/row dict from the field TITLE to the stable
    'field_<id>' key (rename-proof), so role-based value redaction keeps matching
    a field across a RENAME. Only top-level KEYS change -- VALUES are never
    touched. Reserved meta keys (id/Id/order) and any key absent from the map pass
    through unchanged. A missing/empty map returns ``d`` unchanged (fail-open:
    stores legacy title keys, which the read path handles as passthrough)."""
    if not isinstance(d, dict) or not title_to_col:
        return d
    out = {}
    for k, v in d.items():
        out[k if k in _RESERVED_ROW_KEYS else title_to_col.get(k, k)] = v
    return out


def purge_old(force=False):
    """Shrink, then drop, old audit rows. Returns (shrunk, purged).

    Rate-limited to once an hour per process: the callers are hot-ish paths
    (process startup with force=True, and every /api/audit/record read), and the
    work is a full-table UPDATE + DELETE, so it must not run per request.

    Stage 1 strips only `row`, and only from delete/create entries. Everything
    else in the payload survives -- `duplicated_from`, an update's field diffs,
    the automation/api_token/recovery actions whose whole value IS the trail.
    Stage 2 is unconditional by age: this table is append-only, so unlike
    write_jobs there is no live state here that could look old and still matter.

    Same fail-open contract as the rest of this module: retention failing must
    never surface to a user who only asked to see a record's history.
    """
    global _last_purge
    now = time.monotonic()
    with _purge_lock:
        if not force and (now - _last_purge) < _PURGE_EVERY_S:
            return (0, 0)
        _last_purge = now
    try:
        conn = pg_connect(connect_timeout=3)
    except Exception as e:
        print(f"[T1146] audit retention skipped: {e}")
        return (0, 0)
    try:
        with conn, conn.cursor() as cur:
            # Stage 1: drop the snapshot, keep the event and its marker.
            cur.execute(
                "UPDATE panel.audit_log "
                "SET changes = (changes - 'row') || %s::jsonb "
                "WHERE action = ANY(%s) "
                "  AND ts < now() - make_interval(days => %s) "
                "  AND changes ? 'row'",
                (_j({PRUNED_KEY: True}), list(_SNAPSHOT_ACTIONS), SHRINK_AFTER_DAYS),
            )
            shrunk = cur.rowcount
            # Stage 2: the event itself expires.
            cur.execute(
                "DELETE FROM panel.audit_log "
                "WHERE ts < now() - make_interval(months => %s)",
                (PURGE_AFTER_MONTHS,),
            )
            purged = cur.rowcount
        return (shrunk, purged)
    except Exception as e:
        print(f"[T1146] audit retention failed: {e}")
        return (0, 0)
    finally:
        conn.close()
