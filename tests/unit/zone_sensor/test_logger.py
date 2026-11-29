import secrets
import io
import yaml
import builtins
from pathlib import Path

import pytest

from shared.protocol.signed_csv import verify_signed_line


# Wichtig: das Modul selbst importieren, damit monkeypatch die Modulattribute ersetzt
from zone_sensor import logger as sensor_logger
from shared.protocol.telemetry_csv import TelemetryUnsigned


SECRET = secrets.token_hex(32)  # pro Testlauf neu, kein fester Schlüssel


class SensorStub:
    def __init__(self, readings):
        self._it = iter(readings)

    def read(self):
        d = next(self._it)
        return TelemetryUnsigned(
            ts=d["ts"],
            temperature_c=d["temperature_c"],
            humidity_pct=d["humidity_pct"],
            pressure_hpa=d["pressure_hpa"],
            mode=d["mode"],
        )


def make_cfg(csv_path: Path, interval_sec=1):
    return {
        "csv_path": str(csv_path),          # absolut, damit der Test nicht von HERE.parents abhängt
        "interval_sec": interval_sec,
    }


def patch_config_open(monkeypatch, cfg_dict):
    """
    Ersetzt builtins.open so, dass das Lesen von configs/zone_sensor.yaml
    (yaml.safe_load(open(...))) die Test-Konfiguration liefert.
    """
    real_open = builtins.open

    def fake_open(path, mode="r", *args, **kwargs):
        if str(path).endswith("configs/zone_sensor.yaml") and "r" in mode:
            return io.StringIO(yaml.safe_dump(cfg_dict))
        return real_open(path, mode, *args, **kwargs)


    monkeypatch.setattr(builtins, "open", fake_open)


def read_csv_lines(path: Path):
    return path.read_text(encoding="utf-8").splitlines()


def test_logger_writes_one_valid_signed_line(monkeypatch, tmp_path):
    csv_path = tmp_path / "telemetry.csv"
    cfg = make_cfg(csv_path)

    # Konfiguration
    patch_config_open(monkeypatch, cfg)

    # Sensor: ein Messwert
    reading = {
        "ts": "2025-11-24T17:52:54.510195+00:00",
        "temperature_c": 22.5,
        "humidity_pct": 45.2,
        "pressure_hpa": 1013.2,
        "mode": "NOMINAL",
    }
    monkeypatch.setattr(sensor_logger, "BME280Reader", lambda: SensorStub([reading]))

    # Schleife nach dem ersten Durchlauf anhalten
    monkeypatch.setattr(sensor_logger.time, "sleep", lambda _sec: (_ for _ in ()).throw(KeyboardInterrupt))

    monkeypatch.setenv("SENSOR_SECRET_HEX", SECRET)

    with pytest.raises(KeyboardInterrupt):
        sensor_logger.main()


    lines = read_csv_lines(csv_path)
    assert len(lines) == 2  # Kopfzeile + 1 Zeile

    header = lines[0]
    data_line = lines[1]

    assert header == "ts,temperature_c,humidity_pct,pressure_hpa,mode,sig"

    parts = data_line.split(",")
    assert len(parts) == 6
    assert verify_signed_line(data_line, SECRET) is True

    # feste 2 Nachkommastellen (wichtig für eine stabile HMAC-Signatur)
    assert parts[1] == "22.50"
    assert parts[2] == "45.20"
    assert parts[3] == "1013.20"
    assert parts[4] == "NOMINAL"


def test_logger_appends_and_header_not_duplicated(monkeypatch, tmp_path):
    csv_path = tmp_path / "telemetry.csv"
    cfg = make_cfg(csv_path)

    patch_config_open(monkeypatch, cfg)

    readings = [
        {
            "ts": "2025-11-24T17:52:54.510195+00:00",
            "temperature_c": 22.5,
            "humidity_pct": 45.2,
            "pressure_hpa": 1013.2,
            "mode": "NOMINAL",
        },
        {
            "ts": "2025-11-24T17:52:55.510195+00:00",
            "temperature_c": 22.6,
            "humidity_pct": 45.1,
            "pressure_hpa": 1013.1,
            "mode": "NOMINAL",
        },
    ]
    monkeypatch.setattr(sensor_logger, "BME280Reader", lambda: SensorStub(readings))

    # sleep: nach dem 2. Durchlauf beenden
    call_count = {"n": 0}

    def fake_sleep(_sec):
        call_count["n"] += 1
        if call_count["n"] >= 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(sensor_logger.time, "sleep", fake_sleep)

    monkeypatch.setenv("SENSOR_SECRET_HEX", SECRET)

    with pytest.raises(KeyboardInterrupt):
        sensor_logger.main()


    lines = read_csv_lines(csv_path)
    assert lines[0] == "ts,temperature_c,humidity_pct,pressure_hpa,mode,sig"
    assert len(lines) == 3  # Kopfzeile + 2 Zeilen

    assert verify_signed_line(lines[1], SECRET) is True
    assert verify_signed_line(lines[2], SECRET) is True


def test_write_header_if_needed_does_not_overwrite_existing(monkeypatch, tmp_path):
    csv_path = tmp_path / "telemetry.csv"
    csv_path.write_text("ts,temperature_c,humidity_pct,pressure_hpa,mode,sig\nX\n", encoding="utf-8")

    sensor_logger.write_header_if_needed(csv_path)

    # Datei darf nicht durch eine reine Kopfzeile überschrieben werden
    lines = read_csv_lines(csv_path)
    assert lines[0] == "ts,temperature_c,humidity_pct,pressure_hpa,mode,sig"
    assert lines[1] == "X"
