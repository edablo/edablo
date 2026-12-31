# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2632 -- the automations of a copy (copy_automations) put back by an upload.

SWITCHED OFF AND UNPUBLISHED, whatever they were. An automation is created as a draft and
this module has no call that publishes, switches on or arms a test run: a second
installation must not send mails, call other programs or run on a schedule by itself.

A PACKAGE IS A FILE FROM OUTSIDE and can be made by hand. So:
  * nothing in it becomes a path, a state or an integration; the kind of a step must be
    one the editor knows (KINDS), everything else is left out and named;
  * every step is saved through `ops.save_step`, which runs the editor's own guards
    (router_automations.checked_service). What a guard refuses stays as an empty step;
  * the address of an HTTP trigger and the key of the mail step are always the ones this
    installation makes, never the file's.

NEW NUMBERS from the upload's own map (copy_import.Ids): tables, fields (also field_12 inside
a formula), options of selects, steps (previous_node.7), branches, other automations. A
number the map does not know is never kept: the setting is emptied and the report says
which step it was.

The journal gets the id of an automation before its first step, so "Remove what was
uploaded" and the sweep after a crash delete it (ops.delete_automation revokes its mail
keys and switches its bot off).
"""
from __future__ import annotations

import re
import uuid

from .copy_automations import _FILE, MAIL_KEY, MAX_STEPS, order

MAX_AUTOMATIONS = 500
MAIL = "edablo_email"
TRIGGERS = frozenset(("local_baserow_rows_created", "local_baserow_rows_updated", "local_baserow_rows_deleted",
                      "local_baserow_fields_updated", "periodic", "http_trigger", "manual"))
KINDS = TRIGGERS | frozenset((
    "local_baserow_create_row", "local_baserow_update_row", "local_baserow_delete_row", "local_baserow_get_row",
    "local_baserow_list_rows", "local_baserow_aggregate_rows", "local_baserow_create_rows", "local_baserow_update_rows",
    "http_request", "router", "iterator", "smtp_email", "ai_agent", "start_workflow", "csv_file_reader", MAIL))
_STATES = ("live", "paused", "draft", "disabled")
_NEVER = frozenset(("id", "integration_id", "schema", "context_data", "context_data_schema", "sample_data", "uid", "type"))
_FIELD = re.compile(r"\bfield_(\d+)\b")
_STEP = re.compile(r"\b(previous_node|current_iteration)\.(\d+)\b")
_OPTION = re.compile(r"(\s*(?:'\s*)?)(\d{1,18}(?:\s*,\s*\d{1,18})*)(\s*(?:'\s*)?)")
_BY_FIELD = {"field_mappings": "field_id", "filters": "field", "sortings": "field"}
_SETTING = (("header ", "header"), ("query ", "query"), ("form field ", "form"), ("address", "address"),
            ("body", "body"), ("retry", "retry"), ("trigger address", "trigger_address"))


def _name(text):
    return re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", str(text or "")).strip()[:200] or "Automation"


class _Steps:
    """The steps of ONE automation: created in the order they hang on each other."""

    def __init__(self, owner, wf, doc):
        self.o, self.wf, self.todo = owner, wf, []
        version = doc["draft"]
        self.by_id = {s["id"]: s for s in version["steps"][:MAX_STEPS * 4]
                      if isinstance(s, dict) and isinstance(s.get("id"), int) and not isinstance(s["id"], bool)}
        self.graph = version["graph"]
        self.number = {i: n for n, i in enumerate(order(self.graph, self.by_id), 1)}
        self.new, self.edges, self.made = {}, {}, 0

    def need(self, step, what, name=""):
        item = {"step": step, "what": what, **({"name": str(name)[:120]} if name else {})}
        if item not in self.todo:
            self.todo.append(item)

    def run(self):
        root = self.graph.get("0")
        if root in self.number:
            self._create(root, None, None, None)
        if len(self.number) > MAX_STEPS:
            self.need(MAX_STEPS, "too_long")

    def _after(self, i):
        info = self.graph.get(str(i))
        info = info if isinstance(info, dict) else {}

        def lists(part):
            d = info.get(part)
            return [(k, [x for x in v if isinstance(x, int)]) for k, v in d.items()
                    if isinstance(v, list)] if isinstance(d, dict) else []
        return lists("children"), lists("next")

    def _create(self, i, after, output, position):
        """Iterative on purpose: a chain of two hundred steps is two hundred levels deep."""
        todo = [(i, after, output, position)]
        seen = set()
        while todo:
            i, after, output, position = todo.pop()
            if i in seen or i not in self.number or self.number[i] > MAX_STEPS:
                continue
            seen.add(i)
            new = self._one(i, after, output, position)
            children, later = self._after(i)
            push = []
            if new is None:         # left out: what came after it hangs where it would have hung
                push += [(c, after, output, position) for k, ids in later if not k for c in ids]
            else:
                push += [(c, new, None, "child") for _k, ids in children for c in ids]
                for k, ids in later:
                    out = self.edges.get((i, k)) if k else None
                    if k and out is None:
                        for c in ids:
                            self.need(self.number.get(c, 0), "no_branch")
                        continue
                    push += [(c, new, out, None) for c in ids]
            todo += reversed(push)

    def _one(self, i, after, output, position):
        step, n, ops = self.by_id[i], self.number[i], self.o.ops
        kind = step.get("type")
        service = step.get("service") if isinstance(step.get("service"), dict) else {}
        if kind == "http_request" and step.get("edablo") == "email":
            kind = MAIL
        if kind not in KINDS or (kind in TRIGGERS) != (after is None):
            self.need(n, "unknown_kind", str(kind)[:60])
            return None
        try:
            made = ops.add_step(self.wf, kind, after, output, position)
        except ops.Refused as e:
            self.need(n, "refused", str(e)[:200])
            return None
        self.new[i] = int(made["id"])
        self.made += 1
        own = made.get("service") if isinstance(made.get("service"), dict) else {}
        body = self._rewrite(service, i, n)
        body["type"] = own.get("type") or kind          # Baserow's own name for it, never the file's
        if kind == MAIL:
            body = {"type": body["type"], "http_method": "POST", "url": own.get("url"), "headers": own.get("headers"),
                    "body_type": "json", **({"body_content": body["body_content"]} if "body_content" in body else {})}
        if kind == "http_trigger":
            self.need(n, "trigger_address")
        if kind == "smtp_email" and service.get("use_instance_smtp_settings") is False:
            self.need(n, "mail_account")
        label = _name(step.get("label"))[:120] if step.get("label") else None
        try:
            ops.save_step(self.wf, self.new[i], body, label)
        except ops.Refused as e:
            self.need(n, "refused", str(e)[:200])
            if kind == "router":        # the branches must exist for the steps that hang on them
                empty = {"type": body["type"], "default_edge_label": "", "edges": [
                    {"uid": x["uid"], "label": x["label"], "condition": {"formula": "", "mode": "simple", "version": "0.1"}}
                    for x in body.get("edges") or []]}
                try:
                    ops.save_step(self.wf, self.new[i], empty, label)
                except ops.Refused:
                    self.edges = {k: v for k, v in self.edges.items() if k[0] != i}
            else:
                self.edges = {k: v for k, v in self.edges.items() if k[0] != i}
        if step.get("retry"):           # T2733
            try:
                ops.save_retry(self.wf, self.new[i], step["retry"])
            except ops.Refused:         # Baserow 2, or a setting that is none
                self.need(n, "retry")
        return self.new[i]

    # new numbers ------------------------------------------------------------
    def _text(self, s, n):
        ids = self.o.ids

        def field(m):
            new = ids.fields.get(int(m.group(1)))
            if new is None:
                self.need(n, "field")
            return "field_%d" % (new or 0)

        def step(m):
            new = self.new.get(int(m.group(2)))
            if new is None:
                self.need(n, "step")
            return "%s.%d" % (m.group(1), new or 0)
        return _STEP.sub(step, _FIELD.sub(field, s))

    def _walk(self, o, n):
        if isinstance(o, dict):
            return {str(k): self._walk(v, n) for k, v in o.items() if k not in ("id", "integration_id")}
        if isinstance(o, list):
            return [self._walk(v, n) for v in o]
        return self._text(o, n) if isinstance(o, str) else o

    def _option(self, value, old_field, n):
        """Fixed option numbers of a select, one or several: '31,32' -> the new ones."""
        options = self.o.ids.selects.get(old_field)
        text = value.get("formula") if isinstance(value, dict) else value
        m = _OPTION.fullmatch(text) if options and isinstance(text, str) else None
        if not m:
            return value
        new = [options.get(int(x)) for x in m.group(2).split(",")]
        if None in new:
            self.need(n, "option")
        text = "%s%s%s" % (m.group(1), ",".join(str(x) for x in new if x is not None), m.group(3))
        return {**value, "formula": text} if isinstance(value, dict) else text

    def _rewrite(self, service, i, n):
        ids, out = self.o.ids, {}
        for k, v in service.items():
            if k in _NEVER:
                continue
            if k == "table_id":
                out[k] = ids.tables.get(v) if isinstance(v, int) and not isinstance(v, bool) else None
                if v is not None and out[k] is None:
                    self.need(n, "table")
            elif k == "view_id":
                out[k] = None
                if v is not None:
                    self.need(n, "view")
            elif k == "workflow_id":
                out[k] = self.o.flows.get(v) if isinstance(v, int) and not isinstance(v, bool) else None
                if v is not None and out[k] is None:
                    self.need(n, "automation")
            elif k == "field_id":           # "Summarize field": the one field it adds up (T2636)
                new = ids.fields.get(v) if isinstance(v, int) and not isinstance(v, bool) else None
                if new is not None:
                    out[k] = new
                elif v is not None:
                    self.need(n, "field")
            elif k == "field_ids":
                out[k] = [ids.fields[x] for x in v if x in ids.fields] if isinstance(v, list) else []
                if isinstance(v, list) and len(out[k]) != len(v):
                    self.need(n, "field")
            elif k in _BY_FIELD:
                out[k] = self._by_field(v, _BY_FIELD[k], n, bool(service.get("filter_groups")) and k == "filters")
            elif k == "filter_groups":
                out[k] = []
            elif k == "edges":
                out[k] = []
                for e in v if isinstance(v, list) else []:
                    if isinstance(e, dict):
                        new = str(uuid.uuid4())
                        self.edges[(i, str(e.get("uid")))] = new
                        out[k].append({"uid": new, "label": str(e.get("label") or "")[:120],
                                       "condition": self._walk(e.get("condition"), n)})
            else:
                out[k] = self._walk(v, n)
        return out

    def _by_field(self, items, key, n, grouped):
        if grouped:             # groups of filters cannot be rebuilt one by one: none is better than a wrong one
            self.need(n, "filters")
            return []
        out = []
        for it in items if isinstance(items, list) else []:
            old = it.get(key) if isinstance(it, dict) else None
            new = self.o.ids.fields.get(old) if isinstance(old, int) and not isinstance(old, bool) else None
            if new is None:
                self.need(n, "field")
                continue
            it = {k: v for k, v in it.items() if k not in ("id", "group", "trashed")}
            if "value" in it and "contain" not in str(it.get("type")):     # "contains 31" is a text
                it["value"] = self._option(it["value"], old, n)
            out.append({**self._walk(it, n), key: new})
        return out


class Installer:
    def __init__(self, pkg, ops, ids, journal, *, save, label, note, progress=None):
        self.pkg, self.ops, self.ids, self.j, self._save = pkg, ops, ids, journal, save
        self.progress = progress or (lambda *a: None)
        self.label, self.note, self.flows = label, note, {}

    def _docs(self):
        index = self.pkg.optional("automations/index.json", None)
        if not isinstance(index, dict) or not index.get("included"):
            self.note("no_automations")
            return []
        out, seen = [], set()
        for a in (index.get("automations") if isinstance(index.get("automations"), list) else [])[:MAX_AUTOMATIONS * 2]:
            name = a.get("file") if isinstance(a, dict) else None
            if not isinstance(name, str) or not _FILE.fullmatch(name) or name not in self.pkg.entries or name in seen:
                continue
            seen.add(name)
            doc = self.pkg.json(name)
            draft = doc.get("draft") if isinstance(doc, dict) else None
            if (not isinstance(draft, dict) or not isinstance(draft.get("graph"), dict)
                    or not isinstance(draft.get("steps"), list) or not isinstance(doc.get("id"), int)):
                self.note("automation_invalid", _name(a.get("name"))[:120])
                continue
            out.append(doc)
        return out[:MAX_AUTOMATIONS]

    def run(self):
        """-> [{id, name, was, steps, todo}] of what came in."""
        docs = self._docs()
        if not docs:
            return []
        self.j.setdefault("automations", [])
        taken = self.ops.automation_names()
        made = []
        for i, doc in enumerate(docs):      # all of them first: one may start another
            self.progress("automations_new", i, len(docs))
            base, n = _name(doc.get("name")), 1
            name = base
            while name.casefold() in taken:
                name = "%s (%s%s)" % (base, self.label, "" if n == 1 else " %d" % n)
                n += 1
            taken.add(name.casefold())
            self.j["pendingAutomation"] = {"name": name, "floor": self.ops.max_automation_id()}
            self._save(self.j)
            wf = int(self.ops.create_automation(name))
            self.j["automations"].append(wf)
            self.j["pendingAutomation"] = None
            self._save(self.j)
            self.flows[doc["id"]] = wf
            made.append((doc, wf, name))
        report = []
        for i, (doc, wf, name) in enumerate(made):
            self.progress("automations", i, len(made))
            steps = _Steps(self, wf, doc)
            steps.run()
            for x in doc.get("left_out") if isinstance(doc.get("left_out"), list) else []:
                setting = str(x.get("setting") or "") if isinstance(x, dict) else ""
                n = x.get("step") if isinstance(x, dict) else None
                if setting == MAIL_KEY or not isinstance(n, int) or isinstance(n, bool) or not 0 < n <= MAX_STEPS:
                    continue
                for start, what in _SETTING:
                    if setting == start.strip() or (start.endswith(" ") and setting.startswith(start)):
                        steps.need(n, what, setting[len(start):] if start.endswith(" ") else "")
                        break
                else:
                    steps.need(n, "text", setting)      # T2636: subject, prompt, name of the step
            if doc.get("published_on") and doc.get("published_note") != "same as the draft":
                steps.need(0, "unpublished_changes")
            report.append({"id": wf, "name": name, "was": doc.get("state") if doc.get("state") in _STATES else "draft",
                           "steps": steps.made, "todo": sorted(steps.todo, key=lambda t: (t["step"], t["what"]))[:100]})
        return report


def undo(journal, ops):
    """Delete the automations the journal names. -> what could not be removed."""
    left = []
    flows = [int(w) for w in journal.get("automations") or []]
    pending = journal.get("pendingAutomation")
    try:
        if pending:                 # an answer that never came: the automation may exist
            flows += [a["id"] for a in ops.list_automations()
                      if a["id"] > pending["floor"] and a["name"] == pending["name"] and a["id"] not in flows]
    except Exception as e:  # noqa: BLE001 -- named in the result; the rest is still removed
        left.append("automation %s (%s)" % (pending["name"][:60], type(e).__name__))
    for wf in flows:
        try:
            ops.delete_automation(wf)
        except Exception as e:  # noqa: BLE001 -- named in the result; the rest is still removed
            left.append("automation %d (%s)" % (wf, type(e).__name__))
    return left


__all__ = ["KINDS", "TRIGGERS", "MAIL", "MAX_STEPS", "MAX_AUTOMATIONS", "Installer", "undo"]
