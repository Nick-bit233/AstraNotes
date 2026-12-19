"""Progress and cancellation scoped to one interactive turn, never to a draft task."""

from contextvars import ContextVar
import subprocess
import time
import uuid


current = ContextVar('interactive_turn', default=None)


class Cancelled(Exception):
    pass


class Turn:
    def __init__(self, lock, gate, prompt, at):
        self.lock, self.gate = lock, gate
        self.id = uuid.uuid4().hex
        self.prompt, self.at = prompt, at
        self.start = time.monotonic()
        self.steps = []
        self.chars = 0
        self.status = 'running'
        self.event = self.error = self.process = None

    def snapshot(self):
        with self.lock:
            return dict(id=self.id, status=self.status, elapsed=round(time.monotonic()-self.start, 1),
                        prompt=self.prompt, at=self.at, steps=self.steps.copy(), chars=self.chars,
                        event=self.event, error=self.error)

    def finish(self, status, *, event=None, error=None):
        with self.lock:
            if self.status != 'running':
                return
            self.status, self.event, self.error = status, event, error
            self.gate.release()
            if status == 'cancelled' and self.process is not None:
                try:
                    self.process.kill()
                except OSError:
                    pass  # Already exited. Late results still cannot reach commit.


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
