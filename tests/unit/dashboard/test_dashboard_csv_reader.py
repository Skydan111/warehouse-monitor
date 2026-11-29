"""csv_reader: robustes Lesen von data/processed (fail-secure)."""
from __future__ import annotations

import pytest

from control_center.config.paths import CSV_HEADER
from dashboard.backend.services import csv_reader

ROW1 = "2026-11-25T10:00:00+00:00,5.10,50.00,980.00,hardware," + "a" * 64
ROW2 = "2026-11-25T10:01:00+00:00,5.20,51.00,980.10,hardware," + "b" * 64
ROW3 = "2026-11-25T10:02:00+00:00,5.30,52.00,980.20,hardware," + "c" * 64


@pytest.fixture
def proc(monkeypatch, tmp_path):
    path = tmp_path / "processed" / "telemetry.csv"
    monkeypatch.setattr(csv_reader, "PROC_PATH", path)
    return path


def write(path, *lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_missing_file_gives_no_data(proc):
    assert csv_reader.read_all() == []
    assert csv_reader.read_latest() is None
    assert csv_reader.read_last_n(5) == []


def test_with_and_without_header_give_same_result(proc, tmp_path):
    write(proc, CSV_HEADER, ROW1, ROW2)
    with_header = csv_reader.read_all()
    write(proc, ROW1, ROW2)
    assert csv_reader.read_all() == with_header
    assert [p.temperature_c for p in with_header] == [5.1, 5.2]


def test_incomplete_rows_are_skipped(proc):
    write(proc, CSV_HEADER, ROW1, "2026-11-25T10:01:30+00:00,5.15,,980.0,hardware,", ROW2, "kaputt")
    assert [p.temperature_c for p in csv_reader.read_all()] == [5.1, 5.2]


def test_latest_and_last_n(proc):
    write(proc, CSV_HEADER, ROW1, ROW2, ROW3)
    assert csv_reader.read_latest().temperature_c == 5.3
    assert [p.temperature_c for p in csv_reader.read_last_n(2)] == [5.2, 5.3]
    assert len(csv_reader.read_last_n(10)) == 3


def test_header_only_file(proc):
    write(proc, CSV_HEADER)
    assert csv_reader.read_all() == []
    assert csv_reader.read_latest() is None
