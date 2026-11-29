"""
Angriffsskript der Live-Demo (scripts/demo_attack.py) gegen den echten Subscriber.

Belegt, was in der Präsentation gezeigt wird:
 - Wiederholung einer echten Messung: einmal angenommen, dann DROP_DUPLICATE,
 - manipulierte Temperatur mit alter Signatur: REJECT_BAD_SIG, nicht in processed,
 - fünf Manipulationen hintereinander: Lockout, danach landet auch eine echte
   Messung in der Quarantäne,
 - das Skript benutzt den Geräteschlüssel nicht.
"""
from __future__ import annotations

import importlib.util
import os
import secrets
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

import mqtt_test_broker

from control_center.config import paths
from shared.protocol.signed_csv import format_signed_line
from shared.protocol.telemetry_csv import TelemetryUnsigned

ROOT = Path(__file__).resolve().parents[3]
ZONE = "ZONE-01"


def _load_script():
    spec = importlib.util.spec_from_file_location("demo_attack", ROOT / "scripts" / "demo_attack.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


demo_attack = _load_script()


def _count(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for l in path.read_text(encoding="utf-8").splitlines()
               if l.strip() and not l.lower().startswith("ts,"))


def _wait(predicate, timeout_s: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return predicate()


def _write_real_measurement(path: Path, secret_hex: str, temp: float) -> None:
    unsigned = TelemetryUnsigned(
        ts=datetime.now(timezone.utc).isoformat(),
        temperature_c=temp, humidity_pct=50.0, pressure_hpa=980.0, mode="hardware",
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(format_signed_line(unsigned, secret_hex) + "\n")


@pytest.fixture
def leitstand(mqtt_broker, monkeypatch, tmp_path):
    secret_hex = secrets.token_hex(32)
    env = mqtt_test_broker.subscriber_env(mqtt_broker, secret_hex, ZONE)
    log = tmp_path / "subscriber.log"
    with log.open("w") as out:
        sub = subprocess.Popen(
            ["python", "-u", "control_center/src/control_center/mqtt_subscriber.py"],
            cwd=str(ROOT), env=env, stdout=out, stderr=subprocess.STDOUT, text=True,
        )
    assert _wait(lambda: "Subscribing" in log.read_text(), 10), log.read_text()

    # Angreifer: Zugangsdaten von zone-01 (z. B. mitgelesen), Schlüssel liegt nur
    # versehentlich in der Umgebung und muss vom Skript entfernt werden.
    monkeypatch.setenv("MQTT_USERNAME", mqtt_broker.zone.username)
    monkeypatch.setenv("MQTT_PASSWORD", mqtt_broker.zone.password)
    monkeypatch.setenv("MQTT_BROKER_HOST", mqtt_broker.host)
    monkeypatch.setenv("MQTT_BROKER_PORT", str(mqtt_broker.port))
    monkeypatch.setenv("SENSOR_SECRET_HEX", secret_hex)

    try:
        yield secret_hex, log, tmp_path / "telemetry.csv"
    finally:
        sub.terminate()
        try:
            sub.wait(timeout=5)
        except subprocess.TimeoutExpired:
            sub.kill()


def test_replay_tamper_and_lockout(leitstand):
    secret_hex, log, telemetry = leitstand
    proc0, rej0, quar0 = (_count(paths.PROC_PATH), _count(paths.REJ_PATH), _count(paths.QUAR_PATH))

    # 1) Echte Messung zweimal senden: einmal angenommen, dann Duplikat
    _write_real_measurement(telemetry, secret_hex, 17.0)
    assert demo_attack.main(["--mode", "replay", "--count", "2", "--file", str(telemetry), "--pause", "0.2"]) == 0
    assert "SENSOR_SECRET_HEX" not in os.environ  # Skript arbeitet ohne Schlüssel
    assert _wait(lambda: "DROP_DUPLICATE" in log.read_text())
    assert _count(paths.PROC_PATH) == proc0 + 1

    # 2) Temperatur gefälscht (Alarm verschleiern), Signatur alt → abgelehnt
    assert demo_attack.main(["--file", str(telemetry), "--temperature", "5.0"]) == 0
    assert _wait(lambda: "REJECT_BAD_SIG" in log.read_text())
    assert _count(paths.PROC_PATH) == proc0 + 1
    assert _wait(lambda: _count(paths.REJ_PATH) == rej0 + 1)
    assert ",5.00," in paths.REJ_PATH.read_text(encoding="utf-8").splitlines()[-1]

    # 3) Fünf Manipulationen hintereinander → Lockout
    assert demo_attack.main(["--count", "5", "--file", str(telemetry), "--pause", "0.1"]) == 0
    assert _wait(lambda: log.read_text().count("REJECT_BAD_SIG") >= 5)

    # 4) Während des Lockouts: neue echte Messung → Quarantäne statt processed
    _write_real_measurement(telemetry, secret_hex, 17.1)
    assert demo_attack.main(["--mode", "replay", "--file", str(telemetry)]) == 0
    assert _wait(lambda: _count(paths.QUAR_PATH) == quar0 + 1), log.read_text()
    assert _count(paths.PROC_PATH) == proc0 + 1


def test_tamper_keeps_signature_and_changes_only_temperature():
    line = "2026-11-29T11:29:00.073081+00:00,16.99,69.50,972.46,hardware," + "a" * 64
    fake = demo_attack.tamper(line, 5.0)
    assert fake == "2026-11-29T11:29:00.073081+00:00,5.00,69.50,972.46,hardware," + "a" * 64


def test_last_signed_line_skips_header(tmp_path):
    f = tmp_path / "t.csv"
    f.write_text("ts,temperature_c,humidity_pct,pressure_hpa,mode,sig\nA\nB\n", encoding="utf-8")
    assert demo_attack.last_signed_line(f) == "B"
