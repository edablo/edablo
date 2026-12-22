# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/migrations.py -- T2341 (epic T719): versioned, forward-only schema
# migrations, run at startup by a self-hosted installation.
#
# WHAT IT IS FOR. A self-hosted installation is updated like n8n:
# `docker compose pull && docker compose up -d`. The new code may need a field
# the installed control plane does not have, or a changed `panel.*` table. This
# module is the one place that brings an installed database up to what the code
# expects -- in order, once, under a lock, and never half-way.
#
# THE MODEL
#   * MIGRATIONS below is the ordered list. A migration has a number, a name and
#     a function. Numbers only grow; a released migration is never edited,
#     renumbered or removed -- a fix is the next migration.
#   * `panel.schema_migrations` (Postgres) is the ledger: one row per applied
#     migration, with the app version that applied it. "The schema version" of
#     an installation is the highest number in it.
#   * At startup (EDABLO_MODE=single) the bootstrap calls `run_pending`: every
#     migration not in the ledger runs, lowest first. The ledger row is written
#     in the SAME transaction as the migration's own SQL.
#   * A migration that fails stops the start. Nothing after it runs, the panel
#     does not come up, and the message names the migration and the cause.
#     Migrations already applied stay applied; the next start resumes at the
#     failed one.
#   * EVERY MIGRATION IS IDEMPOTENT. Changes in Baserow (a new field in the
#     control plane) cannot be rolled back with the Postgres transaction, so a
#     migration that died half-way MUST be safe to run again from the top:
#     find-or-create, ADD COLUMN IF NOT EXISTS, UPDATE ... WHERE still-old.
#   * FORWARD ONLY. A database whose ledger is ahead of this code (an older
#     image started on a newer database) refuses to start in `single`.
#
# FRESH INSTALLATION = bootstrap + every migration. The bootstrap creates the
# control plane from control_plane.SCHEMA as it is TODAY, then all migrations
# run and find their work already done. There is no second "fresh install"
# description to keep in step: a new control-plane table or field is ONE entry
# in control_plane.SCHEMA plus a migration whose body is `ctx.sync_control_plane()`.
#
# OUR SERVERS (EDABLO_MODE unset / multi) -- nothing runs at startup, and nothing
# is written. They predate the ledger, so migrations up to MULTI_BASELINE count
# as applied there without a row saying so. Two reasons it is not automatic:
#   - beta and LIVE are two versions of the code on ONE database, so "migrate at
#     startup" would let a beta deploy change the schema under LIVE;
#   - the control plane there is production app 271, and its ids are literals in
#     control_plane.DEFAULTS. This runner has NO code path that changes Baserow
#     in `multi`: a control-plane migration is done by hand there and recorded
#     with --mark-applied.
# A later `panel`-scope migration is applied on our servers explicitly:
#   python3 -m backend.migrations --apply
#
#   python3 -m backend.migrations                  status (writes nothing)
#   python3 -m backend.migrations --apply          apply what is pending
#   python3 -m backend.migrations --mark-applied N record N as done by hand (multi)
#   python3 -m backend.migrations --record-baseline  write the ledger for an
#                                                  installation that predates it
#
# IMPORT RULE (same as bootstrap.py): top level imports only the standard
# library, version and control_plane. A migration that needs another backend
# module imports it inside its function.
from __future__ import annotations

import os
import sys
import time

from . import control_plane as cp
from .version import APP_VERSION

LEDGER = "panel.schema_migrations"
LOCK_KEY = 2341_0719          # pg_advisory_lock id: one migration run at a time

PANEL = "panel"               # changes Postgres `panel.*` only
CONTROL_PLANE = "control_plane"   # changes the control plane in Baserow

# Our servers were running before the ledger existed. Every migration up to and
# including this number describes a state they already had, and is treated as
# applied there. NEVER raise it to "skip" a migration on our servers: apply the
# migration (or do it by hand and --mark-applied) so the ledger says what happened.
MULTI_BASELINE = 1


class MigrationError(RuntimeError):
    """A migration could not be applied, or the database is ahead of the code.
    The message is written for the person who has to fix it."""


def log(msg: str) -> None:
    print(f"[migrations] {msg}", flush=True)


class Migration:
    def __init__(self, version: int, name: str, run, scope: str = PANEL):
        self.version, self.name, self.run, self.scope = version, name, run, scope


