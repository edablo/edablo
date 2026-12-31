# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/app_template_job.py -- T2593 E5: work on a tenant's templates in the background.
#
# A rich template takes minutes to install, longer than a request may last. The request
# only starts a thread; the window asks for the state every second.
#
# ONE FILE LOCK per tenant answers "is anybody working?". It is a flock (as in
# interface_lock.py): it holds across threads, workers and the two serving trees, and the
# kernel drops it when the process dies. So "the state file says in progress, and nobody
# holds the lock" means exactly one thing: the process was killed. Whoever asks next (the
# open window, the gallery, the next apply) starts the undo.
import contextvars
import fcntl
import os
import threading
import time

from . import app_template_apply as applier
from .observability.swallow import swallow
from .tenant_paths import tenant_data_root


class TenantLock:
    """The lock of one tenant's templates; every object is one attempt to hold it."""

    def __init__(self, tenant_id):
        root = tenant_data_root(tenant_id)
        os.makedirs(root, exist_ok=True)
        self._path = os.path.join(root, '.app_templates.lock')
        self._fd = None

    def acquire(self, wait=0.0):
        """True = held. `wait` = seconds to try; None = until it is free."""
        fd = os.open(self._path, os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o600)
        end = None if wait is None else time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._fd = fd
                return True
            except BlockingIOError:
                if end is not None and time.monotonic() >= end:
                    os.close(fd)
                    return False
            time.sleep(0.05)

    def release(self):
        fd, self._fd = self._fd, None
        if fd is not None:
            os.close(fd)            # closing the only descriptor drops the lock

    def __enter__(self):
        self.acquire(None)
        return self

    def __exit__(self, *_exc):
        self.release()


# A question about the state holds the lock for a blink; a start waits that long.
START_WAIT = 1.0


def _remember(tenant_id, job, result):
    """How the last job ended, for the window that asks after it is over."""
    state = applier.load_state(tenant_id)
    state['last'] = {'jobId': job, 'at': int(time.time()), **result}
    applier.save_state(tenant_id, state)


def failure(e):
    if isinstance(e, applier.ApplyFailed):
        return {'ok': False, 'error': 'template_apply_failed', 'message': str(e), 'step': e.step,
                'rolledBack': e.rolled_back, 'leftovers': e.leftovers}
    return {'ok': False, 'error': 'template_job_failed', 'message': str(e) or type(e).__name__,
            'rolledBack': None, 'leftovers': []}


def refused(e):
    """An answer, not a fault (T2745): no free roles, for example. Nothing was left behind, and
    the window tells the person what to do. Everything else is reported."""
    return isinstance(e, applier.ApplyFailed) and e.status < 500 and e.rolled_back and not e.leftovers


def start(tenant_id, lock, job, work):
    """Run work() -> result dict in a thread that owns `lock`, and remember its end.
    A daemon thread: a restart of the service must not wait minutes for it; the undo of
    a killed apply is what the journal is for."""
    def run():
        try:
            try:
                result = {'ok': True, **work()}
            except Exception as e:      # noqa: BLE001 -- told to the window, with its own words
                if not refused(e):
                    swallow('app_template_job.run', job=job)
                result = failure(e)
            _remember(tenant_id, job, result)
        finally:
            lock.release()
    ctx = contextvars.copy_context()
    threading.Thread(target=lambda: ctx.run(run), daemon=True, name=f'template-{job}').start()


def status(tenant_id, make_ops):
    """{running, progress, last}. Starts the undo of an apply whose process was killed."""
    lock = TenantLock(tenant_id)
    if not lock.acquire():
        doc = applier.load_state(tenant_id)
        live = doc.get('inProgress') or doc.get('moving') or {}
        return {'running': True, 'jobId': live.get('job'), 'progress': live.get('progress'),
                'last': doc.get('last')}
    handed_over = False
    try:
        doc = applier.load_state(tenant_id)
        dead = doc.get('inProgress')
        # an undo that could not finish is not repeated by every question; the next apply tries again
        if not dead or dead.get('leftovers'):
            return {'running': False, 'last': doc.get('last')}

        def undo():
            applier.recover(tenant_id, make_ops())
            return failure(applier.ApplyFailed(
                'The server was restarted while the template was being added.', step='interrupted'))
        dead['progress'] = {'step': 'undo', 'done': 0, 'total': 0}
        applier.save_state(tenant_id, doc)
        start(tenant_id, lock, dead.get('job'), undo)
        handed_over = True
        return {'running': True, 'jobId': dead.get('job'), 'progress': dead['progress'], 'last': None}
    finally:
        if not handed_over:
            lock.release()
