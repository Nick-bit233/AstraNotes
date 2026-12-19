"""Isolate blocking HTTP I/O so Stop can close this turn's connection immediately."""

import json
import subprocess
import sys

import requests


def post(url, **kwargs):
    from . import turns
    if not turns.current.get():
        return requests.post(url, **kwargs)
    # Keep the credentials and prompt out of the command line and filesystem.
    data = json.dumps([url, kwargs]).encode()
    proc = turns.run(
        [sys.executable, '-B', __file__], input=data, capture_output=True,
        timeout=sum(kwargs['timeout']) + 5,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if proc.returncode:
        raise requests.ConnectionError()
    status, _, body = proc.stdout.partition(b'\n')
    res = requests.Response()
    res.status_code = int(status)
    res._content = body
    return res


if __name__ == '__main__':
    url, options = json.load(sys.stdin.buffer)
    options['timeout'] = tuple(options['timeout'])
    try:
        response = requests.post(url, **options)
    except requests.RequestException:
        sys.exit(1)
    sys.stdout.buffer.write(str(response.status_code).encode() + b'\n' + response.content)