class Ctx:
    """What a migration works with.

    cur     a cursor on the Baserow database, inside this migration's transaction
    mode    "single" | "multi"
    doc     the control-plane id map (single; None in multi)
    """

    def __init__(self, cur, mode: str, doc=None, sync_schema=None):
        self.cur, self.mode, self.doc = cur, mode, doc
        self._sync_schema = sync_schema

    def sync_control_plane(self) -> None:
        """Bring the control plane in Baserow up to control_plane.SCHEMA: every
        table and field that is missing BY NAME is created, nothing existing is
        changed, and the id map is stored. The whole body of an additive
        control-plane migration."""
        if self.mode != "single" or self._sync_schema is None:
            raise MigrationError(
                "this migration changes the control plane in Baserow, which is never done "
                "automatically outside EDABLO_MODE=single (see the header of backend/migrations.py)")
        self._sync_schema(self)


# ── the migrations ───────────────────────────────────────────────────────────
def _m0001_panel_tables(ctx: Ctx) -> None:
    """The four `panel.*` tables that are READ on an ordinary page load (2FA
    state, AI usage, the two audit logs) but created only by a write -- or, for
    the audit logs, by an SQL file applied by hand on our servers years ago. On
    an empty database every such read failed and left its connection behind
    (KL-1236, T2345). All statements are CREATE ... IF NOT EXISTS."""
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("audit_log.sql", "schema_audit.sql"):
        with open(os.path.join(here, "scripts", "sql", name), encoding="utf-8") as f:
            ctx.cur.execute(f.read())
    from . import ai_usage, twofa
    twofa._ensure_table()      # its own connection; CREATE IF NOT EXISTS, so repeatable
    ai_usage._ensure(ctx.cur)


# Append only. To add one: the next number, a name a person can read in a log,
# and a function taking a Ctx. A new `panel.*` table that is read before it is
# written, a changed column, a backfill -> scope PANEL. A new table or field in
# control_plane.SCHEMA -> scope CONTROL_PLANE with `lambda ctx: ctx.sync_control_plane()`.
MIGRATIONS: list[Migration] = [
    Migration(1, "panel tables read before their first write", _m0001_panel_tables, PANEL),
]


def latest_version(migrations=None) -> int:
    ms = MIGRATIONS if migrations is None else migrations
    return max((m.version for m in ms), default=0)


def _validate(migrations) -> None:
    seen = 0
    for m in migrations:
        if m.version != seen + 1:
            raise MigrationError(
                f"the migration list is not 1, 2, 3 ...: {m.version} ({m.name!r}) follows {seen}")
        if m.scope not in (PANEL, CONTROL_PLANE):
            raise MigrationError(f"migration {m.version} has an unknown scope {m.scope!r}")
        seen = m.version


# ── ledger ───────────────────────────────────────────────────────────────────
def read_ledger(cur):
    """{version: {"name", "applied_at", "app_version", "note"}}, or None when the
    ledger table does not exist. Reads only."""
    cur.execute("SELECT to_regclass(%s)", (LEDGER,))
    if cur.fetchone()[0] is None:
        return None
    cur.execute(f"SELECT version, name, applied_at, app_version, note FROM {LEDGER} ORDER BY version")
    return {int(v): {"name": n, "applied_at": a, "app_version": av, "note": note}
            for v, n, a, av, note in cur.fetchall()}


def _ensure_ledger(cur) -> None:
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute(f"CREATE TABLE IF NOT EXISTS {LEDGER} ("
                "version integer PRIMARY KEY, name text NOT NULL, "
                "applied_at timestamptz NOT NULL DEFAULT now(), "
                "app_version text NOT NULL, duration_ms integer NOT NULL DEFAULT 0, "
                "note text NOT NULL DEFAULT '')")


def _record(cur, m: Migration, duration_ms: int = 0, note: str = "") -> None:
    cur.execute(f"INSERT INTO {LEDGER} (version, name, app_version, duration_ms, note) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (version) DO NOTHING",
                (m.version, m.name, APP_VERSION, int(duration_ms), note))


def state(cur, mode: str, migrations=None) -> dict:
    """Where this database stands against this code. Reads only.

    current   highest applied migration (0 = none)
    latest    highest migration this code carries
    pending   [version, ...] this code has and the database has not
    recorded  True when the ledger table exists
    baseline  multi only: migrations counted as applied without a ledger row
    ahead     highest ledger version this code does NOT know, or 0
    """
    ms = MIGRATIONS if migrations is None else migrations
    ledger = read_ledger(cur)
    applied = set(ledger or {})
    implicit = []
    if mode != "single":
        implicit = [m.version for m in ms if m.version <= MULTI_BASELINE and m.version not in applied]
        applied |= set(implicit)
    latest = latest_version(ms)
    return {
        "current": max(applied, default=0),
        "latest": latest,
        "pending": [m.version for m in ms if m.version not in applied],
        "recorded": ledger is not None,
        "baseline": implicit,
        "ahead": max((v for v in applied if v > latest), default=0),
        "applied_by": {v: r["app_version"] for v, r in (ledger or {}).items()},
    }


