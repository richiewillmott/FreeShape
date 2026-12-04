"""Fillets and chamfers that might get stuck, worked out in a separate process that can be stopped.

OpenCascade's fillet code sometimes never returns (edges where curved faces almost touch, say). It holds Python's lock
while it runs, so a thread can't watch it: the window would freeze for good. Simple blends (straight and round edges
between flat and round faces) are done in this process as ever; the rest are sent to a helper process, started at the
first one and kept, and given up after LIMIT seconds. If the helper can't be started they are done here, as before.
"""
import os
import sys
import threading
import time

LIMIT = float(os.environ.get("FREESHAPE_BLEND_LIMIT") or 20.0)
START_LIMIT = 30.0

_lock = threading.Lock()
_proc = None
_conn = None
_unavailable = False
in_worker = False


class Stuck(Exception):
    """The blend was given up after the time limit."""


class Failed(Exception):
    """The helper ended unexpectedly while working (OpenCascade crashed)."""


# ------------------------------------------------------------------ this side: asking
def _start():
    global _proc, _conn, _unavailable
    import subprocess
    from multiprocessing.connection import Client, arbitrary_address
    family = "AF_PIPE" if sys.platform == "win32" else "AF_UNIX"
    key = os.urandom(24).hex()
    try:
        address = arbitrary_address(family)
        env = dict(os.environ, FREESHAPE_BLEND_KEY=key, FREESHAPE_BLEND_LIMIT=str(LIMIT))
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--blend-worker", address]
        else:
            cmd = [sys.executable, "-m", "freeshape.blend_worker", address]
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            env["PYTHONPATH"] = os.pathsep.join(p for p in (root, env.get("PYTHONPATH")) if p)
        kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        _proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, **kw)
        end = time.monotonic() + START_LIMIT
        while True:
            try:
                _conn = Client(address, family, authkey=key.encode())
                return True
            except (FileNotFoundError, ConnectionRefusedError):
                if _proc.poll() is not None or time.monotonic() > end:
                    raise OSError("the blend helper didn't start")
                time.sleep(0.02)
    except Exception:
        stop()
        _unavailable = True
        return False


def stop():
    """End the helper (it starts again when next needed)."""
    global _proc, _conn
    if _conn is not None:
        try:
            _conn.close()
        except OSError:
            pass
    if _proc is not None:
        try:
            _proc.kill()
            _proc.wait(5)
        except Exception:
            pass
    _proc = _conn = None


def ask(kind, brep, calls, limit=None):
    """The blended shape as brep bytes, or None if OpenCascade couldn't. Raises Stuck / Failed; OSError if there is
    no helper to ask."""
    limit = LIMIT if limit is None else limit
    with _lock:
        if _unavailable or (_conn is None and not _start()):
            raise OSError("no blend helper")
        try:
            _conn.send((kind, brep, calls))
            if not _conn.poll(limit):
                stop()
                raise Stuck()
            return _conn.recv()
        except (EOFError, OSError) as e:
            stop()
            raise Failed() from e
        except BaseException:
            stop()
            raise


# ------------------------------------------------------------------ the helper
def serve(address):
    """The helper's main loop: one blend at a time, until FreeShape closes the connection."""
    global in_worker
    in_worker = True
    import faulthandler
    from multiprocessing.connection import Listener
    from freeshape import kernel as K
    family = "AF_PIPE" if sys.platform == "win32" else "AF_UNIX"
    quiet = open(os.devnull, "w")
    with Listener(address, family, authkey=os.environ["FREESHAPE_BLEND_KEY"].encode()) as ls:
        conn = ls.accept()
        while True:
            try:
                kind, brep, calls = conn.recv()
            except (EOFError, OSError):
                return
            # should FreeShape itself be ended meanwhile, don't stay behind stuck (works even with Python's lock held)
            faulthandler.dump_traceback_later(LIMIT + 10, exit=True, file=quiet)
            try:
                out = K._blend_calls(kind, K._blend_unpack(brep), calls)
                reply = None if out is None else K._blend_pack(out)
            except Exception:
                reply = None
            faulthandler.cancel_dump_traceback_later()
            conn.send(reply)


if __name__ == "__main__":
    # (as the module the kernel imports, not as __main__, so that in_worker is the one it sees)
    from freeshape import blend_worker
    blend_worker.serve(sys.argv[1])
