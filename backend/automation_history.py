# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/automation_history.py -- T2497.

What the panel adds to Baserow's run history.

1. A REFUSED MAIL IS A FAILED STEP. The mail step is an http_request to our own
   /api/automations/email. The engine hands any HTTP answer over as normal data, so a
   mail refused with 422 / 429 / 503 left the step and the run on `success`. Here that
   step reads `error` with the reason the mail route gave, and so does its run. Only the
   panel's own mail step: in an ordinary HTTP request an answer like 404 can be what a
   Router asks about, so the step says "HTTP 404" and the run stays as it was.
   The stored run is not changed, so old runs are shown right as well.
2. STEP DETAILS. Since Baserow 2.4 the run list carries neither `node_histories` nor
   `event_payload`; the history window and the trace in the editor had nothing to show.
   Read here for the whole page of runs at once instead of one request for each step.
   A published automation runs as a COPY whose steps have other ids: they are translated
   to the ids of the editor when the copy still has the same steps in the same order.
3. ROWS LEFT OUT ARE SAID (T2623). A list step stops at its own "Rows at most" or, before
   that, at the limit of the server, and Baserow calls both a success. The step gets a
   message with the number it read. The run is marked `incomplete`, with that message, when
   a loop goes through the list or when the server gave fewer rows than the step asks for
   (reading the first row of a list on purpose is not a fault). A run that the engine
   stopped for its number of steps says so in plain words.
"""
import re

from .observability.swallow import swallow
from .pg import PgError

EMAIL_PATH = "/api/automations/email"
_RESULT_MAX = 4000      # characters of one step's data; the window shows less

_REFUSED = """
  SELECT nh.id, nh.workflow_history_id, r.result->'body'->'detail', r.result->>'status_code'
    FROM automation_automationworkflowhistory h
    JOIN automation_automationnodehistory nh ON nh.workflow_history_id = h.id
    JOIN automation_automationnode n ON n.id = nh.node_id
    JOIN integrations_corehttprequestservice s ON s.service_ptr_id = n.service_id
    JOIN automation_automationnoderesult r ON r.node_history_id = nh.id
   WHERE h.original_workflow_id = %s AND h.status = 'success' AND h.simulate_until_node_id IS NULL
     AND nh.status <> 'retried'   -- T2733: a later try answers for it
     AND position(%s in s.url) > 0
     AND CASE WHEN r.result->>'status_code' ~ '^[0-9]+$' THEN (r.result->>'status_code')::int ELSE 0 END >= 400
   ORDER BY nh.id"""
_LEFT_OUT = """
  SELECT nh.id, nh.workflow_history_id, jsonb_array_length(r.result->'results'), l.default_result_count,
         EXISTS (SELECT 1 FROM automation_automationnode n2
                   JOIN integrations_coreiteratorservice i ON i.service_ptr_id = n2.service_id
                  WHERE n2.workflow_id = n.workflow_id AND n2.trashed = false
                    AND i.source::text ~ ('previous_node[.]' || n.id || '[^0-9]'))
    FROM automation_automationnodehistory nh
    JOIN automation_automationnode n ON n.id = nh.node_id
    JOIN integrations_localbaserowlistrows l ON l.service_ptr_id = n.service_id
    JOIN automation_automationnoderesult r ON r.node_history_id = nh.id
   WHERE nh.workflow_history_id = ANY(%s) AND r.result->>'has_next_page' = 'true'
     AND jsonb_typeof(r.result->'results') = 'array' ORDER BY nh.id"""
_RUNS = """
  SELECT id, workflow_id, CASE WHEN length(event_payload::text) > 20000
         THEN to_jsonb(left(event_payload::text, 20000) || ' …') ELSE event_payload END FROM automation_automationworkflowhistory
   WHERE original_workflow_id = %s AND id = ANY(%s)"""
_STEPS = """
  SELECT nh.id, nh.workflow_history_id, nh.node_id, nh.status, nh.message, nh.started_on, nh.completed_on,
         r.iteration_path,
         left((CASE WHEN jsonb_typeof(r.result) = 'object' THEN r.result - 'headers' - 'raw_body' ELSE r.result END)::text, 4001),
         CASE WHEN ct.model = 'corehttprequestactionnode' THEN r.result->>'status_code' END
    FROM automation_automationnodehistory nh
    LEFT JOIN automation_automationnoderesult r ON r.node_history_id = nh.id
    JOIN automation_automationnode n ON n.id = nh.node_id
    JOIN django_content_type ct ON ct.id = n.content_type_id
   WHERE nh.workflow_history_id = ANY(%s) ORDER BY nh.started_on, nh.id"""
_NODES = """
  SELECT n.workflow_id, n.id, ct.model, n.label FROM automation_automationnode n
    JOIN django_content_type ct ON ct.id = n.content_type_id
   WHERE n.workflow_id = ANY(%s) AND n.trashed = false ORDER BY n.workflow_id, n.id"""
_GRAPHS = "SELECT id, graph FROM automation_automationworkflow WHERE id = ANY(%s)"


def reason_of(detail, status_code) -> str:
    """The sentence of a refusal: text, or FastAPI's list of {msg}."""
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("code")
    if isinstance(detail, list):
        detail = "; ".join(str(d.get("msg") if isinstance(d, dict) else d) for d in detail[:3])
    return str(detail or f"HTTP {status_code}")[:500]