def _ahead_message(st: dict) -> str:
    by = st["applied_by"].get(st["ahead"]) or "a newer version"
    return (f"this database is at schema version {st['ahead']} (applied by edablo {by}), but this is "
            f"edablo {APP_VERSION}, which only knows schema version {st['latest']}. An older version "
            "cannot run on a newer database. Start the version that was running before (or a newer "
            "one), or restore the backup taken before the update. Nothing was changed.")


# ── running ──────────────────────────────────────────────────────────────────
def run_pending(conn, mode: str, doc=None, sync_schema=None, fresh: bool = False,
                migrations=None, only_scope=None) -> dict:
    """Apply every pending migration, lowest first, each in its own transaction
    together with its ledger row. `conn` must be in autocommit mode. Raises
    MigrationError on the first failure -- later migrations do not run.

    fresh        the installation was created by this very start: no backup
                 reminder (there is nothing to lose yet)
    only_scope   multi: apply only migrations of this scope; a pending migration
                 of another scope stops the run with instructions
    -> {"applied": [version, ...], "state": <state after>}
    """
    ms = MIGRATIONS if migrations is None else migrations
    _validate(ms)
    cur = conn.cursor()
    cur.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
    try:
        st = state(cur, mode, ms)
        if st["ahead"]:
            raise MigrationError(_ahead_message(st))
        todo = [m for m in ms if m.version in st["pending"]]
        if not todo:
            return {"applied": [], "state": st}
        if not fresh:
            log(f"{len(todo)} schema migration(s) to apply: schema version {st['current']} -> "
                f"{todo[-1].version} (edablo {APP_VERSION}).")
            log("REMINDER: an update changes the database. If there is no backup from before this "
                "update, stop now and take one -- migrations only go forward.")
        applied = []
        ledger_ready = False
        for m in todo:
            if only_scope and m.scope != only_scope:
                raise MigrationError(
                    f"migration {m.version} ({m.name!r}) changes the control plane in Baserow. On our "
                    "servers that is production app 271 and is never changed automatically: make the "
                    "change by hand with the maintainer's consent, add the new ids to control_plane.DEFAULTS, "
                    f"then record it with: python3 -m backend.migrations --mark-applied {m.version}"
                    + (f". Applied before it in this run: {applied}." if applied else ""))
            if not ledger_ready:      # after the refusal above: a refused run writes NOTHING
                _ensure_ledger(cur)
                for v in st["baseline"]:
                    # multi, first write of the ledger: say out loud what was assumed
                    _record(cur, next(x for x in ms if x.version == v),
                            note="baseline: predates the ledger")
                ledger_ready = True
            t0 = time.time()
            cur.execute("BEGIN")
            try:
                m.run(Ctx(cur, mode, doc=doc, sync_schema=sync_schema))
                _record(cur, m, duration_ms=(time.time() - t0) * 1000)
                cur.execute("COMMIT")
            except Exception as e:   # noqa: BLE001 -- reported in full, then the start stops
                try:
                    cur.execute("ROLLBACK")
                except Exception as e2:   # noqa: BLE001 -- the connection itself is gone
                    log(f"rollback of migration {m.version} did not run: {e2}")
                raise MigrationError(
                    f"migration {m.version} ({m.name!r}) failed: {type(e).__name__}: {e}\n"
                    f"  The schema stays at version {(applied or [st['current']])[-1]}; edablo does not "
                    "start on a half-updated database.\n"
                    "  Fix the cause and start again (the migration is safe to repeat), or go back to "
                    "the previous version"
                    + (" -- its database is unchanged." if not applied else
                       " together with the backup taken before the update.")) from e
            applied.append(m.version)
            log(f"applied {m.version}: {m.name} ({time.time() - t0:.1f}s)")
        st = state(cur, mode, ms)
        log(f"schema version {st['current']} (edablo {APP_VERSION})")
        return {"applied": applied, "state": st}
    finally:
        try:
            cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
        except Exception as e:   # noqa: BLE001 -- closing the connection releases it anyway
            log(f"advisory lock not released explicitly: {e}")


