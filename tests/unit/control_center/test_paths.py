"""
Daten- und Log-Pfade: über Umgebungsvariablen umlenkbar, sonst im Projekt.

Belegt auch, dass Tests nie in das echte data/ oder logs/ schreiben.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from control_center.config import paths
from control_center.security.security_manager import SecurityManager

ROOT = Path(__file__).resolve().parents[3]


def _paths_in_subprocess(env_update: dict[str, str | None]) -> dict[str, str]:
    env = os.environ.copy()
    for key, value in env_update.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    code = (
        "from control_center.config import paths as p;"
        "print(p.DATA_DIR); print(p.PROC_PATH); print(p.QUAR_PATH); print(p.LOG_DIR)"
    )
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                         text=True, check=True).stdout.split("\n")
    return dict(zip(["data", "proc", "quar", "logs"], out))


def test_tests_never_use_real_project_dirs():
    assert ROOT / "data" not in [paths.DATA_DIR, *paths.DATA_DIR.parents]
    assert not paths.PROC_PATH.is_relative_to(ROOT / "data")
    assert not paths.LOG_DIR.is_relative_to(ROOT / "logs")


def test_default_is_project_folder():
    p = _paths_in_subprocess({"WAREHOUSE_DATA_DIR": None, "WAREHOUSE_LOG_DIR": None})
    assert p["data"] == str(ROOT / "data")
    assert p["proc"] == str(ROOT / "data" / "processed" / "telemetry.csv")
    assert p["quar"] == str(ROOT / "data" / "quarantine" / "telemetry.csv")
    assert p["logs"] == str(ROOT / "logs")


def test_env_overrides_data_and_log_dir(tmp_path):
    p = _paths_in_subprocess({
        "WAREHOUSE_DATA_DIR": str(tmp_path / "d"),
        "WAREHOUSE_LOG_DIR": str(tmp_path / "l"),
    })
    assert p["proc"] == str(tmp_path / "d" / "processed" / "telemetry.csv")
    assert p["logs"] == str(tmp_path / "l")
    assert (tmp_path / "d").is_dir()  # Datenordner wird angelegt


def test_quarantine_path_is_absolute():
    # früher relativ zum Arbeitsverzeichnis ("data/quarantine/...")
    assert paths.QUAR_PATH.is_absolute()
    assert paths.QUAR_PATH.parent.parent == paths.DATA_DIR


def test_log_path_relative_and_absolute(tmp_path):
    assert paths.log_path("security.log") == paths.LOG_DIR / "security.log"
    absolute = tmp_path / "x.log"
    assert paths.log_path(str(absolute)) == absolute


def test_security_manager_writes_policy_logs_into_log_dir():
    policy = ROOT / "configs" / "security_policy.yaml"
    with SecurityManager(str(policy)) as secman:
        assert Path(secman.security_log_path) == paths.LOG_DIR / "security.log"
        assert Path(secman.audit_log_path) == paths.LOG_DIR / "security_audit.jsonl"
