# SPDX-License-Identifier: AGPL-3.0-or-later
"""What a failed webhook tells the person: the words of the other service, bounded, and
the way the call failed. Moved unchanged out of router_actions.py (T2700)."""
import logging
import re

# ── n8n webhook dispatch (slice 2) ────────────────────────
_N8N_TIMEOUT = 25  # seconds

log = logging.getLogger(__name__)

# n8n's answer when the PATH exists but not under the method we used. Measured
# against live n8n 2026-08-27 (T1193):
#   {"code":404,"message":"This webhook is not registered for POST requests.
#                          Did you mean to make a GET request?"}
# It names the method that WOULD work, which is the whole answer to the bug --
# so we parse it out and say it in our own words too, rather than hoping the
# designer reads to the end of a quoted sentence.
# The suggestion clause is OPTIONAL on purpose: the first half ("not registered
# for POST requests") is what identifies the case, the second ("Did you mean to
# make a GET request?") is what lets us name the cure. n8n corroborates the
# split structurally -- it omits the `hint` key for this 404 and sets one for
# every other 404 -- but only the prose carries the method NAME, so the prose is
# what we read, and we still recognise the case if the suggestion ever goes away.
_N8N_METHOD_MISMATCH = re.compile(
    r'not registered for\s+(?P<got>[A-Za-z]+)\s+requests?'
    r'(?:.*?make\s+an?\s+(?P<want>[A-Za-z]+)\s+request)?',
    re.IGNORECASE | re.DOTALL)

_UPSTREAM_MAX = 400


def _upstream_message(resp):
    """What the upstream service ACTUALLY said, bounded. '' when it said nothing
    quotable.

    n8n replies to a failed webhook call with {"code","message","hint"}; the
    hint is where "the workflow must be active" and "click Execute workflow"
    live, so both fields are worth carrying.
    """
    try:
        data = resp.json()
    except ValueError:   # T1300: requests' JSONDecodeError is a ValueError; a non-JSON body is the only expected failure
        return (getattr(resp, 'text', '') or '').strip()[:_UPSTREAM_MAX]
    if isinstance(data, dict):
        parts = [str(data[k]).strip() for k in ('message', 'hint') if data.get(k)]
        if parts:
            return ' '.join(parts)[:_UPSTREAM_MAX]
    return (getattr(resp, 'text', '') or '').strip()[:_UPSTREAM_MAX]


def _webhook_error_detail(resp, what='Webhook'):
    """One line the designer can ACT on: our frame plus the service's own words.

    T1193: three surfaces reported "returned 404" while n8n was answering, every
    single time, with the sentence that solved it -- including which method to
    use. A status code is not a diagnosis; never collapse an upstream error to
    one. The method mismatch gets promoted to the front because it is both the
    commonest cause and the one whose fix lives in OUR UI (the button's Method
    field), not in n8n.
    """
    said = _upstream_message(resp)
    m = _N8N_METHOD_MISMATCH.search(said)
    if m:
        got = m.group('got').upper()
        want = (m.group('want') or '').upper()
        cure = (f'Set the button\'s Method to {want}, or change the method on the n8n Webhook node.'
                if want else
                "Change the button's Method, or the method on the n8n Webhook node, so the two agree.")
        registered = f' but n8n has this path registered for {want}' if want else ' but n8n has it registered for another method'
        return f'{what} was sent as {got},{registered}. {cure} n8n said: {said}'
    if said:
        return f'{what} returned {resp.status_code}: {said}'
    return f'{what} returned {resp.status_code}'


def _webhook_transport_detail(exc, what='Webhook'):
    """A call that never got an answer: say WHICH way it failed.

    The three call sites used to carry byte-identical `f'...: {exc}'` lines, and
    a bare requests exception often str()s to something like '' or a bare URL --
    so a connect timeout, a TLS failure and a refused connection all reached the
    designer looking the same. The class name is the one word that separates
    them, and it costs nothing to keep.

    T2494: a READ timeout is not a failed delivery. The workflow has the call and may
    still finish, so "could not be delivered" invited a second press (and a second mail).
    """
    from requests.exceptions import ReadTimeout
    if isinstance(exc, ReadTimeout):
        return (f'{what} was sent, but no answer came within {_N8N_TIMEOUT} seconds. The workflow may still '
                'finish: check the result before you press again.')
    name = type(exc).__name__
    text = str(exc).strip()
    return f'{what} could not be delivered ({name}){": " + text if text else ""}'


def _webhook_failure_status(resp) -> int:
    """T1353: the status the PANEL answers when the user's webhook answered badly.

    Same rule as T1292's _bulk_failure_status, one layer out: a proven upstream 4xx
    is a refusal with a definite outcome, so it must not wear 502 -- which says "we
    do not know whether it landed" and, for a webhook, reads to the designer as
    "the panel broke" instead of "your n8n is not listening on that path". Upstream
    5xx and every transport failure stay 502, because there the uncertainty is real.

    409 rather than the upstream code, deliberately: this router's own 403 already
    means "your role may not run this action" and its 404 means "button not found"
    (useActions.js branches on both), so mirroring upstream would answer a question
    the client did not ask. 409 is already this file's idiom for "your n8n setup is
    wrong, and here is the cure" -- T1193 carved out exactly one such case (the test
    listener that is not armed); this finishes the carve-out for the rest.

    Measured: five GlitchTip issues on 2026-08-27 (webhook 404, method mismatch,
    ConnectionError), every one of them a designer's configuration, all filed as
    panel faults."""
    try:
        code = int(getattr(resp, 'status_code', 0) or 0)
    except (TypeError, ValueError):
        return 502
    return 409 if 400 <= code < 500 else 502


def _log_fire_and_forget(url, resp=None, exc=None):
    """awaitResult=false means the USER is not told -- it never meant nobody is.
    A 404 that reaches no one is how a button reports success while doing
    nothing (T1193)."""
    if exc is not None:
        log.warning('fire-and-forget webhook %s failed: %s', url, exc)
    elif resp is not None and resp.status_code >= 400:
        log.warning('fire-and-forget webhook %s -> %s', url, _webhook_error_detail(resp))
