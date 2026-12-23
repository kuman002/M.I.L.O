"""Start and close the real MILO window once, without touching devices, network or user data.

    python tests/startup_cycle.py            exit code 0 means a clean start and stop

Everything is written to a temporary folder. Microphone, speech, Whisper, the PIN dialog and
network connections are replaced; the window, database, dashboards and app discovery are real.
"""

import base64
import os
import socket
import sys
import tempfile
from unittest.mock import MagicMock

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")


def _no_network(self, address):
    raise OSError(f"network blocked in startup check: {address}")


def main() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    # A throwaway key stops DataVault from creating assets/.vault_key in the project.
    os.environ["VAULT_MASTER_KEY"] = base64.urlsafe_b64encode(os.urandom(32)).decode()
    socket.socket.connect = _no_network
    sys.path.insert(0, SRC)

    import main as milo
    import gui.main_window as window_module
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QApplication

    recognizer = MagicMock()
    recognizer.is_available.return_value = False
    window_module.VoiceRecognizer = lambda *args, **kwargs: recognizer
    window_module.TextToSpeech = MagicMock
    window_module.MainWindow._ensure_pin = lambda self: True
    window_module.MainWindow.prompt_voice_enrollment_if_needed = lambda self: None

    seen = {}
    real_exec = QApplication.exec_

    def close_window():
        window = next(w for w in QApplication.topLevelWidgets() if isinstance(w, window_module.MainWindow))
        seen["visible"] = window.isVisible()
        seen["closed"] = window.close()
        seen["timer_stopped"] = not window.refresh_timer.isActive()
        QApplication.quit()

    def exec_then_close(*_args):
        QTimer.singleShot(200, close_window)
        return real_exec()

    QApplication.exec_ = exec_then_close

    home = os.getcwd()
    with tempfile.TemporaryDirectory() as workdir:
        os.chdir(workdir)  # data/ is relative to the working directory
        try:
            milo.main()
        except SystemExit as stop:
            assert not stop.code, f"exit code {stop.code}"
        finally:
            os.chdir(home)

    assert seen == {"visible": True, "closed": True, "timer_stopped": True}, seen
    print("startup cycle OK")


if __name__ == "__main__":
    main()
