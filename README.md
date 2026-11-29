# Warehouse Monitor

Sichere IoT-Pipeline zur Überwachung von Lagerbedingungen – vom physischen Sensor über eine geschützte Übertragungsschicht bis zum Echtzeit-Dashboard mit KI-Assistent, der Anomalien für den Bediener interpretiert.

Ein Zonensensor (Raspberry Pi mit BME280) misst Temperatur und Luftfeuchtigkeit in einer Lagerzone, signiert jeden Messwert mit HMAC-SHA256 und überträgt ihn per MQTT an den Leitstand. Dort werden Signatur, Frische und Duplikate geprüft; nur verifizierte Daten erreichen das Dashboard. Anti-Replay-Mechanismen und eine adaptive Sicherheitslogik schützen die Übertragung gegen Manipulation und Wiederholungsangriffe.

---

## Was dieses Projekt demonstriert

- **End-to-End Systemdesign** — Vollständige Datenkette von Sensordatenerfassung bis zur verifizierten Speicherung
- **HMAC-SHA256 Integritätsschutz** — Kryptographische Absicherung gegen Payload-Manipulation
- **Deduplication** — Erkennung doppelter Nachrichten anhand der HMAC-Signatur
- **Freshness / Anti-Replay** — Prüfung des signierten Zeitstempels gegen Replay-Angriffe
- **Routing-Pipeline** — Automatische Klassifikation in processed / rejected / quarantine
- **Adaptive Security** — Lockout-Mechanismus bei wiederholten Sicherheitsverletzungen
- **Testabdeckung** — 222 automatisierte Tests (Unit, Integration, Angriffe), ohne Zugriff auf echte Messdaten
- **Betrieb auf Raspberry Pi** — Lauffähig auf echter Hardware mit BME280-Sensor
- **Dashboard** — Live-Werte, Grenzwert-Alarme und Statistik, nur lokal erreichbar (127.0.0.1)
- **Lokale KI-Analyse** — feinjustiertes Sprachmodell (Llama 3.2, 3 Mrd. Parameter) schreibt einen deutschen Bericht für den Bediener; keine Cloud, Bericht als „KI-generiert“ gekennzeichnet

---

## Systemarchitektur

```
┌─────────────────────────────────────┐
│   Zonensensor (Raspberry Pi / Sim)  │
├─────────────────────────────────────┤
│  BME280 Sensor / Simulation         │
│           ↓                         │
│  Telemetry Format                   │
│  ts,temp,hum,press,mode             │
│           ↓                         │
│  HMAC-SHA256 Signing                │
│  (Shared Secret)                    │
│           ↓                         │
│  MQTT Publisher                     │
│  Envelope V1 (JSON + Base64)        │
└─────────────────────────────────────┘
           ↓
    ┌─────────────┐
    │ MQTT Broker │  Topic: warehouse/v1/{zone_id}/telemetry
    │ (Mosquitto) │  QoS: 1
    └─────────────┘
           ↓
┌─────────────────────────────────────┐
│          Leitstand (macOS)          │
├─────────────────────────────────────┤
│  MQTT Subscriber                    │
│           ↓                         │
│  Envelope Validation                │
│  (Schema, Pflichtfelder, Zone)      │
│           ↓                         │
│  HMAC Verification                  │
│  (Constant-Time Compare)            │
│           ↓                         │
│  Freshness Check                    │
│  (signierter ts ± MAX_SKEW)         │
│           ↓                         │
│  Deduplication                      │
│  (Signatur, LRU Cache)              │
│           ↓                         │
│  Decision & Routing                 │
│  • Lockout-Check                    │
│  • Security Event Logging           │
│           ↓                         │
│  Storage                            │
│  ├─ data/processed/    (valid)      │
│  ├─ data/rejected/     (bad sig)    │
│  └─ data/quarantine/   (lockout)    │
└─────────────────────────────────────┘
```

**Verarbeitungs-Pipeline:**
```
Envelope → Verify → Freshness → Dedup → Decision → Routing
                                  ↓         ↓
                              rejected  lockout?
                                          ↓
                                    quarantine
```

**Modulstruktur:**
- `shared/` — Protokolldefinition und Kryptographie (Single Source of Truth)
- `zone_sensor/` — Telemetrieerzeugung und MQTT Publishing
- `control_center/` — Empfang, Verifikation und Routing
- `dashboard/` — FastAPI-Backend und Weboberfläche, liest nur verifizierte Daten aus `data/processed/`
- `ai/` — Trainingsdatensatz (35 eigene Beispiele) und Fine-Tuning-Notebook

