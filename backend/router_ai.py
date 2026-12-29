# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_ai.py
# AI helpers that turn human input into structured panel data. Shared entry point
# for F4/F5/F6 (only F4 implemented so far).
#   POST /api/ai/nl-filter  { tableId, query }
#     -> { conditions, logicalOperator, mode, dropped?, note?, rawQuery }
#
# F4 - natural language -> FilterControl conditions. The model works in human
# labels and the panel's FRONTEND operator keys (FilterControl/utils.js). The
# backend fetches the table schema itself (pg.py - server-authoritative; the
# client schema is stale/untrusted), validates every condition against the same
# operator table the frontend uses, and resolves select-option / linked-record
# LABELS -> the exact value shape ConditionRow stores, so generated conditions
# are real, editable filter rows (DB filters as usual, user can tweak the pills).
#
# Anthropic call goes through the shared backend/anthropic_client.call_messages
# (AUD-08 dedup; same client as router_help). ANTHROPIC_API_KEY from .env (systemd
# EnvironmentFile); model via NL_FILTER_MODEL (default below). 501 if key missing,
# 502 on API error/timeout.
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from .anthropic_client import call_messages, call_structured, cached_system, is_configured
from . import record_text_ai   # T2651
from .compose_text import token_refs   # T2651
from . import ai_output, ai_usage, ai_settings   # T1753 S2 parser / S3 usage log / S5 limits
from .permissions_common import require_owner, refuse_unreadable    # T1753 S3: the usage report is owner-only
from .ai_fill_guard import unwritable_cols   # T2512
from .schema_lookup import field_catalog   # T2512
from .ai_today import today_line              # T2640
from .ai_gate import require_ai               # T1753 S4: the one permission gate

from .deps import get_current_user
from .pg import pg_connect
from .row_access import require_row_access, visible_ids   # T2371
from .automation_row_refs import SUFFIX_BY_UIDT, first_row_refs, option_text   # T2489, T2495
from .permissions import blocked_cols_for_request   # T2412
from .table_reach import require_table_reachable
from .tenant_context import require_table_in_tenant
from .tenant_ids import request_int   # T2513
from .tenant_settings import can_edit_schema
from .baserow_formula_reference import (FORMULA_SYNTAX, FORMULA_FUNCTIONS,
                                        AUTOMATION_FORMULA_SYNTAX,
                                        AUTOMATION_FORMULA_FUNCTIONS)

from .turn_gates import AI_CALL, turn
router = APIRouter(prefix="/api/ai", tags=["ai"])

import re   # noqa: E402 -- provenance _prov_fid (kept in core after T81-S5)
from typing import List, Optional   # noqa: E402 -- provenance ProvReq (kept in core after T81-S5)
from .ai_common import _fetch_schema, _canon_option, _schema_cache, visible_fields   # noqa: E402,F401 -- shared (T81-S5); _schema_cache re-export keeps rawdata_common.invalidate_schema_cache working; T1100 role strip

# ════════════════════════════════════════════════════════════════
# E12 S2 — Baserow formula assist (NL -> formula).
# Same shape as nl-filter: the backend fetches the table schema itself
# (server-authoritative), builds a field catalog + a catalogue of Baserow
# formula quirks (syntax is NOT Airtable), calls Claude, and returns the
# formula text. NOTHING is written here — the formula lands in the field
# editor textarea, the user reviews it, and Baserow validates on save (its
# 400 surfaces inline). Schema editing is owner-only across E12, so the
# generator is owner-gated too.
# ════════════════════════════════════════════════════════════════

_FORMULA_DEFAULT_MODEL = ai_settings.MODEL_SONNET  # override via AI_FORMULA_MODEL (T2120: quality over cost)
# T1753 S7 -- prompt version; bump it when the prompt text changes.
# Why, and what pins it: backend/scripts/test_ai_evals.py, section 1.
FORMULA_PROMPT_VERSION = 4

_FORMULA_MAX_DESC = 600

# The Baserow formula syntax catalogue now lives in one canonical module —
# backend/baserow_formula_reference.py (FORMULA_SYNTAX, imported at the top) —
# so formula-assist, formula-explain (S4) and the single-row preview interpreter
# (S3) all share one source of truth (T10 S0). Edit the syntax there, not here.


def _formula_field_catalog(fields):
    lines = []
    for f in fields:
        line = "- field('" + f["title"] + "')  [" + f["uidt"] + "]"
        if f["options"]:
            line += "  options: " + ", ".join(f["options"][:40])
        elif f["model"] == "linkrowfield":
            line += "  (link to another table)"
        lines.append(line)
    return "\n".join(lines)


