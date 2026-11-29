import pytest

from zone_sensor.sensors import bme280
from shared.protocol.telemetry_csv import TelemetryUnsigned



def test_bme280_reader_sim_returns_expected_schema(monkeypatch):
    # Simulationsmodus erzwingen (ohne Hardware)
    monkeypatch.setattr(bme280, "_HW", False)

    r = bme280.BME280Reader()
    d = r.read()

    assert isinstance(d, TelemetryUnsigned)

    # Schlüssel
    for k in ["ts", "temperature_c", "humidity_pct", "pressure_hpa", "mode"]:
        assert hasattr(d, k)


    # Typen
    assert isinstance(d.ts, str)
    assert d.ts  # keine leere Zeichenkette

    assert isinstance(d.temperature_c, float)
    assert isinstance(d.humidity_pct, float)
    assert isinstance(d.pressure_hpa, float)

    # Modus
    assert d.mode == "sim"


def test_bme280_reader_values_are_rounded_to_two_decimals(monkeypatch):
    monkeypatch.setattr(bme280, "_HW", False)

    r = bme280.BME280Reader()
    d = r.read()

    # Prüft, dass die Werte auf 2 Nachkommastellen gerundet sind.
    # Es geht nicht um die Genauigkeit des Sensors, sondern um ein stabiles Format.
    assert d.temperature_c == pytest.approx(round(d.temperature_c, 2))
    assert d.humidity_pct == pytest.approx(round(d.humidity_pct, 2))
    assert d.pressure_hpa == pytest.approx(round(d.pressure_hpa, 2))
