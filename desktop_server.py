"""Private loopback server for the Windows host, with no fixed port or GUI imports."""

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import app
from ndua import studio
from werkzeug.serving import make_server


def run(parent, ready):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x100000, False, parent)
    if not handle:
        raise OSError('Desktop host has already exited')
    app.app.config['NATIVE_PREVIEW'] = True
    app.prepare()
    with make_server('127.0.0.1', 0, app.app, threaded=True) as server:
        port = ready.with_suffix('.tmp')
        port.write_text(str(server.server_port), encoding='ascii')
        port.replace(ready)
        server.timeout = 1
        while True:
            server.handle_request()
            if kernel.WaitForSingleObject(handle, 0) == 0:
                with studio.state_lock:
                    if not (any(thread.is_alive() for thread, _ in studio.workers.values()) or
                            any(lock.locked() for lock in studio.turn_locks.values())):
                        break
    kernel.CloseHandle(handle)


if __name__ == '__main__':
    os.chdir(ROOT)
    run(int(sys.argv[1]), Path(sys.argv[2]))
