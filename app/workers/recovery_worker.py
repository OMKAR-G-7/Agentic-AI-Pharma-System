import logging
from threading import Event, Lock, Thread
from time import time

from app.config import RECOVERY_INTERVAL
from app.agents.autonomous_recovery_agent import autonomous_recovery_agent


_stop = Event()
_lock = Lock()
_thread = None
_last_heartbeat = None
_last_success = None
logger = logging.getLogger(__name__)


def _loop():
    global _last_heartbeat, _last_success
    while not _stop.is_set():
        _last_heartbeat = time()
        try:
            autonomous_recovery_agent.run_cycle()
            _last_success = time()
        except Exception as error:
            logger.warning("Recovery cycle failed (%s)", type(error).__name__)
        _stop.wait(RECOVERY_INTERVAL)


def start_recovery_worker():
    global _thread
    with _lock:
        if _thread and _thread.is_alive():
            return
        _stop.clear()
        _thread = Thread(target=_loop, name="pharmagent-recovery-worker", daemon=True)
        _thread.start()


def stop_recovery_worker():
    with _lock:
        _stop.set()
        if _thread:
            _thread.join(timeout=20)


def recovery_worker_health():
    return {
        "running": bool(_thread and _thread.is_alive()),
        "last_heartbeat": _last_heartbeat,
        "last_success": _last_success,
    }