def _formula_system_prompt(table_name, fields, current_formula="", agg_values="", request=None):
    edit_block = ""
    if current_formula:
        edit_block = (
            "\nThe field CURRENTLY has this formula:\n"
            + current_formula + "\n"
            "EDIT this existing formula to satisfy the request below. Preserve every part the "
            "user does not ask to change; when they ask to add something, extend the current "
            "formula instead of rewriting it; change only what they mention. Do not regenerate "
            "unrelated parts from scratch.\n"
        )
    if agg_values:
        # T9: rollup free-form aggregation — the formula operates on a `values`
        # array (the filtered linked records' values), NOT on table fields.
        return (
            'You write a single Baserow ROLLUP AGGREGATION formula for a field in the table "' + table_name + '".\n'
            + today_line(request) + "\n"
            + edit_block +
            "\nRespond with ONLY a JSON object, no prose and no markdown code fences:\n"
            '{ "formula": "<the Baserow aggregation>", "explanation": "<one short sentence in the user\'s language>" }\n\n'
            "The variable `values` is the array of '" + agg_values + "' values from the linked records that pass the "
            "field's filter. Write a Baserow aggregation OVER `values`. Do NOT reference table fields with field(...); "
            "operate only on `values`, optionally combined with numeric or string literals.\n"
            "Use ONLY Baserow array functions: sum(values), avg(values), min(values), max(values), count(values), "
            "join(values, ', '), any(values), every(values), filter(values, <cond>). You may wrap or combine them with "
            "operators — e.g. sum(values) * 1.23, or count(filter(values, values > 0)). Baserow has NO ARRAYUNIQUE, "
            "CONCATENATE or other Airtable functions — never use them.\n"
            "Return the formula exactly as it should be saved — no surrounding quotes, no leading '='.\n"
        )
    # T1753 S6: two blocks. The first is everything that repeats across requests
    # for this table -- the rules, the whole Baserow syntax reference and the
    # field catalogue -- and it carries the cache breakpoint. The second holds
    # what changes per request: today's date and the formula being edited.
    #
    # This reorders the prompt (reference first, task last) and that is the
    # point: with the date and the user's current formula at the TOP, as they
    # were, every single request began with a different prefix, so the large
    # stable tail behind them could never be cached even though it is identical
    # for every user of the table. Reference-then-task is also the order the
    # model reads best.
    stable = (
        'You write a single Baserow formula for a field in the table "' + table_name + '".\n'
        "\nRespond with ONLY a JSON object, no prose and no markdown code fences:\n"
        '{ "formula": "<the Baserow formula>", "explanation": "<one short sentence in the user\'s language>" }\n\n'
        "The formula MUST reference only the fields listed below, each as field('Exact title').\n"
        "Return the formula exactly as it should be saved — no surrounding quotes, no leading '='.\n\n"
        + FORMULA_SYNTAX +
        "\nFIELDS:\n" + _formula_field_catalog(fields)
    )
    return cached_system(
        stable, volatile=today_line(request) + "\n" + edit_block)


def _parse_assist_json(text):
    """Model output -> {formula, explanation}. Tolerates code fences, prose around
    the JSON, and a bare formula returned instead of JSON. Shared by
    /formula-assist and /automation-formula-assist (T141)."""
    # T1753 S2: the fence/JSON handling was one of five copies -- it is
    # ai_output.parse_json now. What stays here is the part that is NOT parsing:
    # this endpoint accepts a bare formula as a valid answer (see below).
    formula, explanation = "", ""
    parsed = ai_output.parse_json(text, default={})
    if isinstance(parsed, dict):
        formula = str(parsed.get("formula", "") or "").strip()
        explanation = str(parsed.get("explanation", "") or "").strip()
    if not formula:
        # model returned a bare formula instead of JSON — fall back to the text
        formula = text.strip().strip("`").strip()
    return {"formula": formula, "explanation": explanation}


class FormulaAssistReq(BaseModel):
    tableId: int
    description: str
    currentFormula: str = ""
    aggValues: str = ""   # T9: rollup aggregation mode — name of the rolled-up field (`values` array)


@router.post("/formula-assist", dependencies=[turn(AI_CALL)])
def formula_assist(req: FormulaAssistReq, request: Request = None, current=Depends(get_current_user)):
    # Schema-edit gate (REAL role, View-As ignored) — owner or the `designer`
    # capability (T1151; the per-tenant schema_edit_roles list it used to also
    # accept was removed in T1568). Mirrors rawdata_common._require_schema_edit:
    # the assist is part of the field editor surface, so it follows the same bar
    # as field create/update.
    require_ai(current, "formula-assist")   # T1753 S4: same bar as field create/update
    require_table_in_tenant(req.tableId, current["tenant_id"])
    require_table_reachable(current, req.tableId)   # T2428 p3
    desc = (req.description or "").strip()
    if len(desc) < 2:
        raise HTTPException(status_code=400, detail="Describe what the formula should calculate")
    if len(desc) > _FORMULA_MAX_DESC:
        desc = desc[:_FORMULA_MAX_DESC]
    table_name, fields = _fetch_schema(req.tableId)
    fields = visible_fields(fields, current, req.tableId)   # T1100
    model = os.environ.get("AI_FORMULA_MODEL", _FORMULA_DEFAULT_MODEL)
    text = call_messages(
        model, _formula_system_prompt(table_name, fields, (req.currentFormula or "").strip()[:4000], (req.aggValues or "").strip()[:120], request),
        [{"role": "user", "content": desc}],
        max_tokens=700, service="AI",
        feature="formula-assist", current=current,      # T1753 S3
    )
    return _parse_assist_json(text)


