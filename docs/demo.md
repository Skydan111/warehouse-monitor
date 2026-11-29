# Quickstart & Demo

## Voraussetzungen

- **Python 3.11** (empfohlen via Homebrew auf macOS)
- **Docker** (für lokalen MQTT Broker)
- **Git**
- **macOS** oder **Linux**

Optional:
- Raspberry Pi 4B mit BME280 Sensor (für Hardware-Tests)

---

## Installation

### 1. Repository klonen

```bash
git clone https://github.com/Skydan111/warehouse-monitor.git
cd warehouse-monitor
```

### 2. Virtuelle Umgebung erstellen

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

**Hinweis:** Auf manchen Systemen heißt der Befehl `python3` statt `python3.11`.

### 3. Entwicklungsabhängigkeiten installieren

```bash
pip install -r requirements-dev.txt
```

**Installiert:**
- `pytest` (Testing Framework)
- `paho-mqtt` (MQTT Client für Tests)

### 4. Projekt-Packages installieren (editable mode)

```bash
pip install -e shared
pip install -e control_center
pip install -e zone_sensor
pip install -e dashboard   # nur auf dem Leitstand
```

**Was passiert:**
- `shared` wird installiert (keine externen Dependencies)
- `control_center` wird installiert inkl. `pandas`, `matplotlib`, `paho-mqtt`, `pyyaml`
- `zone_sensor` wird installiert inkl. `paho-mqtt`, `adafruit-circuitpython-bme280`
- `dashboard` installiert nur Abhängigkeiten mit festen Versionen: `fastapi`, `uvicorn`, `sse-starlette`, `pydantic`, `llama-cpp-python` (auf Apple Silicon automatisch mit Metal)

### 5. Installation verifizieren

```bash
pytest --co -q
```

**Erwartetes Ergebnis:** Liste aller 223 Tests ohne Fehler.

---

## MQTT Broker starten

Das System nutzt Eclipse Mosquitto als MQTT Broker.

### Geheimnisse erzeugen (einmalig)

Der Broker nimmt nur angemeldete Clients an. Schlüssel und Passwörter erzeugt einmalig:

```bash
./scripts/mqtt_provision.sh <IP des Leitstands>
```

