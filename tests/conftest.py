"""
Gemeinsame Einstellungen für alle Tests.

Die Tests schreiben nie in das echte data/ oder logs/ des Projekts: Vor dem
ersten Import der Projektmodule werden WAREHOUSE_DATA_DIR und
WAREHOUSE_LOG_DIR auf einen temporären Ordner gesetzt. Projektmodule
(control_center.config.paths) und alle gestarteten Prozesse (z. B. der
MQTT-Subscriber) übernehmen diese Umgebung.

Damit stören laufende Leitstand-Prozesse die Tests nicht, und ein Testlauf
verändert keine echten Messdaten.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

_SESSION_DIR = Path(tempfile.mkdtemp(prefix="warehouse-tests-"))
os.environ["WAREHOUSE_DATA_DIR"] = str(_SESSION_DIR / "data")
os.environ["WAREHOUSE_LOG_DIR"] = str(_SESSION_DIR / "logs")


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_SESSION_DIR, ignore_errors=True)
