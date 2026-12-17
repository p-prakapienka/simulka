# Simulka: runs AI calls in the background so the game never freezes.
# Results are handed back to the game's own thread through poll().
# Python 3.7 compatible (The Sims 4's Python).
import threading
import time

from simulka import core

try:
    import queue
except ImportError:  # pragma: no cover
    queue = None

_results = queue.Queue() if queue else None
_pending = [0]
_count_lock = threading.Lock()
THREADS_WORK = [True]


def submit(job, callback):
    """Run job() in the background; callback(result) runs later on the game thread."""
    def run():
        try:
            result = job()
        except Exception as e:
            core.log_error("background job failed: %r" % (e,))
            result = {"ok": False, "error": "Something went wrong (%s). See SimulkaData/errors.log" % e}
        _results.put((callback, result))

    with _count_lock:
        _pending[0] += 1
    if THREADS_WORK[0]:
        try:
            t = threading.Thread(target=run, name="Simulka")
            t.daemon = True
            t.start()
            return
        except Exception as e:
            THREADS_WORK[0] = False
            core.log_error("background threads unavailable, the game will pause while waiting: %r" % (e,))
    run()  # fallback: blocks the game until the AI answers


def has_pending():
    return _pending[0] > 0


def poll():
    """Call from the game thread. Delivers finished results."""
    delivered = 0
    while True:
        try:
            callback, result = _results.get_nowait()
        except Exception:
            break
        with _count_lock:
            _pending[0] = max(0, _pending[0] - 1)
        delivered += 1
        try:
            callback(result)
        except Exception as e:
            core.log_error("showing result failed: %r" % (e,))
    return delivered


def wait_all(timeout=10):
    """Tests only: wait for background jobs and deliver them."""
    end = time.time() + timeout
    while has_pending() and time.time() < end:
        poll()
        time.sleep(0.02)
    poll()