_TOO_LONG = re.compile(r"exceeded the maximum of (\d+) node dispatches")


def left_out_text(read, asked) -> str:
    """What a list step says when more rows match than it read."""
    text = f"Read {read} rows. More rows match and were left out"
    return text + (f": this server gives at most {read} rows to one step." if read < asked
                   else f': "Rows at most" is {asked}.')


def plain_error(message):
    """The engine's stop for too many steps, in words a user can act on."""
    m = _TOO_LONG.search(str(message or ""))
    return message if not m else (
        f"Stopped: one run may do at most {m[1]} steps, and each row in a loop counts once for every step inside it. "
        "The rows before this point are done, the rest is not.")


def parents(graph) -> dict:
    """{step id: id of the step it hangs on} from a workflow graph."""
    out = {}

    def ids(v):
        if isinstance(v, dict):
            return [i for x in v.values() for i in ids(x)]
        if isinstance(v, list):
            return [i for x in v for i in ids(x)]
        return [v] if isinstance(v, int) else []
    for key, info in (graph or {}).items():
        if key != "0" and isinstance(info, dict):
            out.update({child: int(key) for child in ids(info)})
    return out


def to_editor_ids(copy_nodes, copy_graph, nodes, graph) -> dict:
    """{id in the published copy: id in the editor}. The copy is made step by step in the
    order of the ids, so they pair up in order -- accepted only when the types and the
    connections agree too. {} when the automation was changed since. Nodes = [(id, type)]."""
    if [t for _, t in copy_nodes] != [t for _, t in nodes]:
        return {}
    pairs = {a: b for (a, _), (b, _) in zip(copy_nodes, nodes)}
    moved = {pairs.get(c): pairs.get(p) for c, p in parents(copy_graph).items()}
    return pairs if moved == parents(graph) else {}


def _read(wf_id, run_ids):
    from .pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute(_REFUSED, (wf_id, EMAIL_PATH))
        refused = cur.fetchall()
        cur.execute(_RUNS, (wf_id, run_ids))
        runs = cur.fetchall()
        cur.execute(_STEPS, ([r[0] for r in runs],))
        steps = cur.fetchall()
        wfs = sorted({wf_id} | {r[1] for r in runs})
        cur.execute(_NODES, (wfs,))
        nodes = cur.fetchall()
        cur.execute(_GRAPHS, (wfs,))
        graphs = dict(cur.fetchall())
        # Last and on its own (T2624): it reads two more tables of Baserow. On a version where they
        # look different only the note about left-out rows is missing, not every detail of the run.
        try:
            cur.execute(_LEFT_OUT, ([r[0] for r in runs],))
            left_out = cur.fetchall()
        except PgError as exc:
            swallow("automation_history.left_out", exc=exc, wf_id=wf_id)
            left_out = []
        cur.close()
    finally:
        conn.close()
    return refused, runs, steps, nodes, graphs, left_out


