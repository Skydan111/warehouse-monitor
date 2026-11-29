"""Beispieldateien in examples/: mit dem Demo-Schlüssel prüfbar (siehe examples/README.md)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from control_center.config import paths
from shared.protocol.signed_csv import verify_signed_line

ROOT = Path(__file__).resolve().parents[3]
DEMO_KEY = "00" * 31 + "01"


def _data_lines(name: str) -> list[str]:
    lines = (ROOT / "examples" / name).read_text(encoding="utf-8").splitlines()
    return [l for l in lines if l.strip() and not l.lower().startswith("ts,")]


def _count(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for l in path.read_text(encoding="utf-8").splitlines()
               if l.strip() and not l.lower().startswith("ts,"))


def test_good_examples_verify_with_demo_key_only():
    for line in _data_lines("telemetry_good.csv"):
        assert verify_signed_line(line, DEMO_KEY)
        assert not verify_signed_line(line, "ab" * 32)


def test_bad_signature_example_fails():
    for line in _data_lines("telemetry_bad_sig.csv"):
        assert not verify_signed_line(line, DEMO_KEY)


def test_documented_receiver_calls(tmp_path):
    """Die Befehle aus examples/README.md, mit Ausgabe in den Test-Datenordner."""
    env = os.environ.copy()
    env["SENSOR_SECRET_HEX"] = DEMO_KEY
    proc0, rej0 = _count(paths.PROC_PATH), _count(paths.REJ_PATH)

    def run(name):
        subprocess.run([sys.executable, "-m", "control_center.receiver", "--file", f"examples/{name}"],
                       cwd=str(ROOT), env=env, check=True, capture_output=True, text=True)

    run("telemetry_good.csv")
    assert _count(paths.PROC_PATH) == proc0 + 2
    run("telemetry_bad_sig.csv")
    assert _count(paths.PROC_PATH) == proc0 + 2
    assert _count(paths.REJ_PATH) == rej0 + 1