# ════════════════════════════════════════════════════════════════
# T141 — automation formula assist (NL -> formula, AUTOMATION dialect).
# Same contract as /formula-assist above, different reference syntax: an
# automation value/condition reads a PREVIOUS NODE's row, not the current row,
# so references are get('previous_node.<node id>.field_<field id>') — never
# field('Title'). The model gets the trigger row's field catalogue in exactly
# that notation plus the shared Baserow syntax reference. NOTHING is written:
# the formula lands in the editor, the user reviews it, Baserow validates on
# publish. Owner-only, mirroring router_automations._require_owner (the whole
# automations surface is owner-gated by REAL role — View-As never grants it).
# ════════════════════════════════════════════════════════════════


def _automation_var_catalog(node_id, fields, is_list=True):
    # T2489: a row trigger hands over a LIST -> `.0`, its first row; a single-row step does not.
    node = str(node_id) + (".0" if is_list else "")
    lines = ["- Row ID  ->  get('previous_node." + node + ".id')"]
    for f in fields:
        line = ("- " + f["title"] + "  [" + f["uidt"] + "]  ->  get('previous_node."
                + node + ".field_" + str(f["fid"]) + SUFFIX_BY_UIDT.get(f["uidt"], "") + "')")   # T2495
        if f["options"]:
            line += "  options: " + ", ".join(f["options"][:40])
        lines.append(line)
    return "\n".join(lines)


def _automation_formula_prompt(table_name, node_id, fields, target, current_formula="", is_list=True, request=None):
    edit_block = ""
    if current_formula:
        edit_block = (
            "\nThe value CURRENTLY holds this formula:\n" + current_formula + "\n"
            "EDIT it to satisfy the request: preserve every part the user does not ask to change.\n"
        )
    if target == "condition":
        goal = ("You write the CONDITION of an automation branch: a Baserow formula that evaluates to "
                "true or false. It decides whether the branch runs for the row that fired the trigger.\n")
    else:
        goal = ("You write the VALUE of an automation action (a field value, a row id, an HTTP url or body): "
                "a Baserow formula whose result is used as that value.\n")
    return (
        goal + today_line(request) + "\n"
        + edit_block +
        "\nRespond with ONLY a JSON object, no prose and no markdown code fences:\n"
        '{ "formula": "<the Baserow formula>", "explanation": "<one short sentence in the user\'s language>" }\n\n'
        "CRITICAL — this is an AUTOMATION formula, not a field formula:\n"
        "- There is NO field('...') here. The row is read through its NODE, with get('previous_node...') "
        "exactly as listed below. Copy those tokens verbatim, including the row number when there is one "
        "(.0 = the first row).\n"
        "- A select or a link is read WITH its ending, .value (one option) or .*.value (a list, joined with commas). "
        "Without it the value is an object and never equals an option name. To test ONE option of a list use "
        "contains(concat(',', get('....*.value'), ','), ',Option,').\n"
        "- Coerce a value with concat(x, '') before comparing with text, and with "
        "add(x, 0) before comparing with a number — totext() and tonumber() DO NOT EXIST here and a "
        "formula that uses them cannot be saved at all.\n"
        "- Return the formula exactly as it should be saved — no surrounding quotes, no leading '='.\n\n"
        + AUTOMATION_FORMULA_SYNTAX +
        '\nVARIABLES (' + ("the trigger row" if is_list else "the row of an earlier step") + ', table "' + table_name + '"):\n'
        + _automation_var_catalog(node_id, fields, is_list)
    )


class AutomationFormulaReq(BaseModel):
    description: str
    tableId: Optional[int] = None
    triggerNodeId: Optional[int] = None
    rowIsList: bool = True         # T2489: False = a step that hands over ONE row
    currentFormula: str = ""
    target: str = "value"          # 'value' | 'condition'


@router.post("/automation-formula-assist", dependencies=[turn(AI_CALL)])
def automation_formula_assist(req: AutomationFormulaReq, request: Request = None, current=Depends(get_current_user)):
    # T1746 pt. 2 / T1753 S4: owner-only here was a mismatch with the surface it
    # belongs to -- editing the automation itself is can_admin_workspace (owner
    # OR designer, router_automations._require_workspace), so a designer could
    # build the automation but not ask for help with its formula, and the 403
    # said "Owner only" to someone who was allowed to be there. One matrix now.
    require_ai(current, "automation-formula-assist")
    desc = (req.description or "").strip()
    if len(desc) < 2:
        raise HTTPException(status_code=400, detail="Describe what the formula should do")
    desc = desc[:_FORMULA_MAX_DESC]
    if req.tableId is None or req.triggerNodeId is None:
        raise HTTPException(status_code=422, detail="A row trigger is required before AI can write a formula")
    require_table_in_tenant(int(req.tableId), current["tenant_id"])
    require_table_reachable(current, int(req.tableId))   # T2428 p3
    table_name, fields = _fetch_schema(int(req.tableId))
    fields = visible_fields(fields, current, int(req.tableId))   # T1100
    target = "condition" if str(req.target or "") == "condition" else "value"
    model = os.environ.get("AI_FORMULA_MODEL", _FORMULA_DEFAULT_MODEL)
    text = call_messages(
        model,
        _automation_formula_prompt(table_name, int(req.triggerNodeId), fields, target,
                                   (req.currentFormula or "").strip()[:4000], req.rowIsList, request),
        [{"role": "user", "content": desc}],
        max_tokens=700, service="AI",
        feature="automation-formula-assist", current=current,    # T1753 S3
    )
    out = _parse_assist_json(text)
    if req.rowIsList:                                            # T2489
        out["formula"] = first_row_refs(out["formula"], req.triggerNodeId)
    suffixes = {str(f["fid"]): SUFFIX_BY_UIDT.get(f["uidt"], "") for f in fields}     # T2495
    out["formula"] = option_text(out["formula"], lambda path, _alone: suffixes.get(path.rsplit("field_", 1)[-1], ""))
    return out