def _iso(v):
    return v.isoformat() if v is not None else None


def _step(row, node, reason, left_out=None):
    hid, _run, _nid, status, message, started, done, path, text, http = row
    if reason is not None:
        status, message, text = "error", reason, None
    elif str(http or "").isdigit() and int(http) >= 400 and not message:
        message = f"HTTP {http}"
    elif left_out and not message:
        message = left_out
    if text and len(text) > _RESULT_MAX:
        text = text[:_RESULT_MAX] + " …"
    return {"id": hid, "status": status, "message": plain_error(message), "started_on": _iso(started), "completed_on": _iso(done),
            "node": node["id"], "node_type": node["type"], "node_label": node["label"], "parent_node_id": node["parent"],
            "iteration": int(path.rsplit(".", 1)[-1]) if path else None, "result": None if text in ("{}", "null") else text}


def overlay(page, wf_id, node_types, data):
    """Baserow's page of runs with the steps, what started each run, and refused mails.
    node_types = {step id in the editor: its type}. Pure."""
    refused_rows, run_rows, step_rows, node_rows, graphs, left_rows = data
    short = {hid: left_out_text(read, asked) for hid, _run, read, asked, _loop in left_rows}
    cut = {}
    for hid, run, read, asked, loop in left_rows:
        if loop or read < asked:
            cut.setdefault(run, short[hid])
    reasons = {hid: reason_of(detail, code) for hid, _run, detail, code in refused_rows}
    by_run = {}
    for hid, run, _d, _c in refused_rows:
        by_run.setdefault(run, []).append(reasons[hid])
    nodes = {}
    for wid, nid, model, label in node_rows:
        nodes.setdefault(wid, []).append((nid, model, label))
    known = {}
    for wid, rows in nodes.items():
        plain = [(i, m) for i, m, _ in rows]
        same = {i: i for i, _ in plain} if wid == wf_id else to_editor_ids(
            plain, graphs.get(wid), [(i, m) for i, m, _ in nodes.get(wf_id, [])], graphs.get(wf_id))
        up = parents(graphs.get(wid))
        for i, model, label in rows:
            shown = same.get(i, i)
            parent = up.get(i)
            known[i] = {"id": shown, "model": model, "label": label, "parent": same.get(parent, parent),
                        "type": node_types.get(shown) or model.replace("actionnode", "").replace("triggernode", "")}
    steps = {}
    for row in step_rows:
        node = known.get(row[2]) or {"id": row[2], "model": "", "label": "", "parent": None, "type": "deleted_step"}
        steps.setdefault(row[1], []).append(_step(row, node, reasons.get(row[0]), short.get(row[0])))
    payload = {r[0]: r[2] for r in run_rows}
    results = []
    for run in page.get("results") or []:
        out = {**run, "event_payload": payload.get(run.get("id")), "node_histories": steps.get(run.get("id"), [])}
        why = by_run.get(run.get("id"))
        if why:
            more = f" (and {len(why) - 1} more)" if len(why) > 1 else ""
            out.update(status="error", message=f"An email was not sent: {why[0]}{more}")
        elif out.get("message"):
            out["message"] = plain_error(out["message"])
        elif run.get("id") in cut:
            out.update(incomplete=True, message=cut[run["id"]])
        results.append(out)
    n = len(by_run)
    return {**page, "results": results, "success_count": max(0, int(page.get("success_count") or 0) - n),
            "fail_count": int(page.get("fail_count") or 0) + n}


def history(br, wf_id, read=_read):
    """The run history of one automation. When the details cannot be read, Baserow's own
    list goes out as it is."""
    page = br(f"/api/automation/workflows/{wf_id}/history/")
    runs = page.get("results") if isinstance(page, dict) else None
    if not runs:
        return page
    nodes = br(f"/api/automation/workflow/{wf_id}/nodes/")
    types = {n.get("id"): n.get("type") for n in (nodes if isinstance(nodes, list) else [])}
    try:
        data = read(int(wf_id), [int(r["id"]) for r in runs])
    except PgError as exc:
        swallow("automation_history.history", exc=exc, wf_id=wf_id)
        return page
    return overlay(page, int(wf_id), types, data)