---

## Dashboard und KI-Analyse

Das Dashboard läuft auf dem Leitstand und ist nur auf diesem Rechner erreichbar (`http://127.0.0.1:8000`, Start mit `./scripts/dashboard_start.sh`).

- **Live-Werte** über Server-Sent Events, Diagramme der letzten 30 Messwerte, Min/Max/Ø mit Angabe des Zeitraums
- **Grenzwert-Alarme** (Kühllager: 2–8 °C, 30–70 % Luftfeuchtigkeit)
- **KI-Analyse** auf Knopfdruck: Der Code berechnet alle Zahlen (Abweichung, Dauer, Durchschnitt, Betriebskontext Werktag/Nacht/Wochenende) und baut daraus den Prompt; das Modell formuliert nur den Bericht. Dauer auf dem MacBook Air M3 etwa 16 Sekunden.

**Modell:** `unsloth/llama-3.2-3b-instruct`, LoRA-Fine-Tuning auf Google Colab (Tesla T4) mit 35 selbst geschriebenen deutschen Beispielen (`ai/dataset.jsonl`, `ai/Warehouse_Monitor_FineTuning.ipynb`), exportiert als GGUF (Q4_K_M, ca. 2 GB). Inferenz lokal mit `llama-cpp-python`, auf Apple Silicon über Metal.

