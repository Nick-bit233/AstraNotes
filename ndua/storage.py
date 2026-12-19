"""Atomic local JSON snapshots shared by the worker, UI polling and project endpoints."""

import json
import threading
import time
import uuid


_io = threading.Lock()


def _access(fn):
    # Windows rename/replace may briefly overlap another process opening a file.
    for delay in (0.01, 0.025, 0.05, 0.1, 0.2):
        try:
            with _io:
                return fn()
        except OSError as exc:
            if not isinstance(exc, PermissionError) and getattr(exc, 'winerror', 0) not in (5, 32, 33):
                raise
            time.sleep(delay)
    with _io:
        return fn()


def required(p):
    return json.loads(_access(lambda: p.read_text(encoding='utf8')))


def read(p, default=None):
    try:
        return required(p)
    except FileNotFoundError:
        return default


def write(p, value):
    tmp = p.with_name(p.name + '.' + uuid.uuid4().hex + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')
    _access(lambda: tmp.replace(p))