@router.get("/formula-functions")
def formula_functions(target: str = "field", current=Depends(get_current_user)):
    """Canonical Baserow formula-function catalogue (the single S0 source) for the
    formula editor's function autocomplete. Read-only, table-independent. Gated on
    schema-edit to match the rest of the formula surface — the field editor that
    renders the autocomplete is owner-only anyway, so the caller always qualifies.

    T1061: `target=automation` serves the RUNTIME catalogue instead. The two
    languages share a parser and nothing else, so offering the field functions in
    an automation is not a mild inaccuracy — every one of them makes the node
    unsavable (Baserow validates the formula on write and answers 500)."""
    if not can_edit_schema(current):
        raise HTTPException(status_code=403, detail="Schema edit access required")
    if (target or "").strip().lower() == "automation":
        return {"functions": AUTOMATION_FORMULA_FUNCTIONS, "target": "automation"}
    return {"functions": FORMULA_FUNCTIONS, "target": "field"}


# T10 S4 — explain a (possibly unsaved) formula in plain language.
# The model gets the full field catalogue so it can name the referenced fields
# by their human titles, not the raw field('…') tokens.
_EXPLAIN_MAX_FORMULA = 4000


def _no_bold(text):
    """The panel shows an explanation as plain text, so markdown's bold would read as stars (T2494)."""
    return re.sub(r"\*\*(\S(?:.*?\S)?)\*\*", r"\1", text, flags=re.S)


@router.post("/formula-explain", dependencies=[turn(AI_CALL)])
def formula_explain(body: dict, current=Depends(get_current_user)):
    """POST {tableId, formula} → {explanation}
    Translates a Baserow formula into a plain-language description in the
    user's language.  Schema-edit gated; tenant-guarded."""
    require_ai(current, "formula-explain")   # T1753 S4
    table_id = body.get("tableId")
    if not table_id:
        raise HTTPException(status_code=422, detail="tableId required")
    table_id = request_int(table_id, "tableId")
    require_table_in_tenant(table_id, current["tenant_id"])
    require_table_reachable(current, table_id)   # T2428 p3
    formula = str(body.get("formula") or "").strip()[:_EXPLAIN_MAX_FORMULA]
    if not formula:
        raise HTTPException(status_code=422, detail="formula required")
    table_name, fields = _fetch_schema(table_id)
    fields = visible_fields(fields, current, table_id)   # T1100
    model = os.environ.get("AI_FORMULA_MODEL", _FORMULA_DEFAULT_MODEL)
    system = (
        'You are a concise technical assistant. '
        'Explain what the following Baserow formula does, in the user\'s language. '
        'Be brief — 1 to 3 sentences. Focus on the result the user will see in the field, '
        'not on the syntax. Use the field titles from the list below (not the field() tokens). '
        'Do NOT reproduce the formula itself. Write plain text without markdown.\n\n'
        'Table: "' + table_name + '"\n'
        'Fields:\n' + _formula_field_catalog(fields)
    )
    text = call_messages(
        model, system,
        [{"role": "user", "content": formula}],
        max_tokens=300, service="AI",
        feature="formula-explain", current=current,     # T1753 S3
    )
    return {"explanation": _no_bold(text.strip())}


# ════════════════════════════════════════════════════════════════
# T2651 -- the Text of a record card, written from the user's words.
# Same contract as /formula-assist: NOTHING is written here. The text comes back
# as a proposal; the designer shows it composed for the open record and the user
# takes it or leaves it. Two things differ from the formula:
#   - the answer is CHECKED here (record_text_ai.check_text) before it is
#     returned: every field a visible field of this table, stored as field_N,
#     every function one that exists, every condition closed. Baserow validates a
#     formula on save; nothing validates a token later, a bad one just shows
#     nothing on the card.
#   - what cannot be done comes back as `problem`, with an empty text.
# The model is told field names, types and select options. No value of a record
# is read here at all -- the preview is composed in the browser, from the row
# the designer already holds.
# ════════════════════════════════════════════════════════════════
class RecordTextAssistReq(BaseModel):
    tableId: int
    description: str
    currentText: str = ""


def _record_text_table(current, table_id):
    require_table_in_tenant(table_id, current["tenant_id"])
    require_table_reachable(current, table_id)
    table_name, fields = _fetch_schema(table_id)
    return table_name, visible_fields(fields, current, table_id)


