# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_settings.py -- T1753 S5: per-tenant AI budget + kill-switch.
#
# One JSON file per tenant: tenant_settings/ai.json, beside settings.json and
# resolved the same way (tenant_paths.tenant_settings_dir -> data volume outside
# the repo; publish copies DEV->LIVE, backup.sh takes the whole directory).
#
# WHY ITS OWN FILE and not a key in settings.json: tenant_settings._write_raw
# reads and rewrites the WHOLE settings dict, so two concurrent saves of
# different keys can drop each other's write. Role labels losing a race is
# annoying; a KILL-SWITCH losing a race is a control that reports itself set and
# is not. (T1744 reached the same conclusion for row-scope rules on the same
# day, independently -- so the file is now the convention for anything in
# tenant_settings/ that is a safety control rather than a label.)
#
# Shape (every key optional; the file itself is optional):
#   {
#     "enabled":             true,   // kill-switch. false -> every AI call refused
#                                    //   ABSENT -> DEFAULT_ENABLED (today: off)
#     "daily_calls":         0,      // per TENANT per day; 0 = unlimited
#     "daily_tokens":        0,      // per TENANT per day, input+output; 0 = unlimited
#     "user_daily_calls":    0,      // per USER per day, all features; 0 = unlimited
#     "features": {                  // per-feature overrides, same three keys
#       "help": {"user_daily_calls": 20},
#       "builder_chat": {"model": "claude-sonnet-5-6", "effort": "medium"}   // T2107: optional model id
#     },
#     "high_risk_ops":       false   // T2113: may AI PROPOSE high-risk structure ops
#                                    //   (field type change, field/table delete)?
#                                    //   ABSENT -> off. The maintainer 2026-10-30: ON for the
#                                    //   sandbox and intern tenants, OFF for customers
#                                    //   until he turns it on per customer.
#     "high_risk_connector": false   // T2227: may the designer CONNECTOR of an OWNER also
#                                    //   APPLY (and undo) those ops itself, with
#                                    //   confirm_destructive + the typed name? Only with
#                                    //   high_risk_ops on. ABSENT -> off: every other
#                                    //   workspace keeps "applied only in the panel".
#     "data_chat":           false   // T2134: the assistant's "Ask" mode (data questions)
#                                    //   for EVERY user of the workspace. ABSENT -> off
#                                    //   (the maintainer 2026-11-03). Counts against the same budget
#                                    //   as every other AI feature.
#   }
#
# Counting and enforcement live in ai_usage.py; this module only owns the file.

import json
import logging
import os
import re
import threading

from .atomic_json import write_json_atomic   # T2443
from .tenant_paths import tenant_settings_dir
from .observability.swallow import swallow

_log = logging.getLogger("edablo.ai_settings")

_FILENAME = "ai.json"
_write_lock = threading.Lock()

# The keys a limit may be expressed in, tenant-wide and per-feature alike.
LIMIT_KEYS = ("daily_calls", "daily_tokens", "user_daily_calls")

# WHAT "no ai.json" MEANS. Flipped True -> False on 2026-09-21 (T1793, audit
# P-09, the maintainer's decision): a workspace nobody configured must not be able to
# spend money on the model. The flip is only safe because the 13 tenants that
# existed on that day were first given an EXPLICIT {"enabled": true} by
# backend/scripts/migrate_ai_default_off.py -- absent that migration the same
# line silently turns AI off for everyone already using it.
#
# ⚠ ONE NAME, READ EVERYWHERE. Until this commit the answer to "what happens
# with no file" was written out as a bare `True` in FOUR places (DEFAULTS,
# load(), save(), and a `cfg.get("enabled", True)` in both ai_usage.py and
# router_ai.py). Flipping one of five would have left the other four saying the
# opposite, and nothing would have failed -- the readers only disagree for a
# config that has no "enabled" key, which is exactly the case being changed.
DEFAULT_ENABLED = False

DEFAULT_HIGH_RISK = False

DEFAULT_DATA_CHAT = False

DEFAULTS = {"enabled": DEFAULT_ENABLED, "daily_calls": 0, "daily_tokens": 0,
            "user_daily_calls": 0, "features": {}, "high_risk_ops": DEFAULT_HIGH_RISK,
            "high_risk_connector": False, "access_connector": False, "data_chat": DEFAULT_DATA_CHAT}


def _path(tenant_id):
    return os.path.join(tenant_settings_dir(tenant_id), _FILENAME)


