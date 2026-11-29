"""prompt_builder: Prompt im Format C des Trainingsdatensatzes.

Alle Zahlen im Prompt berechnet der Code; das Modell formuliert nur.
Deshalb wird der Prompt hier exakt geprüft.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from dashboard.backend.models import TelemetryPacket
from dashboard.backend.services.prompt_builder import build_prompt, select_window

UTC = timezone.utc


def series(end: datetime, temps: list[float], hum: float | list[float] = 50.0) -> list[TelemetryPacket]:
    hums = hum if isinstance(hum, list) else [hum] * len(temps)
    n = len(temps)
    return [
        TelemetryPacket(ts=end - timedelta(minutes=n - 1 - i), temperature_c=t, humidity_pct=h,
                        pressure_hpa=980.0, mode="NOMINAL", sig="0" * 64)
        for i, (t, h) in enumerate(zip(temps, hums))
    ]


# Mittwoch, 25.11.2026, 10:00 UTC = 11:00 Uhr in Berlin
WEDNESDAY_11 = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)


def test_full_prompt_with_temperature_exceedance():
    temps = [6.0] * 20 + [9.0 + i * 0.1 for i in range(10)]
    expected = (
        "Analysiere die Telemetriedaten und erstelle einen Bericht für den Lageroperator.\n"
        "\n"
        "Parameter: Temperatur + Luftfeuchtigkeit\n"
        "Schwellenwert Temperatur: min 2,0°C / max 8,0°C\n"
        "Schwellenwert Luftfeuchtigkeit: min 30,0% / max 70,0%\n"
        "Aktueller Wert Temperatur: 9,9°C | Überschreitung: +1,9°C, Andauer: 9 Minuten\n"
        "Aktueller Wert Luftfeuchtigkeit: 50,0% | Status: im Sollbereich\n"
        "Analysezeitraum: letzte 30 Minuten (30 Messpunkte)\n"
        "Durchschnitt Temperatur: 7,2°C | Minimum: 6,0°C | Maximum: 9,9°C\n"
        "Durchschnitt Luftfeuchtigkeit: 50,0% | Minimum: 50,0% | Maximum: 50,0%\n"
        "Beginn der Anomalie: 10:51:00\n"
        "Kontext: Werktag, aktiver Betriebszeitraum"
    )
    assert build_prompt(series(WEDNESDAY_11, temps)) == expected


def test_all_in_range_has_no_anomaly_line():
    prompt = build_prompt(series(WEDNESDAY_11, [5.0] * 15))
    assert "Status: im Sollbereich" in prompt
    assert "Beginn der Anomalie" not in prompt
    assert "(15 Messpunkte)" in prompt


def test_undershoot_is_reported_with_minus_sign():
    prompt = build_prompt(series(WEDNESDAY_11, [5.0] * 10 + [1.5] * 5))
    assert "Unterschreitung: -0,5°C, Andauer: 4 Minuten" in prompt


def test_humidity_anomaly_start_is_earliest_of_both():
    temps = [5.0] * 10 + [9.0] * 5          # Temperatur seit 4 Minuten zu hoch
    hums = [50.0] * 5 + [75.0] * 10         # Feuchte seit 9 Minuten zu hoch
    prompt = build_prompt(series(WEDNESDAY_11, temps, hums))
    assert "Überschreitung: +5,0%, Andauer: 9 Minuten" in prompt
    assert "Beginn der Anomalie: 10:51:00" in prompt  # Beginn der Feuchte-Abweichung


@pytest.mark.parametrize(
    ("end", "kontext"),
    [
        (datetime(2026, 11, 25, 5, 0, tzinfo=UTC), "Werktag, aktiver Betriebszeitraum"),   # 06:00 Berlin
        (datetime(2026, 11, 25, 18, 59, tzinfo=UTC), "Werktag, aktiver Betriebszeitraum"),  # 19:59
        (datetime(2026, 11, 25, 19, 0, tzinfo=UTC), "Nacht, Lager geschlossen, kein Personal vor Ort"),  # 20:00
        (datetime(2026, 11, 25, 2, 0, tzinfo=UTC), "Nacht, Lager geschlossen, kein Personal vor Ort"),   # 03:00
        (datetime(2026, 11, 28, 10, 0, tzinfo=UTC), "Wochenende, Lager geschlossen, kein Personal vor Ort"),  # Samstag
        (datetime(2026, 11, 29, 10, 0, tzinfo=UTC), "Wochenende, Lager geschlossen, kein Personal vor Ort"),  # Sonntag
        (datetime(2026, 7, 1, 4, 30, tzinfo=UTC), "Werktag, aktiver Betriebszeitraum"),  # Sommerzeit: 06:30
    ],
)
def test_context_from_local_time(end, kontext):
    assert build_prompt(series(end, [5.0] * 12)).endswith(f"Kontext: {kontext}")


def test_window_keeps_only_last_30_minutes():
    packets = series(WEDNESDAY_11, [5.0] * 60)  # 60 Minuten Daten
    window = select_window(packets)
    assert len(window) == 30
    assert window[0].ts == WEDNESDAY_11 - timedelta(minutes=29)


def test_empty_input_is_refused():
    with pytest.raises(ValueError):
        select_window([])