# ── what the running app reports (/api/version) ──────────────────────────────
_REPORT = {"at": 0.0, "value": None}


def remember(st: dict) -> None:
    """Called by the bootstrap with the state it just established."""
    _REPORT["at"], _REPORT["value"] = time.time(), _public(st)


def _public(st: dict) -> dict:
    return {"current": st["current"], "latest": st["latest"], "pending": st["pending"],
            "recorded": st["recorded"]}


def report(max_age: float = 60.0) -> dict | None:
    """The schema state for /api/version: one small read, cached. None when the
    database could not be asked -- the caller shows the app version alone."""
    if _REPORT["value"] is not None and time.time() - _REPORT["at"] < max_age:
        return _REPORT["value"]
    from contextlib import closing
    from .pg import PgError, pg_connect
    try:
        with closing(pg_connect(_apply_snapshot=False, connect_timeout=3)) as conn:
            st = state(conn.cursor(), "single" if cp._self_hosted() else "multi")
    except PgError as e:
        log(f"schema state not readable: {e}")
        return _REPORT["value"]
    remember(st)
    return _REPORT["value"]


# ── CLI ──────────────────────────────────────────────────────────────────────
def _cli_connect():
    from .pg import _direct_connect
    conn = _direct_connect(_apply_snapshot=False, connect_timeout=5)   # conn-ok: closed by main()
    conn.autocommit = True
    return conn


def _print_status(st: dict, mode: str) -> None:
    log(f"edablo {APP_VERSION}, mode {mode}")
    log(f"schema version {st['current']} of {st['latest']}"
        + ("" if st["recorded"] else "  (no ledger table yet)"))
    if st["baseline"]:
        log(f"counted as applied without a ledger row (this installation predates the ledger): {st['baseline']}")
    if st["ahead"]:
        log("AHEAD: " + _ahead_message(st))
    for v in st["pending"]:
        m = next(m for m in MIGRATIONS if m.version == v)
        log(f"pending {v}: {m.name} [{m.scope}]")
    if not st["pending"] and not st["ahead"]:
        log("nothing pending")


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="edablo schema migrations")
    ap.add_argument("--apply", action="store_true", help="apply pending migrations")
    ap.add_argument("--mark-applied", type=int, metavar="N",
                    help="multi: record migration N as done by hand (runs nothing)")
    ap.add_argument("--record-baseline", action="store_true",
                    help="multi: create the ledger and write the baseline rows (runs nothing)")
    a = ap.parse_args(argv)
    # T2358: "single" names the REGIME here -- an installation that runs its own
    # migrations at start, i.e. every self-hosted one, whether it serves one company
    # or many. "multi" is our servers.
    single = cp._self_hosted()
    mode = "single" if single else "multi"
    try:
        if single and (a.apply or a.mark_applied or a.record_baseline):
            if a.mark_applied or a.record_baseline:
                log("--mark-applied / --record-baseline are for our multi-tenant servers only")
                return 2
            # One path, the one a start takes: bootstrap, then the migrations.
            from . import bootstrap
            bootstrap.ensure_installation()
            return 0
        conn = _cli_connect()
        try:
            cur = conn.cursor()
            if a.apply:
                out = run_pending(conn, mode, only_scope=PANEL)
                if not out["applied"]:
                    log("nothing to apply")
                return 0
            if a.mark_applied or a.record_baseline:
                st = state(cur, mode)
                m = None
                if a.mark_applied:
                    m = next((x for x in MIGRATIONS if x.version == a.mark_applied), None)
                    if m is None or m.version not in st["pending"]:
                        log(f"{a.mark_applied} is not a pending migration")
                        return 2
                    if any(v < m.version for v in st["pending"]):
                        log(f"apply or mark the earlier pending migration(s) first: "
                            f"{[v for v in st['pending'] if v < m.version]}")
                        return 2
                cur.execute("BEGIN")
                _ensure_ledger(cur)
                for v in st["baseline"]:
                    _record(cur, next(x for x in MIGRATIONS if x.version == v),
                            note="baseline: predates the ledger")
                if m is not None:
                    _record(cur, m, note="marked applied by hand")
                cur.execute("COMMIT")
                log("recorded" + (f" {m.version}: {m.name}" if m else " the baseline"))
            _print_status(state(cur, mode), mode)
            return 0
        finally:
            conn.close()
    except MigrationError as e:
        log(f"FAILED: {e}")
        return 1
    except Exception as e:   # noqa: BLE001 -- BootstrapError (single) or a connection failure
        log(f"FAILED: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
