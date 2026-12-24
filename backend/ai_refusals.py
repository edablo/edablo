# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_refusals.py -- T2570: why a proposal was refused, kept so the same mistake
# can be counted. Before this, a 422 told the model its reasons and left no trace.
#
# One JSON line per refused proposal, per workspace, in <data>/<tenant>/ai_refused/
# refused.jsonl (one older file, refused.1.jsonl; MAX_BYTES each):
#   {"at", "op": "refused", "tool": "edablo_propose", "source", "status": 422,
#    "kinds": [op kinds], "reason": "<sentence>"}
#
# THE SENTENCE CARRIES NO DATA. A reason is written for the person who asked, so it may
# quote a table, a field or a cell. Here it is reduced to its template, and the default
# is to drop: quoted text, config paths, every string the proposal itself carried, all
# digits, and then every word our own reason texts do not use. A name nobody thought of
# therefore falls out by not being known, not by being recognised.
import ast
import glob
import json
import os
import re
import threading
from datetime import datetime, timezone
from functools import lru_cache

from .observability.swallow import swallow

MAX_BYTES = 256 * 1024
MAX_REASONS = 3
MAX_REASON = 300
GAP = "…"

_QUOTED = re.compile(r"(?<!\w)'(?:\\.|[^'\\]|'(?=\w))*'(?!\w)|\"(?:\\.|[^\"\\])*\"", re.S)
_PATH = re.compile(r"\$[\w.\[\]$:-]*")
_WORD = re.compile(r"[^\W\d_]+")
_GAPS = re.compile(r"%s(?:[\s,;|]*%s)+" % (GAP, GAP))
_lock = threading.Lock()


@lru_cache(maxsize=1)
def _vocabulary():
    """The words of the string literals in the modules that write the reasons."""
    here = os.path.dirname(os.path.abspath(__file__))
    out = set()
    for pat in ("proposal*.py", "builder_*.py", "*_schema.py", "recordlayout_ids.py",
                "select_options_plan.py", "router_ai_builder.py", "ai_data_write.py", "ai_record_ops.py", "ai_file_ops.py", "ai_row_many.py", "ai_row_shift.py", "ai_row_move.py", "ai_fill_step.py", "ai_buttons.py", "ai_downloads.py", "ai_history.py", "ai_links.py",
                "ai_comments.py", "ai_chat_files.py", "ai_file_read.py"):
        for path in glob.glob(os.path.join(here, pat)):
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    out.update(w.casefold() for w in _WORD.findall(node.value))
    return frozenset(out)


def _strings(v, out):
    if isinstance(v, str):
        if v.strip():
            out.add(v.strip())
    elif isinstance(v, dict):
        for x in v.values():
            _strings(x, out)
    elif isinstance(v, list):
        for x in v:
            _strings(x, out)
    return out


def _sent(body):
    """Every string value the proposal carried, longest first; op kinds, methods and
    routes are the contract's own words and stay."""
    out = set()
    for k, v in (body or {}).items():
        if k != "ops":
            _strings(v, out)
    for op in (body or {}).get("ops") or [] if isinstance((body or {}).get("ops"), list) else []:
        if isinstance(op, dict):
            _strings({k: v for k, v in op.items() if k not in ("kind", "method", "endpoint")}, out)
    return sorted(out, key=len, reverse=True)


def template(reason, sent=()):
    """The reason without names, values or numbers."""
    s = _PATH.sub(GAP, _QUOTED.sub(GAP, str(reason)))
    for v in sent:
        if v.casefold() in s.casefold():
            s = re.sub(r"(?<!\w)%s(?!\w)" % re.escape(v), GAP, s, flags=re.I)
    s = re.sub(r"\d+", "", s)
    known = _vocabulary()
    s = _WORD.sub(lambda m: m.group(0) if m.group(0).casefold() in known else GAP, s)
    return re.sub(r"\s+", " ", _GAPS.sub(GAP, s)).strip()[:MAX_REASON]


def _kinds(body):
    from .builder_partial import PARTIAL_KINDS
    from .proposal import ALLOWED_OPS
    ops = (body or {}).get("ops")
    found = {op.get("kind") if isinstance(op.get("kind"), str) else "" for op in ops if isinstance(op, dict)} \
        if isinstance(ops, list) else set()
    return sorted({k if k in ALLOWED_OPS or k in PARTIAL_KINDS else "unknown" for k in found})


def entry(body, reasons, source):
    sent = _sent(body)
    # T2570: cut first -- templating compares a reason with every string of the proposal,
    # and a 512 KB body can bring thousands of both.
    first = list(dict.fromkeys(str(r) for r in reasons or []))[:MAX_REASONS]
    said = list(dict.fromkeys(template(r, sent) for r in first))
    return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "op": "refused",
            "tool": "edablo_propose", "source": source, "status": 422, "kinds": _kinds(body),
            "reason": " | ".join(said)}


def log_path(tenant_id):
    from .tenant_paths import _ensure_dir, tenant_data_root
    return os.path.join(_ensure_dir(os.path.join(tenant_data_root(tenant_id), "ai_refused"), tenant_id),
                        "refused.jsonl")


def note(tenant_id, body, reasons, source):
    """Append one refusal. Never raises: the refusal itself must reach the caller."""
    try:
        line = json.dumps(entry(body, reasons, source), ensure_ascii=False) + "\n"
        path = log_path(tenant_id)
        with _lock:
            if os.path.exists(path) and os.path.getsize(path) + len(line) > MAX_BYTES:
                os.replace(path, path[:-len(".jsonl")] + ".1.jsonl")
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
    except Exception:
        swallow("ai_refusals.note")
