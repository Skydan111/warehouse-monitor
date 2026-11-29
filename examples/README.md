# Beispieldateien

Signiert mit einem **öffentlichen Demo-Schlüssel**, nicht mit dem echten
Geräteschlüssel:

```
SENSOR_SECRET_HEX=0000000000000000000000000000000000000000000000000000000000000001
```

Dieser Schlüssel steht absichtlich im Repository und darf nie im Betrieb
verwendet werden. Mit dem echten Schlüssel aus `.env` scheitern die Dateien
an der Signaturprüfung – das ist richtig so.

| Datei | Inhalt | Erwartung |
|---|---|---|
| `telemetry_good.csv` | 2 gültig signierte Messwerte | processed |
| `telemetry_bad_sig.csv` | Temperatur nachträglich geändert, Signatur alt | rejected (`invalid_signature`) |
| `telemetry_corrupted.csv` | fehlende Signatur, kaputte Felder | rejected |
| `telemetry_legacy.csv` | altes Spaltenformat mit Platzhalter-Signatur | rejected |

Ausprobieren, ohne echte Messdaten zu verändern (Ausgabe in einen
temporären Ordner):

```bash
export SENSOR_SECRET_HEX=0000000000000000000000000000000000000000000000000000000000000001
export WAREHOUSE_DATA_DIR=/tmp/warehouse-demo/data WAREHOUSE_LOG_DIR=/tmp/warehouse-demo/logs
python -m control_center.receiver --file examples/telemetry_good.csv
python -m control_center.receiver --file examples/telemetry_bad_sig.csv
tail /tmp/warehouse-demo/data/processed/telemetry.csv /tmp/warehouse-demo/data/rejected/*.csv
```
