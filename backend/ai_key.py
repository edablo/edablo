# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_key.py -- T2339 (epic T719, self-hosted EDABLO): the installation's
# Anthropic API key -- whether there is one, and how to keep it out of text.
#
# The key lives in ONE place: ANTHROPIC_API_KEY in the installation's .env (on
# our servers: systemd EnvironmentFile; self-hosted: the compose .env). It is
# read here and handed to the SDK by anthropic_client; nothing else reads it.
#
# What this module promises is the NEGATIVE: the value never leaves the process
# as text -- not in a log line, not in an API answer, not in /me, not in the
# panel.ai_usage `detail` column, not in a GlitchTip event. Callers that only
# need to know "is AI set up here" get a bool (configured()), never the value.
# redact() is the second layer for text that might quote it by accident (an
# exception message from a library, a header echoed in an error body).
import os
import re

ENV_VAR = "ANTHROPIC_API_KEY"

# Anthropic keys are `sk-ant-<kind>-<base64ish>`; anything shaped like one is
# scrubbed even when it is NOT the configured value (a key pasted into a field,
# an old key quoted in an error) -- a false positive costs a word of a log line.
_KEY_SHAPE = re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")
MASK = "[redacted]"


def get() -> str:
    """The key, or "" -- for anthropic_client only."""
    return os.environ.get(ENV_VAR) or ""


def configured() -> bool:
    return bool(get())


def redact(text):
    """`text` with the configured key and anything key-shaped replaced by MASK.
    Non-strings pass through unchanged."""
    if not isinstance(text, str) or not text:
        return text
    key = get().strip()
    if len(key) >= 8 and key in text:
        text = text.replace(key, MASK)
    return _KEY_SHAPE.sub(MASK, text)


def redact_deep(value, _depth=0):
    """redact() applied to every string inside nested dicts/lists/tuples (a
    Sentry event). Depth-capped: an event is a tree, never a cycle, but a bug
    elsewhere must not turn error reporting into a RecursionError."""
    if _depth > 40:
        return value
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redact_deep(v, _depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_deep(v, _depth + 1) for v in value]
    if isinstance(value, tuple):
        return tuple(redact_deep(v, _depth + 1) for v in value)
    return value