Ergebnis: `.env` (Leitstand), `.env.zone-01` (für den Zonensensor als `.env`), `configs/mosquitto/passwd` (Hashes). Es wird kein Wert angezeigt. Details: [Security](security.md#geheimnisse-und-broker-zugang).

### Broker starten

Normalerweise startet `./scripts/control_center_start.sh` den Broker mit. Einzeln:

```bash
docker compose -f docker-compose.mqtt.yml up -d
```

**Broker läuft auf:**
- Host: `localhost`
- Port: `1883`
- Anmeldung mit Benutzer und Passwort, Zugriffsliste je Benutzer
- Kein TLS (Demo-Modus)

### Broker-Status prüfen

```bash
docker compose -f docker-compose.mqtt.yml ps
```

### Broker stoppen

```bash
docker compose -f docker-compose.mqtt.yml down
```

---

## Zonensensor starten

Der Zonensensor läuft auf dem Sensorrechner (Raspberry Pi), der Sensordaten erfasst, signiert und via MQTT publiziert.

### Start

```bash
./scripts/zone_sensor_start.sh
```

**Was passiert:**
1. BME280 Sensor wird gelesen (oder simuliert, falls kein Hardware-Sensor verfügbar)
2. Telemetriedaten werden formatiert: `ts,temp,hum,press,mode`
3. HMAC-SHA256 Signatur wird erzeugt
4. Daten werden als JSON Envelope via MQTT publiziert
   - Topic: `warehouse/v1/ZONE-01/telemetry`
   - QoS: 1

### Logs prüfen

```bash
tail -f logs/logger.log
```

**Beispiel-Log:**
```
2026-02-25 15:20:05 [INFO] BME280 Sensor initialized (simulation mode)
2026-02-25 15:20:05 [INFO] Published telemetry to warehouse/v1/ZONE-01/telemetry
```

### Status prüfen

```bash
./scripts/zone_sensor_status.sh
```

### Stoppen

```bash
./scripts/zone_sensor_stop.sh
```

---

## Leitstand starten

Der Leitstand empfängt MQTT-Nachrichten, verifiziert Signaturen und routet Daten basierend auf Validierungsergebnis.

### Start

```bash
./scripts/control_center_start.sh
```

**Was passiert:**
1. MQTT Topic wird subscribed: `warehouse/v1/ZONE-01/telemetry`
2. Empfangene Nachrichten werden validiert:
   - Envelope-Schema prüfen
   - Deduplication (msg_id)
   - Freshness Check (ts_utc)
   - HMAC-Signatur verifizieren
   - Adaptive Security (Lockout-Prüfung)
3. Routing:
   - Gültig → `data/processed/`
   - Ungültige Signatur → `data/rejected/`
   - Lockout → `data/quarantine/`

### Logs prüfen

```bash
tail -f logs/control_center_subscriber.log
```

**Beispiel-Log:**
```
2026-02-25 15:20:06 [INFO] Received message on warehouse/v1/ZONE-01/telemetry
2026-02-25 15:20:06 [INFO] HMAC verification: PASS
2026-02-25 15:20:06 [INFO] Routed to data/processed/telemetry_20260225.csv
```

### Security Audit Log

```bash
tail -f logs/security_audit.jsonl | jq
```

**Beispiel:**
```json
{
  "ts": "2026-02-25T15:20:06Z",
  "event": "signature_verified",
  "msg_id": "a1b2c3d4-...",
  "zone_id": "ZONE-01"
}
```

### Status prüfen

```bash
./scripts/control_center_status.sh
```

### Stoppen

```bash
./scripts/control_center_stop.sh
```

---

## Dashboard starten

Läuft auf dem Leitstand, nach `control_center_start.sh`:

```bash
./scripts/dashboard_start.sh
```

**Erwartete Ausgabe:**
```
[dashboard_start] Starte Dashboard auf http://127.0.0.1:8000 ...
[dashboard_start] Bereit: http://127.0.0.1:8000 (pid=…, log=logs/dashboard.log)
```

Dann im Browser <http://127.0.0.1:8000> öffnen. Das Dashboard ist nur auf diesem Rechner erreichbar.

Erscheint zusätzlich `WARNUNG: KI-Analyse deaktiviert: …`, läuft das Monitoring, aber „Analysieren“ meldet den Grund (Modell fehlt, Prüfsumme falsch). Siehe [security.md](security.md#dashboard-und-ki-analyse).

### Stoppen

```bash
./scripts/dashboard_stop.sh
```

**Reihenfolge beim Herunterfahren:** Zonensensor → Dashboard → Leitstand.

---

## Datenfluss verifizieren

### Processed Data anzeigen

```bash
ls -lh data/processed/
```

**Erwartete Dateien:**
```
telemetry_20260225.csv
```

### Letzte Telemetriedaten anzeigen

```bash
tail data/processed/telemetry_20260225.csv
```

**Beispiel-Ausgabe:**
```
ts,temperature_c,humidity_pct,pressure_hpa,mode,sig
2026-02-25T15:20:00Z,23.50,45.20,1013.25,sim,a1b2c3d4e5f6...
2026-02-25T15:20:10Z,23.52,45.18,1013.26,sim,f6e5d4c3b2a1...
```

### Rejected Data (ungültige Signaturen)

```bash
ls -lh data/rejected/
tail data/rejected/*.csv
```

### Quarantine Data (Lockout)

```bash
ls -lh data/quarantine/
tail data/quarantine/*.csv
```

---

## Tests ausführen

### Alle Tests

```bash
pytest
```

**Erwartetes Ergebnis:**
- 223 Tests erfolgreich
- Die 18 MQTT-Tests brauchen Docker (eigener Test-Broker auf Port 18830); ohne Docker brechen sie mit Fehler ab

### Nur Unit-Tests

```bash
pytest tests/unit/
```

**Abdeckung:**
- Crypto (HMAC sign/verify)
- Protocol (CSV parsing)
- Security Manager (Lockout, Windowing)
- Zonensensor-Logger
- Sensor Simulation

### Nur Integration-Tests

```bash
pytest tests/integration/
```

**Abdeckung:**
- End-to-End Receiver Pipeline
- Zonensensor-Logger mit realer Config
- Security Attacks (Tampering)

### Nur Security-Tests

```bash
pytest tests/integration/security/
```

**Szenarien:**
- Manipulierte Payloads
- Replay-Angriffe
- Malformed Packets

### Verbose Output

```bash
pytest -v
```

### Mit Code Coverage

```bash
pip install pytest-cov
pytest --cov=shared --cov=control_center --cov=zone_sensor
```

---

## Demo-Szenarien

### Szenario 1: Normale Telemetrie (End-to-End)

**Ziel:** Verifizieren, dass gültige Telemetriedaten korrekt verarbeitet werden.

**Schritte:**

1. MQTT Broker starten
   ```bash
   docker compose -f docker-compose.mqtt.yml up -d
   ```

2. Leitstand starten
   ```bash
   ./scripts/control_center_start.sh
   ```

3. Zonensensor starten
   ```bash
   ./scripts/zone_sensor_start.sh
   ```

4. Warten (ca. 30 Sekunden)

5. Verarbeitung prüfen
   ```bash
   ls data/processed/
   tail data/processed/*.csv
   ```

**Erwartetes Ergebnis:**
- Dateien in `data/processed/`
- Gültige CSV-Zeilen mit korrekten Signaturen
- Keine Einträge in `data/rejected/` oder `data/quarantine/`

---

### Vorbereitung der Angriffs-Szenarien

Die Angriffe laufen auf dem **Zonensensor** (`scripts/demo_attack.sh`): Laut Zugriffsliste darf nur der Benutzer `zone-01` Telemetrie senden. Das Skript lädt aus der `.env` nur die Broker-Zugangsdaten und entfernt den Geräteschlüssel, bevor es startet. Es spielt damit einen Angreifer, der das Broker-Passwort mitgelesen hat (kein TLS), den Schlüssel aber nicht kennt – der wird nie übertragen.

Auf dem Leitstand in einem zweiten Fenster mitlesen:

```bash
tail -f logs/control_center_subscriber.log
```

Leitstand, Dashboard und Zonensensor laufen (Szenario 1).

---

### Szenario 2: Manipulierte Messung (Kern der Demo)

**Ziel:** Eine gefälschte Temperatur soll den Alarm verschleiern – und wird abgelehnt.

Auf dem Zonensensor:
```bash
./scripts/demo_attack.sh
```

Das Skript nimmt die letzte echte, signierte Messung, setzt die Temperatur auf 5,00 °C (im Sollbereich) und sendet sie mit der alten Signatur.

**Erwartetes Ergebnis:**
- Subscriber-Log: `REJECT_BAD_SIG`
- `data/rejected/`: Zeile mit `5.00` und `reason=invalid_signature`
- Dashboard: Der Wert erscheint nicht, der Alarm bleibt bestehen

---

### Szenario 3: Wiederholung einer echten Nachricht (Replay)

```bash
./scripts/demo_attack.sh --mode replay
```

Die letzte echte Messung wird unverändert in einem neuen Umschlag (neue `msg_id`) erneut gesendet. Die Signatur ist gültig, aber schon bekannt.

**Erwartetes Ergebnis:**
- Subscriber-Log: `DROP_DUPLICATE` (oder `DROP_STALE`, wenn die Messung älter als 120 s ist)
- Keine zusätzliche Zeile in `data/processed/`

---

### Szenario 4: Lockout (Adaptive Security)

```bash
./scripts/demo_attack.sh --count 5
```

Fünf manipulierte Nachrichten hintereinander lösen einen Lockout aus (60 s).

**Erwartetes Ergebnis:**
- Subscriber-Log: 5 × `REJECT_BAD_SIG`
- `logs/security_audit.jsonl`: Ereignis `lockout_enabled`
- Die nächste **echte** Messung des Zonensensors landet in `data/quarantine/`, nicht im Dashboard
- Nach 60 s werden echte Messungen wieder angenommen

```bash
grep lockout logs/security_audit.jsonl | tail -3
tail data/quarantine/telemetry.csv
```

---

### Szenario 5: Beispieldateien ohne MQTT

Die Dateien in `examples/` sind mit einem öffentlichen Demo-Schlüssel signiert (siehe `examples/README.md`). Ausgabe in einen temporären Ordner, echte Messdaten bleiben unberührt:

```bash
export SENSOR_SECRET_HEX=0000000000000000000000000000000000000000000000000000000000000001
export WAREHOUSE_DATA_DIR=/tmp/warehouse-demo/data WAREHOUSE_LOG_DIR=/tmp/warehouse-demo/logs
python -m control_center.receiver --file examples/telemetry_good.csv
python -m control_center.receiver --file examples/telemetry_bad_sig.csv
```

**Erwartetes Ergebnis:** 2 Zeilen in `/tmp/warehouse-demo/data/processed/`, 1 Zeile in `/tmp/warehouse-demo/data/rejected/`.

---

## Troubleshooting

### Problem: "ModuleNotFoundError: No module named 'shared'"

**Ursache:** Editable Install fehlt.

**Lösung:**
```bash
pip install -e shared
pip install -e control_center
pip install -e zone_sensor
```

---

### Problem: "Docker daemon not running"

**Ursache:** Docker ist nicht gestartet.

**Lösung:**
- macOS: Docker Desktop starten
- Linux: `sudo systemctl start docker`

---

### Problem: "MQTT connection failed"

**Ursache:** Broker läuft nicht oder falscher Port.

**Prüfen:**
```bash
docker compose -f docker-compose.mqtt.yml ps
```

**Broker neu starten:**
```bash
docker compose -f docker-compose.mqtt.yml down
docker compose -f docker-compose.mqtt.yml up -d
```

---

### Problem: "All tests failed"

**Ursache:** Wahrscheinlich fehlende Dependencies oder falsche Python-Version.

**Prüfen:**
```bash
python --version  # Sollte 3.11.x sein
pip list | grep warehouse
```

**Neu installieren:**
```bash
pip install -r requirements-dev.txt
pip install -e shared -e control_center -e zone_sensor
```

---

### Problem: "MQTT-Verbindung abgelehnt rc=4" oder "rc=5"

Der Broker hat die Anmeldung abgelehnt (rc=4: Benutzer oder Passwort falsch, rc=5: nicht berechtigt). Subscriber bzw. Publisher beenden sich danach.

- Stimmen `MQTT_USERNAME`/`MQTT_PASSWORD` in `.env` mit der Passwortdatei des Brokers überein? Nach `mqtt_provision.sh --force` braucht auch der Zonensensor die neue `.env`.
- Wurde der Broker nach dem Erzeugen der Passwortdatei neu gestartet?
- Broker-Log prüfen: `docker logs warehouse-mqtt-broker`. Meldet er `Unable to open pwfile`, kann der Container die Datei nicht lesen (Rechte prüfen).

### Problem: "SENSOR_SECRET_HEX nicht gesetzt" oder "ungültig"

`.env` fehlt, enthält den Schlüssel nicht oder der Schlüssel hat nicht genau 64 Hex-Zeichen. Den Wert nicht anzeigen lassen; bei Zweifeln neu erzeugen (`mqtt_provision.sh --force`) und `.env.zone-01` erneut auf den Zonensensor kopieren.

### Problem: "Permission denied" bei Skripten

**Ursache:** Skripte sind nicht ausführbar.

**Lösung:**
```bash
chmod +x scripts/*.sh
```

---

## Nächste Schritte

Nach erfolgreicher Demo:

1. **Logs analysieren**
   - `logs/logger.log` — Telemetrie-Erzeugung
   - `logs/control_center_subscriber.log` — Verarbeitung
   - `logs/security_audit.jsonl` — Security-Events

2. **Konfiguration anpassen**
   - `configs/security_policy.yaml` — Lockout-Schwellwerte
   - `configs/zone_sensor.yaml` — Telemetrie-Intervall
   - `.env` — Geräteschlüssel und Broker-Zugang (lokal, nicht versioniert)
   - `configs/mosquitto/acl` — Rechte je Broker-Benutzer

3. **Hardware-Tests**
   - Raspberry Pi mit BME280 Sensor aufsetzen
   - `zone_sensor/` Code auf Pi deployen
   - Echte Sensorwerte über MQTT senden

4. **Visualisierung**
   - `control_center/src/control_center/plot_csv.py` — Telemetrie plotten
   - Grafana-Integration (geplant)

5. **Weiterführende Docs**
   - [Architektur](architecture.md) — Systemdesign im Detail
   - [Security](security.md) — Bedrohungsmodell & Kontrollen
   - [MQTT Interface](mqtt-interface.md) — Protokoll-Spezifikation

---

*Letzte Aktualisierung: November 2026*