@router.post("/record-text-assist", dependencies=[turn(AI_CALL)])
def record_text_assist(req: RecordTextAssistReq, request: Request = None, current=Depends(get_current_user)):
    require_ai(current, "record-text-assist")
    table_name, fields = _record_text_table(current, req.tableId)
    desc = (req.description or "").strip()
    if len(desc) < 2:
        raise HTTPException(status_code=400, detail="Describe what the text should say")
    desc = desc[:record_text_ai.MAX_REQUEST]
    current_text = (req.currentText or "").strip()
    if len(current_text) > record_text_ai.MAX_TEXT:
        # never cut: Accept replaces the whole text, so a cut one would lose its end
        raise HTTPException(status_code=400, detail="This text is too long for AI to change (over %d characters). Shorten it by hand first." % record_text_ai.MAX_TEXT)
    model = os.environ.get("AI_FORMULA_MODEL", _FORMULA_DEFAULT_MODEL)   # one model for the designer's writing help
    system = cached_system(
        record_text_ai.stable_prompt(table_name, fields),
        volatile=today_line(request) + "\n" + record_text_ai.edit_block(current_text))
    parsed = call_structured(
        model, system, [{"role": "user", "content": desc}],
        record_text_ai.ANSWER_SCHEMA, max_tokens=3000, service="AI",
        feature="record-text-assist", current=current)
    return record_text_ai.read_answer(parsed, fields, keep_refs=token_refs(current_text))


@router.post("/record-text-explain", dependencies=[turn(AI_CALL)])
def record_text_explain(body: dict, current=Depends(get_current_user)):
    """POST {tableId, text} -> {explanation}. Changes nothing."""
    require_ai(current, "record-text-explain")
    table_id = body.get("tableId")
    if not table_id:
        raise HTTPException(status_code=422, detail="tableId required")
    table_name, fields = _record_text_table(current, request_int(table_id, "tableId"))
    text = str(body.get("text") or "").strip()[:record_text_ai.MAX_TEXT]
    if not text:
        raise HTTPException(status_code=422, detail="text required")
    model = os.environ.get("AI_FORMULA_MODEL", _FORMULA_DEFAULT_MODEL)   # one model for the designer's writing help
    out = call_messages(
        model, record_text_ai.explain_prompt(table_name, fields),
        [{"role": "user", "content": text}],
        max_tokens=300, service="AI",
        feature="record-text-explain", current=current)
    return {"explanation": record_text_ai.in_words(_no_bold(out.strip()), fields)}


# ════════════════════════════════════════════════════════════════
# Rich-text writing assistant (NL -> rich-text HTML fragment).
# One AI entry point for long-text / rich-text fields, exposed as the
# Sparkles button in RichTextEditor: the user either improves the existing
# content (preset quick-actions or a free instruction) or writes something
# new (empty field). Text-in / text-out — NO table schema, NO data access —
# so any authenticated user qualifies. The result comes back as an HTML
# fragment; the client renders it as a PROPOSAL and, on accept, runs it
# through the SAME mdToHtml/DOMPurify allow-list as every other rich-text
# value, then saves via the normal permission-checked PATCH path. Nothing
# is written here.
# ════════════════════════════════════════════════════════════════

_TEXT_DEFAULT_MODEL = ai_settings.MODEL_SONNET   # override via AI_TEXT_MODEL
_TEXT_MAX_INSTRUCTION = 2000
_TEXT_MAX_CONTENT = 12000
# Mirror of RichTextCell._DP ALLOWED_TAGS that make sense for generated prose —
# anything outside this set is stripped client-side by DOMPurify anyway.
_TEXT_ALLOWED_TAGS = "<p>, <br>, <strong>, <em>, <u>, <s>, <h1>, <h2>, <ul>, <ol>, <li>, <a href>"


def _text_system_prompt(has_content, request=None):
    base = (
        "You are a writing assistant embedded in the rich-text field editor of a business panel.\n"
        "Respond with ONLY the resulting content as an HTML fragment — no explanation, no commentary, "
        "no markdown code fences, no <html>/<head>/<body> wrapper.\n"
        "Use only these HTML tags: " + _TEXT_ALLOWED_TAGS + ". Wrap paragraphs in <p>. "
        "Do not use inline styles, classes, scripts, images or tables.\n"
        "Write in the same language as the instruction and the existing content (typically Polish or English).\n"
    )
    if has_content:
        base += (
            "\nYou are given the field's CURRENT content and an instruction.\n"
            "- If the instruction asks to edit, fix, rewrite, shorten, expand, translate or reformat the "
            "current content, return the FULL revised content — preserve the meaning and every concrete value "
            "(numbers, codes, names, prices, dates) unless the instruction explicitly says to change them.\n"
            "- If the instruction asks for something new and unrelated to the current content, return that "
            "new content instead.\n"
        )
    else:
        base += "\nThe field is empty. Write new content following the instruction.\n"
    return base + "\n" + today_line(request) + "\n"   # T2640: "date it today", "by Friday"


class TextAssistReq(BaseModel):
    instruction: str = ""
    content: str = ""


