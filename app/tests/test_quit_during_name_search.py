"""
Uscire dall'app mentre una ricerca di "Cerca nomi" è ancora in corso (Wikipedia lenta) non
deve far abortire il processo ("QThread: Destroyed while thread is still running").
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]

_SCRIPT = """
import sys, time
sys.path.insert(0, {app!r})
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
app = QApplication([])
from core.name_search import start_call
start_call(lambda: time.sleep(3), lambda r: None, lambda m: None)
QTimer.singleShot(200, app.quit)
import main
main._exit_after_loop(app.exec())
"""


def test_quit_with_name_search_running_exits_cleanly():
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    proc = subprocess.run([sys.executable, "-c", _SCRIPT.format(app=str(APP))],
                          env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "Destroyed while thread" not in proc.stderr