def _int0(v):
    """A limit is a non-negative int; anything else means 'not set' (0).

    Deliberately forgiving about the WIRE type (a JSON "20" is a limit) and
    unforgiving about the VALUE: a negative number would otherwise read as
    'limit reached before the first call', which is a kill-switch wearing the
    wrong name."""
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


# T2107: a feature may name its MODEL ("features.builder_chat.model"). Only a
# plausible Anthropic id is kept -- anything else is dropped and the feature's
# own default applies, so a typo costs a default model, never a 400 per call.
_MODEL_RE = re.compile(r"^claude-[a-z0-9][a-z0-9.\-]{2,60}$")


def _feature(sub):
    out = {k: _int0(sub.get(k)) for k in LIMIT_KEYS if sub.get(k) is not None}
    m = sub.get("model")
    if isinstance(m, str) and _MODEL_RE.match(m.strip()):
        out["model"] = m.strip()
    e = sub.get("effort")
    if isinstance(e, str) and e.strip() in EFFORTS:
        out["effort"] = e.strip()
    return out


# T2120: and its EFFORT -- the API's own five levels only, same rule as the model.
EFFORTS = ("low", "medium", "high", "xhigh", "max")


# ── T2147 (audit 2026-11-04, S-3): which model a workspace may be put on ──────
# `_MODEL_RE` above answers "does this look like a model id". It let an owner
# move the assistant to the most expensive model there is, and a workspace with
# no monthly credit limit (ai_budget.credits_limit -> None, check() passes) had
# no ceiling behind that choice at all. Two rules, both enforced on WRITE (422,
# naming what is allowed) and again on READ (model_for), so a value stored
# before the rule, hand-edited into ai.json, or left behind after the plan's
# credit limit was removed, cannot be what a call actually runs on:
#   1. the model must be on the operator's allowlist -- AI_ALLOWED_MODELS in the
#      environment (comma-separated ids), else DEFAULT_ALLOWED_MODELS;
#   2. a workspace with NO monthly credit limit may not select a model priced
#      above the feature's default.
# T2490: the built-in model ids, ONE place. Every feature's default is one of
# these three (each still has its own .env override); the next model switch is an
# edit here plus a price row in ai_usage._PRICES.
MODEL_HAIKU = "claude-haiku-5-5"
MODEL_SONNET = "claude-sonnet-5-6"
MODEL_OPUS = "claude-opus-5-6"
# The previous generation stays on the list: a workspace that saved a 5.5 id
# explicitly keeps running on it.
DEFAULT_ALLOWED_MODELS = (MODEL_HAIKU, MODEL_SONNET, MODEL_OPUS,
                          "claude-sonnet-5-5", "claude-opus-5-5")


def allowed_models():
    """The operator's allowlist, in the order given."""
    raw = os.environ.get("AI_ALLOWED_MODELS", "")
    got = tuple(dict.fromkeys(m.strip() for m in raw.split(",") if _MODEL_RE.match(m.strip())))
    return got or DEFAULT_ALLOWED_MODELS


def _price(model):
    """One number to compare two models by: input + output USD per MTok on the
    base card (ai_usage._PRICES, the table the cost column is built from)."""
    from .ai_usage import price_of
    pin, pout = price_of(model)
    return float(pin) + float(pout)


def _no_credit_ceiling(tenant_id):
    """True when nothing caps this workspace's monthly AI spend. A limit that
    cannot be READ counts as no limit: the rule exists for exactly the case
    where no ceiling stands behind the choice."""
    try:
        from .ai_budget import credits_limit
        return credits_limit(tenant_id) is None
    except Exception:
        swallow("ai_settings.credit_ceiling_unreadable", tenant=str(tenant_id))
        return True


def model_problem(tenant_id, model, default):
    """Why `model` may not be selected for this workspace, in words an owner
    can act on -- or None when it may."""
    m = str(model or "").strip()
    allowed = allowed_models()
    if m not in allowed:
        return ("Model '%s' is not available. Allowed models: %s." % (m[:80], ", ".join(allowed)))
    if default and _price(m) > _price(default) and _no_credit_ceiling(tenant_id):
        return ("Model '%s' costs more than the default (%s), and this workspace has no monthly "
                "AI credit limit. Set a credit limit on the plan first, or pick a model that "
                "costs no more than the default." % (m, default))
    return None