@router.post("/text-assist", dependencies=[turn(AI_CALL)])
def text_assist(req: TextAssistReq, request: Request = None, current=Depends(get_current_user)):
    require_ai(current, "text-assist")    # T1753 S4/S5: any signed-in user, but budgeted
    if not is_configured():
        raise HTTPException(status_code=501, detail="AI not configured (ANTHROPIC_API_KEY missing)")
    instruction = (req.instruction or "").strip()
    if len(instruction) < 1:
        raise HTTPException(status_code=400, detail="Describe what the assistant should do")
    if len(instruction) > _TEXT_MAX_INSTRUCTION:
        instruction = instruction[:_TEXT_MAX_INSTRUCTION]
    content = (req.content or "")[:_TEXT_MAX_CONTENT]
    has_content = bool(content.strip())
    user_msg = instruction
    if has_content:
        user_msg = "INSTRUCTION:\n" + instruction + "\n\nCURRENT CONTENT (HTML):\n" + content
    model = os.environ.get("AI_TEXT_MODEL", _TEXT_DEFAULT_MODEL)
    text = call_messages(
        model, _text_system_prompt(has_content, request),
        [{"role": "user", "content": user_msg}],
        max_tokens=2000, service="AI",
        feature="text-assist", current=current,         # T1753 S3
    )
    html = (text or "").strip()
    # strip a stray ```html … ``` fence if the model added one despite instructions
    if html.startswith("```"):
        html = html.strip("`")
        nl = html.find("\n")
        if nl != -1 and html[:nl].strip().lower() in ("html", "xml"):
            html = html[nl + 1:]
        html = html.strip()
    return {"html": html}


# ════════════════════════════════════════════════════════════════
# T24 S2: per-cell AI provenance (cosmetic "AI computed" marker).
# A row exists iff that cell's current value was produced by AI fill and has
# not since been overwritten by a human. NEVER gates data -- purely advisory,
# so any tenant user may read/write provenance for their own tenant (the
# table-in-tenant guard is the only check). All writes are best-effort: a
# failure here must never break the AI fill flow or a normal cell edit.
# Fully-qualified panel.ai_provenance everywhere -> snapshot search_path is
# irrelevant (provenance is live-only, like other panel.* bookkeeping).
# ════════════════════════════════════════════════════════════════
_PROV_DDL_DONE = False


def _prov_ensure(cur):
    global _PROV_DDL_DONE
    if _PROV_DDL_DONE:
        return
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute(
        "CREATE TABLE IF NOT EXISTS panel.ai_provenance ("
        "  tenant_id  TEXT        NOT NULL,"
        "  table_id   INTEGER     NOT NULL,"
        "  row_id     INTEGER     NOT NULL,"
        "  field_id   INTEGER     NOT NULL,"
        "  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),"
        "  PRIMARY KEY (tenant_id, table_id, row_id, field_id))")
    _PROV_DDL_DONE = True


def _prov_fid(key):
    """'field_123' or '123' -> 123; None on garbage."""
    m = re.search(r"(\d+)", str(key or ""))
    return int(m.group(1)) if m else None


_PROV_MAX_FIELDS = 1000


def _require_fields_of_table(table_id, fids):
    conn = pg_connect(connect_timeout=8)
    try:
        own = {int(r[0]) for r in field_catalog(conn.cursor(), int(table_id))}
    finally:
        conn.close()
    if set(fids) - own:
        raise HTTPException(status_code=404, detail="Field not found")


class ProvReq(BaseModel):
    tableId: int
    rowId: int
    fields: List[str] = []
    op: str = "set"      # "set" (mark AI-computed) | "clear" (human overwrote)


@router.post("/provenance")
def set_provenance(req: ProvReq, current=Depends(get_current_user)):
    require_table_in_tenant(req.tableId, current["tenant_id"])
    require_row_access(current, req.tableId, [req.rowId])   # T2371: the way to the table (_require_table_reach) and the row
    # T2412: one call marks the cells of ONE row, so it can never name more fields
    # than a table has (LIVE max 2026-12-17: 248). A list past the cap is refused
    # with a sentence, and the rows go in one statement, not one INSERT each.
    if len(req.fields or []) > _PROV_MAX_FIELDS:
        raise HTTPException(status_code=422, detail="Too many fields in one call (max %d)." % _PROV_MAX_FIELDS)
    fids = sorted({f for f in (_prov_fid(x) for x in (req.fields or [])) if f is not None})
    if not fids:
        return {"ok": True, "count": 0}
    # T2512: the mark decides whether a recompute may overwrite the cell, so it is
    # set and cleared only by somebody who may write that cell, and only on a field
    # of this table. An unreadable rule refuses (503), as every write gate does.
    try:
        locked = unwritable_cols(current, req.tableId)
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable("router_ai.set_provenance", tid=req.tableId)
    if any("field_%d" % f in locked for f in fids):
        raise HTTPException(status_code=403, detail="No access to one or more fields")
    _require_fields_of_table(req.tableId, fids)
    tenant = current["tenant_id"]
    op = (req.op or "set").strip().lower()
    conn = pg_connect(connect_timeout=8)
    try:
        cur = conn.cursor()
        _prov_ensure(cur)
        if op == "clear":
            cur.execute(
                "DELETE FROM panel.ai_provenance "
                "WHERE tenant_id=%s AND table_id=%s AND row_id=%s AND field_id = ANY(%s)",
                (tenant, int(req.tableId), int(req.rowId), fids))
        else:
            cur.execute(
                "INSERT INTO panel.ai_provenance (tenant_id, table_id, row_id, field_id) "
                "SELECT %s, %s, %s, f FROM unnest(%s::int[]) AS f "
                "ON CONFLICT (tenant_id, table_id, row_id, field_id) "
                "DO UPDATE SET created_at = now()",
                (tenant, int(req.tableId), int(req.rowId), fids))
        conn.commit()
        return {"ok": True, "count": len(fids), "op": op}
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return {"ok": False, "count": 0}      # cosmetic -- never surface as an error
    finally:
        conn.close()


