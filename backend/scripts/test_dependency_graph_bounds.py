#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1215: the two bounds on permissions_fields._dependency_graph() are bounds on the
WAIT, never on the ANSWER.

Hermetic: the probe and the connection are both stubbed, so this runs in CI with
no PostgreSQL and on the server with one, and means the same thing in both.

What it locks down, in order of how much it would cost to lose:

  1. A dead PG with a warm cache still returns the PREVIOUS graph. An empty one
     would un-block every field that transitive role gating had blocked -- the
     one failure here with a security consequence rather than a speed one.
  2. A dead PG with a COLD cache RAISES (T2444). It used to answer "no
     dependencies", so after a restart a formula over a hidden field was readable
     until the database came back. The field gate turns the raise into a refusal
     only where the tenant hides something.
  3. The negative cache stops the RETRY, so N calls cost one probe, not N.
  4. Recovery is not blocked by the negative cache once its window passes.
"""
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(_HERE)))

# T1482: _dependency_graph and its cache moved to permissions_fields. This
# guard REBINDS module state (_DEP_FAIL_AT = ...), and a rebind only reaches
# the module that owns the global -- a re-export on `permissions` would not
# see it, so the bounds would go untested while still printing green.
from backend import permissions_fields as P  # noqa: E402


class _FakeCur:
    """Two-query stub: the dependency edges, then the field->table map."""

    def __init__(self):
        self._rows = []

    def execute(self, sql, args=None):
        if 'database_fielddependency' in sql:
            self._rows = [(11, 22, None), (11, 33, 44)]
        else:
            self._rows = [(11, 900), (22, 900), (33, 901), (44, 901)]

    def fetchall(self):
        return self._rows


class _FakeConn:
    def cursor(self):
        return _FakeCur()

    def close(self):
        pass


def _reset():
    P._DEP_CACHE.update(at=0.0, edges=None, table_of=None, by_table=None)
    P._DEP_FAIL_AT = 0.0


def _with_pg(reachable, probes):
    """Install a probe that counts calls; when reachable, also stub the connection."""
    def probe():
        probes.append(1)
        return reachable
    P._pg_reachable = probe
    if reachable:
        import backend.baserow_client as bc
        bc._pg = lambda: _FakeConn()


def _raises():
    try:
        P._dependency_graph()
    except P.FieldMetaUnreadable:
        return True
    return False


def test_cold_failure_refuses():
    _reset()
    probes = []
    _with_pg(False, probes)
    assert _raises(), "an empty graph was handed out: every inherited block is lifted"
    assert len(probes) == 1, probes
    print("ok cold failure raises instead of answering 'no dependencies'")


def test_the_field_gate_refuses_only_where_something_is_hidden():
    import backend.table_access as TA
    _reset()
    _with_pg(False, [])
    keep = P._field_meta_fields, P._tenant_restricts_fields, TA.hidden_tables
    P._field_meta_fields, TA.hidden_tables = (lambda *a: {}), (lambda *a: set())
    try:
        P._tenant_restricts_fields = lambda t: False
        assert P.field_role_blocked_cols(900, {'role1'}, 'tst') == set()
        P._tenant_restricts_fields = lambda t: True
        try:
            P.field_role_blocked_cols(900, {'role1'}, 'tst')
            raise AssertionError("a restricted tenant was answered without the graph")
        except P.FieldMetaUnreadable:
            pass
        assert P.field_role_blocked_cols(900, {'owner'}, 'tst') == set(), "the owner is never blocked"
    finally:
        P._field_meta_fields, P._tenant_restricts_fields, TA.hidden_tables = keep
    print("ok the field gate refuses only in a tenant that hides a field")


def test_negative_cache_stops_the_retry():
    _reset()
    probes = []
    _with_pg(False, probes)
    for _ in range(5):
        assert _raises()
    assert len(probes) == 1, "each call re-probed: %d" % len(probes)
    print("ok five calls cost one probe, not five")


def test_warm_cache_survives_a_dead_pg():
    _reset()
    probes = []
    _with_pg(True, probes)
    edges, _, _ = P._dependency_graph()
    assert edges, "fixture built no graph"
    warm = dict(edges)

    # PG dies, and the positive cache has aged out so the refresh is attempted.
    P._DEP_CACHE['at'] = 0.0
    P._DEP_FAIL_AT = 0.0
    _with_pg(False, probes)
    edges2, _, _ = P._dependency_graph()
    assert edges2 == warm, "stale graph lost -> this would UN-BLOCK fields"
    print("ok dead PG keeps the previous graph instead of un-blocking")


def test_recovery_is_not_blocked_by_the_negative_cache():
    _reset()
    probes = []
    _with_pg(False, probes)
    assert _raises()
    # Age the negative cache out rather than sleeping through it.
    P._DEP_FAIL_AT = time.time() - (P._DEP_FAIL_TTL + 1)
    _with_pg(True, probes)
    edges, _, _ = P._dependency_graph()
    assert edges, "did not recover once the negative window passed"
    assert P._DEP_FAIL_AT == 0.0, "failure stamp not cleared on success"
    print("ok recovers once the negative window passes")


def test_a_clear_between_two_reads_does_not_fail_the_request():
    class Cleared(dict):   # forget_dependency_graph() runs right after the first key is read
        def __getitem__(self, key):
            value = dict.__getitem__(self, key)
            self.update(at=0.0, edges=None, table_of=None, by_table=None)
            return value

    keep = P._DEP_CACHE
    try:
        for read in (P._dependency_graph, P._last_good_graph):
            P._DEP_CACHE = Cleared(at=time.time(), edges={1: {2}}, table_of={1: 9}, by_table={9: [1]})
            assert read() == ({1: {2}}, {1: 9}, {9: [1]}), "half of a cleared graph was handed out"
    finally:
        P._DEP_CACHE = keep
    print("ok a clear between two reads hands out one whole graph")


def main():
    test_a_clear_between_two_reads_does_not_fail_the_request()
    test_cold_failure_refuses()
    test_the_field_gate_refuses_only_where_something_is_hidden()
    test_negative_cache_stops_the_retry()
    test_warm_cache_survives_a_dead_pg()
    test_recovery_is_not_blocked_by_the_negative_cache()
    print("PASS test_dependency_graph_bounds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
