#!/usr/bin/env python3
"""
paths.py – Pfaddefinitionen für Daten und Logs des Leitstands

Standard (Betrieb):
    <Projekt>/data/{raw, processed, rejected, quarantine, archive}
    <Projekt>/logs/

Umgebungsvariablen (z. B. für Tests, damit echte Messdaten unberührt bleiben):
    WAREHOUSE_DATA_DIR  – ersetzt <Projekt>/data
    WAREHOUSE_LOG_DIR   – ersetzt <Projekt>/logs

Alle Pfade sind absolut und hängen nicht vom Arbeitsverzeichnis ab.
"""

import os
from pathlib import Path

# ------------------------------------------------------------
# 🧭 Basisverzeichnisse
# ------------------------------------------------------------

# Projektstamm (vier Ebenen über dieser Datei)
ROOT_DIR = Path(__file__).resolve().parents[4]


def _dir_from_env(name: str, default: Path) -> Path:
    value = os.environ.get(name, "").strip()
    return Path(value).expanduser().resolve() if value else default


# Hauptordner für Daten
DATA_DIR = _dir_from_env("WAREHOUSE_DATA_DIR", ROOT_DIR / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Ordner für Security- und Audit-Logs
LOG_DIR = _dir_from_env("WAREHOUSE_LOG_DIR", ROOT_DIR / "logs")

# ------------------------------------------------------------
# 📂 Standardpfade
# ------------------------------------------------------------

RAW_PATH = DATA_DIR / "raw" / "telemetry.csv"                # ungeprüfte Rohdaten (Receiver-Eingang)
PROC_PATH = DATA_DIR / "processed" / "telemetry.csv"         # verifizierte, gültige Daten
REJ_PATH = DATA_DIR / "rejected" / "telemetry_rejected.csv"  # verworfene Datensätze (Signatur ungültig)
QUAR_PATH = DATA_DIR / "quarantine" / "telemetry.csv"        # gültig, aber während eines Lockouts eingegangen
ARCHIVE_DIR = DATA_DIR / "archive"                           # für ältere Messläufe / Backups

# CSV-Kopfzeile (wird bei Bedarf automatisch hinzugefügt)
CSV_HEADER = "ts,temperature_c,humidity_pct,pressure_hpa,mode,sig"


def log_path(value: str) -> Path:
    """Log-Datei aus der Policy: absolut wie angegeben, sonst relativ zu LOG_DIR."""
    p = Path(value).expanduser()
    return p if p.is_absolute() else LOG_DIR / p