@router.get("/provenance")
def get_provenance(tableId: int, current=Depends(get_current_user)):
    require_table_in_tenant(tableId, current["tenant_id"])
    require_table_reachable(current, tableId)   # T2371
    cells = {}
    conn = pg_connect(connect_timeout=8)
    try:
        cur = conn.cursor()
        _prov_ensure(cur)
        cur.execute(
            "SELECT row_id, field_id FROM panel.ai_provenance "
            "WHERE tenant_id=%s AND table_id=%s",
            (current["tenant_id"], int(tableId)))
        for row_id, field_id in cur.fetchall():
            cells.setdefault(str(row_id), []).append("field_%d" % field_id)
    except Exception:
        cells = {}
    finally:
        conn.close()
    seen = set(visible_ids(current, tableId, list(cells))) if cells else set()   # T2371: a hidden row is not named
    # T2412: nor is a column the caller's role may not see (its id would leak).
    blocked = blocked_cols_for_request(current, tableId) if cells else set()
    out = {}
    for k, v in cells.items():
        keep = [c for c in v if c not in blocked]
        if k in seen and keep:
            out[k] = keep
    return {"tableId": int(tableId), "cells": out}


# -- T81-S5: mount the split sub-routers ------------------------------------
# nl-filter (F4) -> router_ai_nlfilter; fill-fields (T24) -> router_ai_fill.
# Both are prefix-less and inherit this router prefix /api/ai, so the public
# surface is identical to the pre-split monolith.
# ════════════════════════════════════════════════════════════════
# T1753 S3 -- GET /api/ai/usage: what this tenant's AI has cost.
#
# Reads panel.ai_usage, which anthropic_client writes one row into per call.
# Owner gate on the REAL role: the usage log names WHO asked for what, so it is
# a window on colleagues' activity, not a builder surface -- that is the line
# between owner and can_admin_workspace and it puts this one on the owner side.
#
# SCOPE NOTE, because the ticket asked for more than the architecture allows:
# T1753 S3 specifies "owner: own tenant; operator: all tenants". The second half
# has no session that could ask for it -- T83-S5 removed the platform operator
# outright, and deps.get_current_user now binds every session to the tenant it
# was minted for with no bypass ("Emergency access to customer data = SSH/psql,
# OUTSIDE the application"). So a cross-tenant AI-usage view is not a missing
# endpoint here, it is a surface that does not exist yet; until one does, the
# all-tenant question is answered with SQL against panel.ai_usage, which
# ai_usage.summary(tenant_id=None) already returns. Recorded rather than
# silently narrowed, so nobody reads the single-tenant answer as the whole one.
# ════════════════════════════════════════════════════════════════
@router.get("/budget")
def ai_budget_status(current=Depends(get_current_user)):
    """T2109: this tenant's monthly AI credits {limit, used, pct, level, month}.
    Any signed-in owner/designer may read it (it is the number behind the
    refusal they would otherwise meet blind); limit None = no monthly budget."""
    from . import ai_budget
    if not (can_edit_schema(current)):
        raise HTTPException(status_code=403, detail="Available to designers and owners.")
    return ai_budget.status(current.get("tenant_id"))


@router.get("/usage")
def ai_usage_report(days: int = 30, limit: int = 200, current=Depends(get_current_user)):
    require_owner(current)
    days = max(1, min(int(days), 365))
    limit = max(1, min(int(limit), 2000))
    out = ai_usage.summary(tenant_id=current["tenant_id"], days=days, limit=limit)
    cfg = ai_settings.load(current["tenant_id"])
    out["settings"] = _ai_settings_out(cfg)
    return out


