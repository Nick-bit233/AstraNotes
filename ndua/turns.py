"""Cancellation scoped to an interactive turn or one model call in a draft."""

from contextlib import contextmanager
from contextvars import ContextVar
import subprocess
import threading
import time
import uuid


current = ContextVar('interactive_turn', default=None)
draft = ContextVar('draft_control', default=None)


class Cancelled(Exception):
    pass


class Turn:
    def __init__(self, lock, gate, prompt, at=None, selection=None):
        self.lock, self.gate = lock, gate
        self.id = uuid.uuid4().hex
        self.prompt, self.at, self.selection = prompt, at, selection
        self.start = time.monotonic()
        self.steps = []
        self.chars = 0
        self.status = 'running'
        self.event = self.error = self.process = None

    def snapshot(self):
        with self.lock:
            status = dict(id=self.id, status=self.status, elapsed=round(time.monotonic()-self.start, 1),
                          prompt=self.prompt, steps=self.steps.copy(), chars=self.chars,
                          event=self.event, error=self.error)
            if self.at is not None:
                status['at'] = self.at
            if self.selection:
                status['selection'] = self.selection
            return status

    def finish(self, status, *, event=None, error=None):
        with self.lock:
            if self.status != 'running':
                return
            self.status, self.event, self.error = status, event, error
            if self.gate is not None:
                self.gate.release()
            if status == 'cancelled' and self.process is not None:
                try:
                    self.process.kill()
                except OSError:
                    pass  # Already exited. Late results still cannot reach commit.


class DraftControl(threading.Event):
    """Pause between steps, or interrupt only the exact in-flight model request."""

    def __init__(self):
        super().__init__()
        self.lock = threading.RLock()
        self.call = None
        self.step = None

    def interrupt(self, step):
        with self.lock:
            if self.call is None or self.step != step:
                return False
            self.set()
            self.call.finish('cancelled')
            return True

    def progress(self, step):
        with self.lock:
            if self.call is None or self.step != step or self.call.status != 'running':
                return None
            return self.call.steps[-1]['label'] if self.call.steps else '等待模型回复'


@contextmanager
def draft_request(step):
    control = draft.get()
    if control is None:
        yield
        return
    with control.lock:
        if control.is_set():
            raise Cancelled()
        call = control.call = Turn(control.lock, None, '', 0)
        control.step = step
    token = current.set(call)
    try:
        yield
    finally:
        current.reset(token)
        with control.lock:
            control.call = control.step = None
            if call.status == 'cancelled':
                raise Cancelled()


def check():
    job = current.get()
    if job and job.status == 'cancelled':
        raise Cancelled()


def report(label):
    job = current.get()
    if not job:
        return
    with job.lock:
        check()
        if not job.steps or job.steps[-1]['label'] != label:
            job.steps.append(dict(label=label, at=round(time.monotonic()-job.start, 1)))
            job.steps = job.steps[-40:]


def track(proc):
    job = current.get()
    if job:
        with job.lock:
            if job.status == 'cancelled' and proc is not None:
                proc.kill()
                raise Cancelled()
            job.process = proc


def run(args, *, timeout, capture_output, input=None, **kwargs):
    """Like subprocess.run for the binary pipes used by interactive local tools."""
    if not current.get():
        return subprocess.run(args, input=input, capture_output=capture_output, timeout=timeout, **kwargs)
    check()
    if input is not None:
        kwargs['stdin'] = subprocess.PIPE
    if capture_output:
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with subprocess.Popen(args, **kwargs) as proc:
        try:
            track(proc)
            out, err = proc.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        finally:
            track(None)
        check()
        return subprocess.CompletedProcess(args, proc.returncode, out, err)