def model_for(cfg, feature, default, tenant_id=None):
    """The model a feature runs on: features.<feature>.model when it is still
    ALLOWED for this workspace (model_problem), else `default`.

    T2147: the stored value is re-judged on every read. A refusal is not an
    error for the user -- the call runs on the default and the journal says
    which workspace holds a model it may no longer use."""
    m = ((cfg.get("features") or {}).get(feature) or {}).get("model")
    if not m or m == default:
        return default
    if model_problem(tenant_id, m, default) is not None:
        # Not swallow(): nothing was raised, and that helper reads the live
        # exception. A WARNING is a journal line (and a breadcrumb), not an event.
        _log.warning("ai_settings: tenant %s feature %s holds model %r it may not use; running %s",
                     tenant_id, feature, str(m)[:80], default)
        return default
    return m


def effort_for(cfg, feature, default):
    """The effort a feature runs at: features.<feature>.effort, else `default`."""
    return ((cfg.get("features") or {}).get(feature) or {}).get("effort") or default


def load(tenant_id):
    """Whole AI config for a tenant, defaults filled in. Never raises: a missing
    or corrupt file must not take the panel's AI down, it must leave it at the
    documented default (on = no limits), and say so in the journal."""
    cfg = dict(DEFAULTS)
    cfg["features"] = {}
    try:
        with open(_path(tenant_id), encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return cfg
    except Exception:
        swallow("ai_settings.load", tenant=tenant_id)
        return cfg
    if not isinstance(raw, dict):
        return cfg
    cfg["enabled"] = raw.get("enabled", DEFAULT_ENABLED) is not False
    cfg["high_risk_ops"] = raw.get("high_risk_ops") is True
    cfg["high_risk_connector"] = raw.get("high_risk_connector") is True   # T2227
    cfg["access_connector"] = raw.get("access_connector") is True   # T2562
    cfg["data_chat"] = raw.get("data_chat") is True
    for k in LIMIT_KEYS:
        cfg[k] = _int0(raw.get(k))
    feats = raw.get("features")
    if isinstance(feats, dict):
        for name, sub in feats.items():
            if isinstance(sub, dict):
                cfg["features"][str(name)] = _feature(sub)
    return cfg


def limits_for(cfg, feature):
    """Both budgets that apply to one feature, at the scope each is counted in:

        {"tenant":  {...}}   top-level keys -- counted across ALL features
        {"feature": {...}}   features.<name> -- counted for THAT feature only

    BOTH apply; neither overrides the other, and the tighter one simply refuses
    first. `{"user_daily_calls": 50, "features": {"help-ask":
    {"user_daily_calls": 20}}}` means 20 Help questions per user per day inside
    an overall 50 AI calls per user per day, which is what a nested quota is
    normally taken to mean.

    T1753 Verify, measured 2026-09-19: this used to be "the per-feature value
    OVERRIDES the tenant one", and the scope came along for the ride -- a
    per-feature limit was compared against the user's calls across EVERY
    feature. A designer with a 2/day Help budget was refused their first Help
    question because they had used the automation formula assist earlier, and
    the refusal said "you have used your daily AI limit (2 requests)" to
    someone who had asked once. A limit that refuses for a reason the user
    cannot see is worse than no limit: it reads as the feature being broken."""
    feat = {}
    for k, v in ((cfg.get("features") or {}).get(feature) or {}).items():
        if k in LIMIT_KEYS:
            feat[k] = _int0(v)
    return {"tenant": {k: _int0(cfg.get(k)) for k in LIMIT_KEYS},
            "feature": {k: feat.get(k, 0) for k in LIMIT_KEYS}}


def save(tenant_id, cfg):
    """Persist the config atomically (tmp + os.replace), normalised through
    load()'s rules so a hand-edited or API-sent value cannot store a shape the
    reader would then have to guess at."""
    clean = {"enabled": cfg.get("enabled", DEFAULT_ENABLED) is not False,
             "high_risk_ops": cfg.get("high_risk_ops") is True,
             "high_risk_connector": cfg.get("high_risk_connector") is True,   # T2227
             "access_connector": cfg.get("access_connector") is True,   # T2562: who sees a table (proposal_access)
             "data_chat": cfg.get("data_chat") is True}
    for k in LIMIT_KEYS:
        clean[k] = _int0(cfg.get(k))
    feats = {}
    src = cfg.get("features")
    if isinstance(src, dict):
        for name, sub in src.items():
            if isinstance(sub, dict):
                got = _feature(sub)
                if got:
                    feats[str(name)] = got
    clean["features"] = feats
    path = _path(tenant_id)
    with _write_lock:
        write_json_atomic(path, clean, ensure_ascii=False, indent=2)
    return clean