# ════════════════════════════════════════════════════════════════
# T1805: THE WAY BACK IN. `ai_settings.save()` existed from T1753 S5 and had NOT
# ONE CALLER -- no route wrote ai.json, so the kill-switch and all three budgets
# were settable only by an operator editing a file on the machine. That was
# survivable while the default was ON (only somebody whose owner had deliberately
# switched AI off ever met it). T1793 flipped the default to OFF, and from that
# commit EVERY new workspace lands in the state with no way out of it.
#
# The refusal even pointed at a screen that does not exist -- "an owner can switch
# them back on in workspace settings". T1793 corrected the wording to something
# true; this is the other half, and it is the half that makes the sentence worth
# saying again.
#
# Owner-only, the same gate the usage report uses: the kill-switch IS a safety
# control, and the person who may read the bill is the person who may set it.
# The write is AUDITED for the same reason -- `log_change` with both sides, so
# "AI stopped working" can be answered with a timestamp and a name instead of a
# guess. Row-less subject (None, None) is the shape router_automations already
# uses for settings-like changes.
class AiSettingsIn(BaseModel):
    enabled: bool | None = None
    dailyCalls: int | None = None
    dailyTokens: int | None = None
    userDailyCalls: int | None = None
    features: dict | None = None
    highRiskOps: bool | None = None   # T2113: AI may propose field type change / field, table delete
    highRiskConnector: bool | None = None   # T2227: an owner's designer connector may apply them
    accessConnector: bool | None = None   # T2562: the owner's designer connector may change who sees a table
    dataChat: bool | None = None      # T2134: the assistant's "Ask" mode for every user


def _ai_settings_out(cfg):
    """The wire shape, identical to the block /usage already embeds -- one
    spelling, so a screen reading either cannot drift from the other."""
    return {"enabled": cfg.get("enabled", ai_settings.DEFAULT_ENABLED),
            "dailyCalls": cfg.get("daily_calls", 0),
            "dailyTokens": cfg.get("daily_tokens", 0),
            "userDailyCalls": cfg.get("user_daily_calls", 0),
            "features": cfg.get("features", {}),
            "highRiskOps": bool(cfg.get("high_risk_ops", ai_settings.DEFAULT_HIGH_RISK)),
            "highRiskConnector": cfg.get("high_risk_connector") is True,   # T2227
            "accessConnector": cfg.get("access_connector") is True,   # T2562
            "dataChat": bool(cfg.get("data_chat", ai_settings.DEFAULT_DATA_CHAT))}


@router.get("/settings")
def ai_settings_read(current=Depends(get_current_user)):
    require_owner(current)
    return _ai_settings_out(ai_settings.load(current["tenant_id"]))


@router.put("/settings")
def ai_settings_write(req: AiSettingsIn, current=Depends(get_current_user)):
    require_owner(current)
    tid = current["tenant_id"]
    before = ai_settings.load(tid)
    # A PARTIAL body edits one field and leaves the rest alone: a screen that
    # sends only the toggle must not silently zero three budgets it never showed.
    # `save` normalises whatever it is handed, so the merge happens here, against
    # what is actually stored, rather than against a client's idea of it.
    merged = dict(before)
    if req.enabled is not None:
        merged["enabled"] = bool(req.enabled)
    if req.highRiskOps is not None:
        merged["high_risk_ops"] = bool(req.highRiskOps)
    if req.highRiskConnector is not None:   # T2227
        merged["high_risk_connector"] = bool(req.highRiskConnector)
    if req.accessConnector is not None:   # T2562
        merged["access_connector"] = bool(req.accessConnector)
    if req.dataChat is not None:
        merged["data_chat"] = bool(req.dataChat)
    for wire, key in (("dailyCalls", "daily_calls"), ("dailyTokens", "daily_tokens"),
                      ("userDailyCalls", "user_daily_calls")):
        v = getattr(req, wire)
        if v is not None:
            if int(v) < 0:   # int-ok: declared as a number in AiSettingsIn
                raise HTTPException(status_code=422,
                                    detail="%s must be 0 (unlimited) or more" % wire)
            merged[key] = int(v)   # int-ok: as above
    if req.features is not None:
        # T2147 (S-3): a model is REFUSED here, with the reason, not silently
        # dropped by save() -- an owner who picked one must learn it did not
        # take, and why. Judged against the default every feature runs on.
        from .router_ai_chat import DEFAULT_MODEL as _CHAT_DEFAULT_MODEL
        for _name, _sub in (req.features or {}).items():
            _m = _sub.get("model") if isinstance(_sub, dict) else None
            if _m is None or _m == "":
                continue
            _why = ai_settings.model_problem(tid, _m, _CHAT_DEFAULT_MODEL)
            if _why:
                raise HTTPException(status_code=422, detail="features.%s.model: %s" % (str(_name)[:60], _why))
        merged["features"] = req.features
    ai_settings.save(tid, merged)
    after = ai_settings.load(tid)
    out_before, out_after = _ai_settings_out(before), _ai_settings_out(after)
    changed = {k: {"from": out_before[k], "to": out_after[k]}
               for k in out_after if out_before.get(k) != out_after[k]}
    if changed:
        # Only a REAL change is journalled. A screen that saves on every blur
        # would otherwise fill the log with entries that record nothing, and a
        # log nobody can skim is the same as no log (T1146's retention lesson).
        from . import audit as _audit
        _audit.log_change("ai.settings", None, None, changed, current)
    return out_after


from .router_ai_nlfilter import router as _nl_router     # noqa: E402
from .router_ai_fill import router as _fill_router       # noqa: E402
from .router_ai_article import router as _article_router  # noqa: E402  (T74)
from .ai_fill_jobs import router as _fill_jobs_router    # noqa: E402  (T1963)
router.include_router(_nl_router)
router.include_router(_fill_router)
router.include_router(_fill_jobs_router)
router.include_router(_article_router)