**Schutzmaßnahmen** (Details in [docs/security.md](docs/security.md#dashboard-und-ki-analyse)):

| Maßnahme | Wirkung |
|---|---|
| nur `127.0.0.1` | kein Zugriff aus dem Netz |
| Prüfsumme des Modells (SHA-256) | beschädigtes oder vertauschtes Modell → `503`, Monitoring läuft weiter |
| eine Analyse gleichzeitig | weitere Anfrage → `429` statt Warteschlange |
| nur aktuelle Daten | ältere als 5 Minuten oder weniger als 10 Messpunkte → `409` |
| Kennzeichnung „KI-generiert“ | Bericht ist ein Vorschlag, maßgeblich sind die Messwerte |
| keine externen Ressourcen | Chart.js und Schriften lokal, keine Anfragen an CDN oder Google Fonts |

**Grenze:** Das Modell gibt Zahlen aus dem Prompt nicht immer fehlerfrei wieder und kann falsche Schlüsse ziehen. Deshalb entscheidet der Mensch anhand der Messwerte.

---

## Sicherheitsmodell

### Bedrohungen und Kontrollen

| Bedrohung | Kontrolle | Implementierung |
|-----------|-----------|-----------------|
| **Payload-Manipulation** | HMAC-SHA256 | Signatur über kanonischen Payload, Constant-Time Verify |
| **Replay-Angriffe** | Freshness + Deduplication auf signierten Daten | signierter `ts` ± MAX_SKEW, Signatur im Dedup-Cache (LRU) |
| **Duplicate Messages** | Deduplication | Signatur der Nutzlast, Cache der letzten 500 Signaturen |
| **Wiederholte ungültige Versuche** | Adaptive Security (Lockout) | Gewichtete Fehlerzählung, Schwellwert-basierter Lockout |
| **Unbefugter Zugriff auf den Broker** | Anmeldung + Zugriffsliste | Mosquitto ohne anonymen Zugang, Passwort je Gerät, ACL je Benutzer |

### HMAC-SHA256 Details

- **Algorithmus:** HMAC-SHA256 (RFC 2104)
- **Schlüssel:** Symmetrischer Shared Secret (hexadezimal)
- **Signatur-Scope:** `ts,temperature_c,humidity_pct,pressure_hpa,mode`
- **Ausgabe:** 64 Hex-Zeichen
- **Verifikation:** `hmac.compare_digest()` (Constant-Time, Timing-Attack-resistent)

### Geheimnisse und Broker-Zugang

- **Geräteschlüssel:** nur aus der Umgebungsvariable `SENSOR_SECRET_HEX` (genau 64 Hex-Zeichen). Kein Vorgabewert, kein Rückfall auf eine Datei. Fehlt der Schlüssel oder ist er ungültig, starten Zonensensor und Leitstand nicht.
- **Broker:** `allow_anonymous false`. Jeder Client meldet sich mit `MQTT_USERNAME`/`MQTT_PASSWORD` an. Bei falschen Zugangsdaten (CONNACK 4/5) beenden sich die Clients, statt endlos neu zu verbinden.
- **Zugriffsliste** (`configs/mosquitto/acl`): `control_center` darf nur lesen, `zone-01` darf nur in `warehouse/v1/ZONE-01/telemetry` schreiben.
- **Ablage:** Alle Geheimnisse stehen lokal in `.env` (chmod 600, von Git ausgeschlossen). Die Passwortdatei des Brokers enthält nur Hashes und ist ebenfalls nicht versioniert. Erzeugt werden alle Werte von `scripts/mqtt_provision.sh`.
- **Grenze:** Kein TLS. Passwörter und Messwerte gehen im Klartext über das Netz. Die Anmeldung schützt vor zufälligem Zugriff, nicht vor jemandem, der das Netz mitschneidet.

> **Früherer Schlüssel:** Ein älterer Geräteschlüssel stand bis November 2026 im Repository (Konfigurationsdatei, Startskript, Test). Er bleibt im Git-Verlauf sichtbar und gilt als kompromittiert. Er wurde auf allen Geräten ersetzt und darf nicht mehr verwendet werden.

### Anti-Replay Mechanismen

Freshness und Deduplication arbeiten auf **signierten** Daten und laufen erst **nach** der Signaturprüfung. Die Paketrate (3) läuft bewusst **davor**. Die Felder des Envelopes (`msg_id`, `ts_utc`) sind nicht signiert: Ein Angreifer könnte eine mitgeschnittene Nutzlast in einen neuen Envelope legen.

**1. Freshness Check**
- Zeitstempel `ts` aus der signierten Nutzlast wird gegen die Systemzeit geprüft
- Erlaubter Skew: ± 120 Sekunden (konfigurierbar)
- Zu alte oder zukünftige Nachrichten werden verworfen (Audit-Log, zählt nicht für den Lockout)

**2. Deduplication (Signatur-Cache)**
- Schlüssel ist die HMAC-Signatur der Nutzlast, ein gemeinsamer Cache für alle Zonen (`zone_id` ist nicht signiert)
- Der Leitstand hält einen LRU-Cache der letzten 500 Signaturen
- Duplicate → Drop + Audit-Log (zählt nicht für den Lockout, weil QoS 1 legitim doppelt zustellt)

**3. Paketrate je Zone**
- Höchstens 10 Nachrichten in 60 Sekunden (gleitendes Fenster, einstellbar über `RATE_LIMIT_MAX_MESSAGES`/`RATE_LIMIT_WINDOW_SECONDS`)
- Geprüft direkt nach dem Envelope, **vor** der Signaturprüfung: Bei einer Flut rechnet der Leitstand kein HMAC und schreibt nichts auf die Platte
- Verworfene zählen nicht für den Lockout; höchstens eine gesammelte Meldung `rate_limited` je Fenster im Audit-Log

**Wiederverbindung:** Subscriber und Publisher warten zwischen Verbindungsversuchen 1 bis 30 Sekunden und dürfen vor dem Broker starten. Nur abgelehnte Zugangsdaten (CONNACK 4/5) beenden sie.

**Grenze:** Messwerte, die nach einer Verbindungsstörung mehr als 120 Sekunden alt beim Leitstand ankommen, werden verworfen. Sendet der Zonensensor nach der Störung mehr als 10 gepufferte Nachrichten auf einmal, verwirft die Paketrate den Rest schon vorher. In beiden Fällen bleiben die Werte in der CSV-Datei auf dem Zonensensor erhalten.

### Adaptive Security

Werte aus `configs/security_policy.yaml`:

**Gleitendes Zeitfenster:**
- Der Leitstand bewertet Fehler der letzten 120 Sekunden
- Gewichtete Fehlertypen:
  - `invalid_signature`: 1.0 (kritisch, mögliche Manipulation)
  - `malformed_packet`: 0.8
  - `corrupt_payload`: 0.6
- Veraltete Nachrichten, Duplikate und die Paketrate zählen nicht (siehe oben)

**Lockout-Trigger:**
- 5 fehlerhafte Pakete direkt hintereinander, ODER
- gewichtete Fehlerquote ≥ 40 % bei mindestens 10 Ereignissen im Fenster
- In den 90 Sekunden nach einem Lockout (Cooldown) strenger: Fehlerquote ≥ 20 %

**Dauer:** 60 Sekunden

**Lockout-Verhalten:**
- Lockout-Check erfolgt **nach** erfolgreicher HMAC-Verifikation im Decision-Stage
- Pipeline: `Verify → Decision (Lockout-Check) → Routing`
- Bei aktivem Lockout: Nachricht wird in `data/quarantine/` geschrieben
- Fehlgeschlagene Verifikationen landen weiterhin in `data/rejected/`
- Audit-Log: Ereignis `lockout_enabled`

**Rationale:**
- Verifikation wird immer durchgeführt (Security Events müssen erfasst werden)
- Decision-Stage prüft Lockout-Status basierend auf bisherigem Fehlerverlauf
- Quarantine sammelt Nachrichten während aktiver Anomalie-Phasen

---

## Design Decisions

### Warum HMAC-SHA256?

- **Symmetrische Kryptographie:** Performant, ideal für IoT/Embedded
- **Integritätsfokus:** Erkennung von Manipulation, nicht Verschlüsselung
- **Standard-Algorithmus:** Weit verbreitet, gut analysiert (FIPS 180-4)
- **Keine PKI erforderlich:** Vereinfacht Deployment in Demo-Umgebung

**Trade-off:** Shared Secret muss auf beiden Seiten sicher vorliegen.

### Warum klare Modultrennung (zone_sensor / control_center / shared)?

- **Single Source of Truth:** Protokolländerungen erfolgen ausschließlich in `shared/`
- **Testbarkeit:** Jedes Modul ist isoliert unit-testbar
- **Keine Abhängigkeitszyklen:** Klare Importrichtung (zone_sensor/control_center → shared)
- **Deployability:** Zonensensor und Leitstand können getrennt deployed werden

### Warum Tests auf mehreren Ebenen?

- **Unit-Tests:** Schnell, isoliert, hohe Abdeckung von Basisfunktionen (Crypto, Protocol)
- **Integration-Tests:** End-to-End Verifikation mit realen Configs
- **Security-Tests:** Angriffssimulationen (Tampering, Replay, Malformed Packets)

**Ergebnis:** 223 Tests, alle grün.

### Warum MQTT (nicht HTTP/REST)?

- **Pub/Sub-Modell:** Entkopplung von Sender und Empfänger
- **QoS-Support:** Garantierte Zustellung (QoS 1)
- **Low Overhead:** Effizienter als HTTP für IoT
- **Broker als Puffer:** Nachrichten werden bei nicht erreichbarem Leitstand gepuffert

**Trade-off:** Zusätzliche Infrastruktur (Broker) erforderlich.

---

## Schnellstart

### Voraussetzungen

- Python 3.11
- Docker (für MQTT Broker)
- macOS oder Linux

### Installation

```bash
# Repository klonen
git clone https://github.com/Skydan111/warehouse-monitor.git
cd warehouse-monitor

# Virtuelle Umgebung erstellen
python3.11 -m venv .venv
source .venv/bin/activate

# Dev-Dependencies installieren
pip install -r requirements-dev.txt

# Projekt-Packages installieren (editable mode)
# Dependencies werden automatisch aus pyproject.toml gezogen
pip install -e shared
pip install -e control_center
pip install -e zone_sensor
pip install -e dashboard   # nur auf dem Leitstand: FastAPI, llama-cpp-python

# Installation verifizieren
pytest
```

### Geheimnisse erzeugen (einmalig, auf dem Leitstand)

```bash
./scripts/mqtt_provision.sh <IP des Leitstands>
```

Das Skript erzeugt einen neuen Geräteschlüssel und je ein Broker-Passwort für Leitstand und Zonensensor. Es schreibt sie direkt in Dateien und gibt keinen Wert aus:

| Datei | Zweck |
|-------|-------|
| `.env` | Leitstand: Schlüssel, Benutzer `control_center` |
| `.env.zone-01` | Zonensensor: gleicher Schlüssel, Benutzer `zone-01`, Adresse des Brokers |
| `configs/mosquitto/passwd` | gehashte Passwörter für den Broker |

Vorhandene Dateien werden nur mit `--force` überschrieben. Danach sind alle alten Werte ungültig (Schlüsselwechsel).

`.env.zone-01` wird auf dem Zonensensor als `.env` abgelegt, ohne den Inhalt anzuzeigen, und danach auf dem Leitstand gelöscht:

```bash
ssh <benutzer>@<zonensensor> 'umask 077; cat > ~/warehouse-monitor/.env' < .env.zone-01
rm .env.zone-01
```

Vorlage mit allen Variablen: `.env.example`.

### Leitstand starten (zuerst)

```bash
./scripts/control_center_start.sh
```

Das Skript lädt `.env`, startet den MQTT-Broker (Docker, Port 1883, nur mit Anmeldung) und den Subscriber. Ohne Schlüssel, Zugangsdaten oder Passwortdatei bricht es ab.

### Dashboard starten (Leitstand)

```bash
./scripts/dashboard_start.sh
```

Das Dashboard ist danach unter <http://127.0.0.1:8000> erreichbar, nur auf diesem Rechner. Beim Start wird die Prüfsumme des KI-Modells `models/warehouse_model.gguf` geprüft; fehlt das Modell oder stimmt die Prüfsumme nicht, läuft das Monitoring weiter und nur die KI-Analyse ist gesperrt (Meldung im Skript und in `logs/dashboard.log`). Details: [docs/security.md](docs/security.md#dashboard-und-ki-analyse).

### Zonensensor starten (danach)

```bash
./scripts/zone_sensor_start.sh
```

Der Zonensensor lädt `.env`, liest BME280 (oder Simulation), signiert Telemetrie und publiziert via MQTT.

### Logs prüfen

```bash
tail -f logs/logger.log
tail -f logs/control_center_subscriber.log
tail -f logs/security_audit.jsonl
tail -f logs/dashboard.log
```

### Datenfluss verifizieren

```bash
ls -lh data/processed/
tail data/processed/*.csv
```

### Stoppen

```bash
./scripts/zone_sensor_stop.sh
./scripts/dashboard_stop.sh
./scripts/control_center_stop.sh
```

**Weitere Details:** Siehe [docs/demo.md](docs/demo.md)

---

## Projektstruktur

```
warehouse-monitor/
├── zone_sensor/
│   ├── src/zone_sensor/
│   │   ├── logger.py              # CSV Logger + HMAC Signing
│   │   ├── mqtt_publisher_from_file.py  # MQTT Publishing
│   │   └── sensors/
│   │       └── bme280.py           # BME280 Reader + Simulation
│   └── pyproject.toml
│
├── control_center/
│   ├── src/control_center/
│   │   ├── receiver.py             # Ingestion & Routing Pipeline
│   │   ├── verify.py               # HMAC Verification
│   │   ├── mqtt_subscriber.py      # MQTT Subscription
│   │   └── security/
│   │       └── security_manager.py # Adaptive Security (Lockout)
│   └── pyproject.toml
│
├── shared/
│   ├── src/shared/
│   │   ├── crypto/
│   │   │   └── hmac_sha256.py      # HMAC Sign/Verify
│   │   ├── protocol/
│   │   │   ├── telemetry_csv.py    # Telemetry Format
│   │   │   └── signed_csv.py       # Signed Payload Operations
│   │   └── comm/
│   │       ├── envelope.py         # MQTT Envelope V1 Schema
│   │       └── topics.py           # Topic Naming
│   └── pyproject.toml
│
├── configs/
│   ├── zone_sensor.yaml            # Zonensensor-Konfiguration
│   ├── security_policy.yaml        # Security Policies (Lockout-Thresholds)
│   └── mosquitto/
│       ├── mosquitto.conf          # Broker: ohne anonymen Zugang
│       ├── acl                     # Rechte je Benutzer
│       └── passwd                  # gehashte Passwörter (lokal, nicht versioniert)
│
├── dashboard/
│   ├── backend/                    # FastAPI: Telemetrie, SSE, /analyse
│   │   └── services/               # csv_reader, prompt_builder, ai_analyst, model_loader
│   └── frontend/                   # index.html, app.js, style.css, vendor/ (Chart.js, Schriften)
│
├── ai/
│   ├── dataset.jsonl               # 35 eigene Trainingsbeispiele
│   └── Warehouse_Monitor_FineTuning.ipynb
│
├── models/
│   └── warehouse_model.gguf.sha256 # erwartete Prüfsumme (Modell selbst nicht versioniert)
│
├── scripts/
│   ├── mqtt_provision.sh           # Schlüssel und Broker-Passwörter erzeugen
│   ├── control_center_start.sh     # Leitstand + Broker starten
│   ├── dashboard_start.sh          # Dashboard starten (nur 127.0.0.1)
│   ├── zone_sensor_start.sh        # Zonensensor starten
│   ├── demo_attack.sh              # Angriff für die Live-Demo (auf dem Zonensensor)
│   ├── *_status.sh, *_stop.sh      # Status/Stop-Skripte
│   └── lib/env.sh                  # .env laden, Pflichtvariablen prüfen
│
├── .env.example                    # Vorlage für die lokale .env (ohne Werte)
│
├── tests/
│   ├── conftest.py                 # Tests schreiben in einen temporären Datenordner
│   ├── unit/
│   │   ├── shared/                 # Crypto, Protocol, Reconnect
│   │   ├── control_center/         # Prüfkette, Guard, Security Manager, Pfade
│   │   ├── dashboard/              # API, Prompt, CSV, Modell-Prüfsumme, Frontend
│   │   └── zone_sensor/            # Logger, Sensor
│   └── integration/
│       ├── control_center/         # MQTT End-to-End, Reconnect, Beispieldateien
│       └── security/               # Angriffe: Manipulation, Replay, Lockout, Demo-Skript
│
├── examples/                       # mit öffentlichem Demo-Schlüssel signiert (siehe examples/README.md)
│   ├── telemetry_good.csv          # Gültige Telemetrie
│   ├── telemetry_bad_sig.csv       # Temperatur manipuliert, Signatur alt
│   └── telemetry_corrupted.csv     # Malformed Packet
│
├── docs/
│   ├── architecture.md             # Systemarchitektur (detailliert)
│   ├── security.md                 # Sicherheitsmodell (detailliert)
│   └── demo.md                     # Demo-Szenarien & Troubleshooting
│
├── requirements-dev.txt            # Dev Dependencies (pytest, paho-mqtt)
├── docker-compose.mqtt.yml         # MQTT Broker (Mosquitto)
└── README.md
```

---

## Teststrategie

### Testabdeckung

**Aktueller Stand: 223 Tests**

| Bereich | Tests | Inhalt |
|---|---|---|
| `unit/shared` | 36 | HMAC, Telemetrie- und Signaturformat, Wiederverbindung |
| `unit/control_center` | 86 | Prüfkette des MQTT-Empfangs, Frische, Duplikate, Paketrate, Lockout-Schwellen, Pfade |
| `unit/dashboard` | 52 | `/analyse` (409/429/503), Modell-Prüfsumme, Prompt im Trainingsformat, CSV-Leser, Live-Stream, Frontend ohne externe Ressourcen |
| `unit/zone_sensor` | 5 | Logger, Sensor-Simulation |
| `integration/control_center` | 25 | MQTT End-to-End, Broker-Anmeldung, Wiederverbindung, Schlüssel fail-secure, Beispieldateien |
| `integration/security` | 18 | Manipulation, Replay mit neuem Umschlag, fehlerhafte Pakete, Lockout, Angriffsskript der Demo |
| `integration/zone_sensor` | 1 | Logger mit echter Konfiguration |

Die Qualität der KI-Texte wird nicht automatisch getestet (nicht deterministisch); geprüft werden der Prompt und das Verhalten des Endpoints.

### Test-Ausführung

```bash
# Alle Tests
pytest

# Nur Unit-Tests
pytest tests/unit/

# Nur Security-Tests
pytest tests/integration/security/

# Mit Ausgabe
pytest -v

# Mit Coverage
pytest --cov=shared --cov=control_center --cov=zone_sensor
```

Die Tests schreiben nie in das echte `data/` oder `logs/`: `tests/conftest.py` setzt `WAREHOUSE_DATA_DIR` und `WAREHOUSE_LOG_DIR` auf einen temporären Ordner, der nach dem Lauf gelöscht wird. Ein laufender Leitstand stört die Tests deshalb nicht, und ein Testlauf verändert keine Messdaten. Die MQTT-Tests brauchen Docker (eigener Test-Broker auf Port 18830).

### CI/CD-Kompatibilität

- Keine externen Abhängigkeiten außer Docker (für MQTT-Tests)
- Ohne Docker laufen 205 der 223 Tests; die 18 MQTT-Tests (eigener Test-Broker) brechen dann mit Fehler ab. Nur Unit-Tests ohne Docker: `pytest tests/unit/` (179 Tests)
- Reproduzierbare Umgebung via `pyproject.toml` und `requirements-dev.txt`

---

## Grenzen & Annahmen

### Demo-Umgebung

Dieses Projekt ist eine Lern- und Demonstrationsumgebung. Folgende Aspekte sind **nicht produktionsreif:**

**Secret Management:**
- Shared Secret liegt in Konfigurationsdateien (nicht verschlüsselt)
- Keine Schlüsselrotation
- Kein Hardware Security Module (HSM)

**Netzwerk-Security:**
- MQTT ohne TLS (lokal unverschlüsselt)
- Kein mTLS (Mutual TLS)
- Keine Broker-ACLs (Topic-basierte Zugriffskontrolle)

**Skalierbarkeit:**
- Ein-Zonen-Design (keine Multi-Tenancy)
- In-Memory Dedup-Cache (nicht persistent)
- Keine Datenbank für Langzeitarchivierung

### Technische Trade-offs

**HMAC statt asymmetrischer Kryptographie:**
- ✅ Performant, einfach zu implementieren
- ❌ Shared Secret muss auf beiden Seiten vorliegen
- ❌ Keine Forward Secrecy

**Payload nicht verschlüsselt:**
- ✅ Fokus auf Integrität (ausreichend für Demo)
- ❌ Telemetriedaten im Klartext übertragen
- Produktionsumgebung würde zusätzlich AES-GCM o.ä. benötigen

**Freshness Check erfordert Zeit-Synchronisation:**
- ✅ Einfacher Replay-Schutz
- ❌ Abhängig von NTP (Clock-Drift kann zu False Positives führen)

### Empfehlungen für Produktionsumgebung

Siehe [docs/security.md](docs/security.md) für detaillierte Empfehlungen:
- TLS/mTLS für MQTT
- Secret Management (KMS, Vault)
- PKI-basierte Authentifizierung
- Payload-Verschlüsselung (Encrypt-then-MAC)
- Rate Limiting schon am Broker bzw. im Netz (DoS-Schutz)
- Time-Series Database (InfluxDB)
- Monitoring & Alerting (Grafana, Prometheus)

---

## Weiterführende Dokumentation

- [Systemarchitektur](docs/architecture.md) — Detaillierte Architektur, Datenfluss, Modulstruktur
- [Sicherheitsmodell](docs/security.md) — Bedrohungsmodell, Kryptographie, Adaptive Security
- [Demo & Quickstart](docs/demo.md) — Installation, Demo-Szenarien, Troubleshooting
- [MQTT Interface](docs/mqtt-interface.md) — Envelope-Schema, Topic-Naming, QoS-Regeln
- [Glossar](docs/glossar.md) — Verbindliche Begriffe (Zonensensor, Leitstand, Zonen-ID …)
- [Entwicklungsprotokoll](docs/entwicklungsprotokoll/README.md) — Chronik der Entwicklung seit November 2025

---

## Technische Erkenntnisse aus diesem Projekt

Dieses Projekt war für mich eine praktische Übung im systematischen Denken über Softwarearchitektur.
Ich habe eine Telemetrie-Pipeline mit klar getrennten Komponenten (Zonensensor, Shared, Leitstand) entworfen und Datenflüsse bewusst strukturiert.

Während der Entwicklung musste ich technische Entscheidungen abwägen, zum Beispiel HMAC vs. asymmetrische Kryptografie oder MQTT vs. HTTP, und deren Auswirkungen verstehen.

Ein wichtiger Schwerpunkt war „Security by Design“: Signaturprüfung, Replay-Schutz, konsistente Serialisierung und Fail-Fast-Validierung sind bewusst Teil der Architektur.

Außerdem habe ich gelernt, KI nicht nur als Codegenerator zu nutzen, sondern als Werkzeug zur Analyse von Architekturentscheidungen und zur strukturierten Problemlösung.

Das Projekt diente vor allem dazu, praktische Erfahrung mit sicherer Datenübertragung, modularer Architektur und dem Einsatz von KI als Entwicklungspartner zu sammeln.

---

## Autor

**Oleg Skydan**
Student Wirtschaftsinformatik – Fachschule Wiesau

**Schwerpunkte:**
- Cybersecurity
- Embedded Systems
- Distributed Systems
- Secure Communication

---

## Lizenz

Dieses Projekt ist zu Lern- und Demonstrationszwecken erstellt.

---

*README aktualisiert: Februar 2026*
