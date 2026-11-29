# Sicherheitsmodell

## Überblick

Das Sicherheitskonzept des Warehouse Monitors schützt die Datenintegrität und -authentizität auf der Kommunikationsstrecke zwischen Zonensensor und Leitstand.

Der Fokus liegt auf:
- **Integrität** — Erkennung von Manipulationen am Payload
- **Replay-Resistenz** — Verhinderung von Wiederholungsangriffen
- **Anomalie-Erkennung** — Adaptive Reaktion auf verdächtige Muster

**Teilweise abgedeckt:**
- Zugang zum Broker: Anmeldung mit Benutzer und Passwort, Zugriffsliste je Benutzer (ohne TLS, siehe unten)

**Nicht abgedeckt:**
- Vertraulichkeit (Payload ist nicht verschlüsselt)
- Unterscheidung der Endpunkte über den HMAC-Schlüssel (Shared Secret, kein PKI)
- Transport-Security (MQTT ohne TLS in Demo-Umgebung)

---

## Bedrohungsmodell

| Bedrohung | Beschreibung | Kontrolle | Layer |
|-----------|--------------|-----------|-------|
| **Payload-Manipulation** | Angreifer ändert Telemetriedaten während der Übertragung | HMAC-SHA256 Signaturprüfung | Application |
| **Replay-Angriffe** | Angreifer sendet alte Nachrichten erneut, auch in neuem Envelope | Freshness auf signiertem `ts` + Deduplication auf der Signatur | Application |
| **Duplicate Messages** | Netzwerk/Broker sendet Nachricht mehrfach (QoS 1) | Deduplication auf der Signatur (LRU Cache) | Application |
| **Wiederholte ungültige Versuche** | Angreifer sendet kontinuierlich ungültige Nachrichten | Adaptive Security (Lockout) | Application |
| **Malformed Packets** | Beschädigte oder absichtlich fehlerhafte Nachrichten | Schema-Validierung, Fehlerbehandlung | Application |
| **Unbefugter Zugriff auf den Broker** | Fremder Client sendet oder liest mit | Anmeldung, Passwort je Gerät, ACL je Benutzer | Broker |

**Nicht adressierte Bedrohungen (Demo-Scope):**
- Man-in-the-Middle (kein TLS)
- Side-Channel-Angriffe (z.B. Timing)
- DoS auf Broker-Ebene
- Physischer Zugriff auf Zonensensor/Leitstand

---

## HMAC-SHA256 Integritätsschutz

### Kryptographisches Verfahren

**Algorithmus:** HMAC-SHA256 (RFC 2104 + FIPS 180-4)

**Schlüssel:**
- Symmetrischer Shared Secret (hexadezimal kodiert)
- Länge: empfohlen ≥ 32 Bytes (256 Bit)
- Verteilung: manuell (Demo), später: Key Management Service

**Signatur-Erzeugung (Zonensensor):**
```python
payload = "ts,temp,hum,press,mode"
signature = hmac.new(key=secret, msg=payload.encode(), digestmod=hashlib.sha256).hexdigest()
# Ausgabe: 64 Hex-Zeichen
```

**Signatur-Verifikation (Leitstand):**
```python
expected_sig = hmac.new(key=secret, msg=payload.encode(), digestmod=hashlib.sha256).hexdigest()
is_valid = hmac.compare_digest(received_sig, expected_sig)  # Constant-time
```

### Signatur-Scope

Die Signatur wird über den **kanonischen Payload** berechnet:
```
ts,temperature_c,humidity_pct,pressure_hpa,mode
```

**Nicht signiert:**
- Envelope-Felder (msg_id, ts_utc, etc.) — Transport-Layer
- Die Signatur selbst

**Kanonische Form:**
- Exakte Feldanzahl (5 Felder)
- Komma-separiert, keine Leerzeichen
- Numerische Werte mit 2 Dezimalstellen (z.B. `23.50`)

### Angriffsvektoren und Schutz

| Angriff | Schutz |
|---------|--------|
| Payload-Änderung | Signatur wird ungültig → rejected/ |
| Signatur-Entfernung | Schema-Validierung erkennt fehlendes Feld → malformed |
| Signatur-Ersetzen (ohne Schlüssel) | HMAC-Verifikation schlägt fehl → rejected/ |
| Known-Plaintext | HMAC ist resistent (One-Way-Function) |
| Timing-Angriff auf Verify | `hmac.compare_digest()` ist constant-time |

---

## Geheimnisse und Broker-Zugang

### Geräteschlüssel

- Einzige Quelle: Umgebungsvariable `SENSOR_SECRET_HEX`, lokal aus `.env` geladen (`scripts/lib/env.sh`).
- Gelesen und geprüft nur in `shared/crypto/secret_env.py`: genau 64 Hex-Zeichen (32 Byte).
- Kein Vorgabewert, kein zweiter Variablenname, kein Rückfall auf eine Konfigurationsdatei.
- Fehlt der Schlüssel oder ist er ungültig, starten Zonensensor, Subscriber und Receiver nicht. Die Pipeline legt in diesem Fall auch keine Zeile als „malformed“ ab, sondern bricht ab: Ein Konfigurationsfehler ist kein Paketfehler.
- Der Wert erscheint in keiner Meldung, keinem Log und keinem Test. Tests erzeugen je Lauf einen eigenen Schlüssel (`secrets.token_hex(32)`).

### Broker-Anmeldung und Zugriffsliste

| Einstellung | Wert |
|-------------|------|
| Anonymer Zugang | aus (`allow_anonymous false`) |
| Passwortdatei | `configs/mosquitto/passwd`, nur Hashes, nicht versioniert |
| Zugriffsliste | `configs/mosquitto/acl`, versioniert |

| Benutzer | Darf |
|----------|------|
| `control_center` | `warehouse/v1/+/telemetry` lesen, nichts senden |
| `zone-01` | nur `warehouse/v1/ZONE-01/telemetry` schreiben, nichts lesen |

Die Clients lesen `MQTT_USERNAME` und `MQTT_PASSWORD` aus der Umgebung (`shared/comm/mqtt_auth.py`), ohne Vorgabewerte. Lehnt der Broker die Anmeldung ab (CONNACK 4 oder 5), beenden sich Subscriber und Publisher mit Code 2. Ein erneuter Versuch würde falsche Zugangsdaten nicht beheben.

Ohne TLS gehen Benutzername und Passwort im Klartext über das Netz. Die Anmeldung schützt vor zufälligem Zugriff, nicht vor einem Angreifer, der das Netz mitschneidet.

**Warnung beim Start des Brokers:** Mosquitto 2.0.18 meldet `File /mosquitto/config/acl has world readable permissions. Future versions will refuse to load this file.` (davor `chown: … Read-only file system`). Die Zugriffsliste enthält keine Geheimnisse, nur Benutzernamen und Topics, ist ohnehin im Repository sichtbar und wird schreibgeschützt in den Container eingebunden; Git speichert keine Leserechte, deshalb lässt sich `chmod 0700` nicht dauerhaft versionieren. Die Warnung ist daher unkritisch. Das Image ist auf `eclipse-mosquitto:2.0.18` festgelegt; vor einem Wechsel auf eine neuere Version muss die ACL-Datei mit eingeschränkten Rechten bereitgestellt werden (z. B. von `scripts/mqtt_provision.sh` wie die Passwortdatei).

### Erzeugen und Wechseln der Geheimnisse

`scripts/mqtt_provision.sh <IP des Leitstands>` läuft auf dem Leitstand und erzeugt in einem Schritt:

- einen neuen Geräteschlüssel,
- je ein zufälliges Passwort für `control_center` und `zone-01`,
- `.env` (Leitstand), `.env.zone-01` (für den Zonensensor) und die gehashte Passwortdatei.

Alle Dateien erhalten die Rechte 600. Kein Wert wird ausgegeben. Vorhandene Dateien werden nur mit `--force` überschrieben; damit ist das Skript zugleich der Ablauf für einen Schlüsselwechsel.

### Kompromittierter Schlüssel

Bis November 2026 stand ein Geräteschlüssel im Repository: in `configs/control_center.json`, als Vorgabewert in `scripts/control_center_start.sh` und in einem Test. Er bleibt im Git-Verlauf sichtbar. Löschen aus der aktuellen Version reicht deshalb nicht. Der Schlüssel gilt als bekannt und wurde auf allen Geräten durch einen neuen ersetzt.

---

## Prüfkette und Anti-Replay im MQTT-Empfang

### Reihenfolge

Implementiert in `control_center/mqtt_subscriber.py` (`process_message`):

| Schritt | Prüfung | Bei Fehler | Zählt für Lockout |
|---------|---------|------------|-------------------|
| 1 | Envelope: JSON, `v == "1"`, Pflichtfelder, `zone_id` = eigene Zone, `msg_type == "telemetry"` | verwerfen, `malformed_packet` | ja (0,8) |
| 2 | Paketrate der Zone: höchstens 10 Nachrichten in 60 s (gleitendes Fenster) | verwerfen, Audit `rate_limited` (gesammelt) | nein |
| 3 | Nutzlast: Base64 (streng), UTF-8 | verwerfen, `corrupt_payload` | ja (0,6) |
| 3 | Nutzlast: 6 Felder, Zahlen lesbar | *rejected*, `malformed_packet` | ja (0,8) |
| 4 | HMAC-Signatur | *rejected*, `invalid_signature` | ja (1,0) |
| 5 | Frische: **signierter** `ts` ± 120 s | verwerfen, Audit `stale` | nein |
| 6 | Duplikat: **Signatur** bereits gesehen | verwerfen, Audit `duplicate` | nein |
| 7 | Lockout aktiv | *quarantine* | – |
| 8 | – | *processed* | – |

Jede dekodierbare Nutzlast wird vor Schritt 4 unverändert in `data/raw/` abgelegt (Eingangsspur für die Forensik). Nachrichten, die Schritt 2 verwirft, erreichen diese Stelle nicht.

### Warum auf signierten Daten

Die Felder des Envelopes (`msg_id`, `ts_utc`, `zone_id`) sind nicht signiert. Eine frühere Version prüfte Frische an `ts_utc` und Duplikate an `msg_id`. Ein Angreifer konnte eine mitgeschnittene Nutzlast in einen neuen Envelope mit neuer `msg_id` und neuer Zeit legen; beide Prüfungen hätten nichts bemerkt.

Jetzt werden der Zeitstempel `ts` aus der signierten Nutzlast und die Signatur selbst verwendet. Beides kann ein Angreifer nicht ändern, ohne dass Schritt 4 fehlschlägt.

### Warum die Signatur vor Frische und Duplikat

- Der Duplikat-Speicher soll nur echte Nachrichten enthalten. Sonst könnte ein Angreifer ihn mit erfundenen Einträgen füllen und echte Einträge verdrängen.
- Eine gefälschte, zugleich veraltete Nachricht wird als `invalid_signature` gezählt und nicht als harmloses `stale` verworfen.

### Duplikat-Speicher

- Schlüssel: Signatur der Nutzlast, normalisiert wie bei der Signaturprüfung (Leerzeichen am Rand entfernt). Eine Schreibvariante, die die Prüfung besteht, gilt damit nicht als neue Nachricht.
- Ein gemeinsamer Speicher für alle Zonen: `zone_id` ist nicht signiert und darf den Speicher nicht aufteilen.
- Größe: 500 Einträge (`DEDUP_CACHE_SIZE`), der älteste fällt heraus. Bei einer Nachricht pro Minute reicht das weit über das Frischefenster von 120 Sekunden hinaus.

### Warum `stale` und `duplicate` nicht für den Lockout zählen

- Bei QoS 1 darf der Broker eine Nachricht mehrfach zustellen.
- Nach einer Verbindungsstörung sendet der Zonensensor ältere Messwerte nach.

Beides ist kein Angriff. Würden diese Fälle zählen, könnte eine kurze Netzstörung einen Lockout auslösen. Sie werden über `SecurityManager.on_dropped()` im Security- und Audit-Log festgehalten.

### Paketrate je Zone (Schritt 2)

Implementiert in `control_center/mqtt_guard.py` (`RateLimiter`).

- **Grenze:** höchstens 10 Nachrichten je Zone in 60 Sekunden, gleitendes Fenster. Der Zonensensor sendet eine Nachricht pro Minute; die Grenze lässt das Zehnfache zu. Einstellbar über `RATE_LIMIT_MAX_MESSAGES` und `RATE_LIMIT_WINDOW_SECONDS` (`scripts/control_center_start.sh`).
- **Vor der Signaturprüfung:** Bei einer Flut soll der Leitstand weder HMAC rechnen noch nach `data/` schreiben. Verworfene Nachrichten werden nicht dekodiert, nicht geprüft und nicht abgelegt.
- **Gezählt werden nur durchgelassene Nachrichten.** Eine anhaltende Flut verlängert das Fenster nicht: Spätestens 60 Sekunden nach der letzten durchgelassenen Nachricht kommt ein echter Messwert wieder durch.
- **Zählt nicht für den Lockout.** Sonst könnte jeder, der auf das Topic der Zone schreiben darf, mit einer Flut die Zone sperren. Gefälschte Nachrichten, die durch die Grenze kommen, werden in Schritt 4 wie bisher als `invalid_signature` gezählt.
- **Gesammelte Meldung:** höchstens ein Eintrag `rate_limited` je Fenster im Security- und Audit-Log (`SecurityManager.on_dropped()`), mit Anzahl (`count`) und Grenze (`limit`). Die erste Verwerfung wird sofort gemeldet, die weiteren frühestens ein Fenster später. Das Log wächst bei einer Flut nicht mit.
- **Begrenzter Speicher:** je Zone höchstens 10 Zeitstempel, höchstens 64 Zonen.

Die Zone wird hier aus dem (unsignierten) Envelope gelesen. Das ist vertretbar, weil Schritt 1 nur die eigene Zone durchlässt und die Broker-ACL das Topic an den Benutzer `zone-01` bindet.

**Grenzen:**
- Wer die Zugangsdaten von `zone-01` hat, kann mit einer Flut echte Messwerte innerhalb eines Fensters verdrängen (Verfügbarkeit). Die Grenze schützt den Leitstand, nicht die Zone.
- Nach einer längeren Verbindungsstörung sendet der Zonensensor gepufferte Nachrichten auf einmal. Ab der elften innerhalb von 60 Sekunden werden sie verworfen, noch bevor ihre Frische geprüft wird. Die Werte bleiben in der CSV-Datei auf dem Zonensensor erhalten (siehe *Grenzen & Annahmen*).

## Verbindungsaufbau und Wiederverbindung

Implementiert in `shared/comm/mqtt_reconnect.py`, genutzt von Leitstand-Subscriber und Zonensensor-Publisher.

- **Wartezeit zwischen Versuchen:** 1 Sekunde, verdoppelt bis höchstens 30 Sekunden (`reconnect_delay_set(1, 30)`; paho-Standard wären 120 Sekunden).
- **Erster Verbindungsaufbau wird wiederholt** (`connect_async`): Startet ein Client vor dem Broker, etwa direkt nach `docker compose up -d`, wartet er, statt sich mit `ConnectionRefusedError` zu beenden.
- **Abo nach Wiederverbindung:** Der Subscriber setzt das Abo in `on_connect` bei jeder Verbindung neu.
- **Puffer im Zonensensor:** Ohne Verbindung hält paho QoS-1-Nachrichten im Arbeitsspeicher und sendet sie nach der Wiederverbindung. Die Ausgabe lautet dann `QUEUED (offline)` statt `TX`.
- **Abgelehnte Anmeldung** (CONNACK 4/5) wird nicht wiederholt: Beide Clients beenden sich mit Code 2.
- Verbindungsverlust und nicht erreichbarer Broker erscheinen im Log des jeweiligen Clients, ohne Zugangsdaten.

### Beispiel

1. Angreifer schneidet eine gültige Nachricht mit (signierter `ts` = 10:00:05).
2. 10:00:40: Er sendet dieselbe Nutzlast in einem neuen Envelope (neue `msg_id`, neue Zeit).
   - Signatur: gültig
   - Frische: OK (35 s)
   - Duplikat: **Signatur bereits gesehen → verworfen**
3. 10:10:00: Erneuter Versuch.
   - Frische: **signierter `ts` 10 Minuten alt → verworfen**

---

## Adaptive Security (Lockout-Mechanismus)

### Motivation

Bei normalem Betrieb sind gelegentliche fehlerhafte Nachrichten akzeptabel (Netzwerkfehler, Hardware-Glitches).

**Aber:** Wiederholte, konsistente Fehler deuten auf:
- Aktiven Angriff (z.B. Brute-Force auf Signatur)
- Kompromittierter Zonensensor
- Fehlkonfiguration

**Adaptive Security** reagiert dynamisch auf Fehlermuster.

---

### Gleitendes Zeitfenster

Der `SecurityManager` merkt sich die Ergebnisse der Signaturprüfung der letzten `window_seconds` (120 s). Ältere Ereignisse fallen heraus. Veraltete Nachrichten, Duplikate und die Paketrate werden nicht eingetragen (siehe oben).

---

### Gewichtete Fehlertypen

| Ereignis | Gewicht | Begründung |
|---|---|---|
| gültige Nachricht | 1.0 | Grundlage der Quote |
| `invalid_signature` | 1.0 | Kritisch: HMAC ungültig → mögliche Manipulation |
| `malformed_packet` | 0.8 | Struktureller Fehler, ungewöhnlich |
| `corrupt_payload` | 0.6 | Beschädigte Nutzlast, eher Kanalproblem |

**Gewichtete Fehlerquote** = Summe der Fehlergewichte ÷ Summe aller Gewichte im Fenster.

---

### Lockout-Schwellwerte

Ein Lockout wird ausgelöst, wenn eine der beiden Regeln greift:

1. **Folge-Fehler:** `consecutive_fail_threshold: 5` fehlerhafte Pakete direkt hintereinander.
2. **Fehlerquote:** mindestens `min_events_in_window: 10` Ereignisse im Fenster und gewichtete Fehlerquote ≥ `max_fail_ratio: 0.4` (40 %).

**Cooldown:** In den `cooldown_seconds: 90` nach dem Ende eines Lockouts gilt eine strengere Schwelle: `max_fail_ratio × cooldown_ratio_factor` = 0,4 × 0,5 = **0,2**. Wer gerade einen Lockout ausgelöst hat, bekommt weniger Vertrauen.

---

### Lockout-Verhalten

- **Dauer:** `lockout_seconds: 60`, danach endet der Lockout von selbst.
- **MQTT-Empfang:** Die Signatur wird weiterhin geprüft (Fehler landen in `data/rejected/`); **gültige** Nachrichten werden während des Lockouts nicht übernommen, sondern in `data/quarantine/` abgelegt (`action_during_lockout: "quarantine"`).
- **Audit-Log:** `lockout_enabled` beim Auslösen, `lockout_drop` für jede Nachricht während des Lockouts.
- **Zweck:** Während eines erkannten Angriffs gelangt nichts ungeprüft in die Betriebsdaten; die Quarantäne bleibt zur späteren Prüfung erhalten.

---

### Beispiel-Szenario (Live-Demo, `scripts/demo_attack.sh --count 5`)

| Zeit | Ereignis | Ergebnis | Lockout? |
|---|---|---|---|
| 10:00:00 | echte Messung | processed | nein |
| 10:00:10 – 10:00:12 | 5 × manipulierte Temperatur, Signatur alt | rejected (`invalid_signature`) | nach der 5.: **ja** |
| 10:01:00 | echte Messung | **quarantine** | ja |
| 10:01:11 | Lockout endet | | nein |
| 10:02:00 | echte Messung | processed | nein (Cooldown bis 10:02:41, Schwelle 20 %) |

---

## Dashboard und KI-Analyse

Das Dashboard (`dashboard/`) liest nur verifizierte Daten aus `data/processed/`. Es ist kein Teil der Prüfkette, aber eine eigene Angriffsfläche.

| Maßnahme | Umsetzung | Schützt gegen |
|---|---|---|
| Nur lokal erreichbar | `scripts/dashboard_start.sh` startet uvicorn fest auf `127.0.0.1` | Zugriff aus dem Netz auf Messwerte und `/analyse` |
| Keine Geheimnisse im Dashboard | das Startskript lädt die `.env` nicht | Abfluss von Geräteschlüssel oder Broker-Passwort über das Dashboard |
| Eine Analyse gleichzeitig | zweite Anfrage an `/analyse` erhält sofort `429` mit `Retry-After: 30`, statt zu warten | Blockieren des Rechners durch viele Analyse-Anfragen |
| Prüfsumme des Modells | SHA-256 der Datei `models/warehouse_model.gguf` wird beim Start mit `models/warehouse_model.gguf.sha256` verglichen (Vorrang: Umgebungsvariable `MODEL_SHA256`); erst danach wird geladen | beschädigte, unvollständig kopierte oder vertauschte Modelldatei |
| Fail-secure beim Modell | fehlt das Modell, stimmt die Prüfsumme nicht oder scheitert das Laden, antwortet `/analyse` mit `503` und dem Grund; das Monitoring läuft weiter | stilles Weiterarbeiten mit falschem Modell |
| Analyse nur mit aktuellen Daten | `409`, wenn die letzte Messung älter als 5 Minuten ist oder weniger als 10 Messpunkte vorliegen | Bericht auf veralteter Grundlage |
| Kennzeichnung | jeder Bericht trägt „KI-generiert“ und den Hinweis, dass die Messwerte maßgeblich sind | Verwechslung von Modelltext mit Messwerten |
| Kein HTML aus Daten | Messwerte und Modelltext gelangen nur als Text ins DOM, nie als HTML | Einschleusen von HTML/JavaScript über den Modelltext |
| Keine externen Ressourcen | Chart.js und Schriften liegen in `dashboard/frontend/vendor/` | Weitergabe der IP-Adresse an CDN/Google Fonts (DSGVO), Ausfall ohne Internet, ausgetauschte Bibliothek auf dem CDN |

### Antwortcodes von `/analyse`

| Code | Bedeutung |
|---|---|
| `200` | Bericht erzeugt |
| `409` | Analyse bewusst verweigert: keine, zu wenige oder veraltete Daten |
| `429` | es läuft bereits eine Analyse |
| `503` | KI-Modell nicht verfügbar: Datei fehlt, Prüfsumme falsch oder Laden gescheitert |

### Prüfsumme nach neuem Modell-Export

Wird das Modell neu exportiert, muss die Prüfsummendatei angepasst und committet werden, sonst bleibt die Analyse mit `503` gesperrt:

```bash
cd models && shasum -a 256 warehouse_model.gguf > warehouse_model.gguf.sha256
```

---

## Konfiguration

Sicherheitsparameter stehen in `configs/security_policy.yaml` (Auszug):

```yaml
window_seconds: 120
max_fail_ratio: 0.4
min_events_in_window: 10
consecutive_fail_threshold: 5
lockout_seconds: 60
cooldown_seconds: 90
cooldown_ratio_factor: 0.5

weights:
  invalid_signature: 1.0
  corrupt_payload:   0.6
  malformed_packet:  0.8

action_during_lockout: "quarantine"
```

Die Prüfkette des MQTT-Empfangs wird über Umgebungsvariablen eingestellt (`scripts/control_center_start.sh`): `MAX_SKEW_SECONDS=120`, `DEDUP_CACHE_SIZE=500`, `RATE_LIMIT_MAX_MESSAGES=10`, `RATE_LIMIT_WINDOW_SECONDS=60`.

---

## Audit-Logging

Alle sicherheitsrelevanten Ereignisse werden protokolliert. Die Log-Dateien liegen in `logs/` des Projekts; mit `WAREHOUSE_LOG_DIR` lässt sich ein anderer Ordner wählen (die Tests nutzen das, damit echte Logs unberührt bleiben). Messdaten liegen entsprechend in `data/` bzw. `WAREHOUSE_DATA_DIR`.

### Human-Readable Log (`logs/security.log`)

```
2026-02-25 15:20:05 [WARNING] Invalid signature detected. msg_id=abc123
2026-02-25 15:20:12 [CRITICAL] Lockout triggered. consecutive_fails=5
```

### Machine-Readable Log (`logs/security_audit.jsonl`)

```json
{"ts": "2026-02-25T15:20:05Z", "event": "invalid_signature", "msg_id": "abc123", "zone_id": "ZONE-01"}
{"ts": "2026-02-25T15:20:12Z", "event": "lockout_triggered", "reason": "consecutive_fails", "count": 5}
```

**Stripped Metadata:**
- Keine Secrets (HMAC-Schlüssel)
- Keine vollständigen Payloads
- Nur Event-Typ, IDs, Timestamps

---

## Grenzen & Annahmen

### Demo-Umgebung

**Nicht produktionsreif:**
- Ein gemeinsamer Schlüssel für alle Geräte, im Klartext in einer lokalen `.env`
- Schlüsselwechsel nur von Hand (`scripts/mqtt_provision.sh --force`), kein regelmäßiger Wechsel
- Kein Hardware Security Module (HSM)
- Keine TLS/mTLS auf MQTT, Broker-Passwörter im Klartext auf dem Netz
- Kein zentrales Secret Management

### HMAC-Limitierungen

**Integrität, nicht Vertraulichkeit:**
- HMAC schützt gegen Manipulation
- Payload ist **nicht verschlüsselt**
- Telemetriedaten sind im Klartext übertragen

**Shared Secret:**
- Symmetrisch: Beide Seiten kennen Schlüssel
- Kompromittierung einer Seite → gesamtes System unsicher
- Keine Forward Secrecy

### Replay-Schutz

**Time-Sync-Abhängigkeit:**
- Freshness Check erfordert synchrone Uhren (NTP auf Zonensensor und Leitstand)
- Falsche Uhrzeit auf einem Gerät → echte Nachrichten werden als `stale` verworfen

**Neustart des Leitstands:**
- Der Duplikat-Speicher liegt nur im Arbeitsspeicher
- Nach einem Neustart wird eine Nachricht, deren signierter `ts` jünger als 120 Sekunden ist, erneut angenommen

**Nachgesendete Messwerte:**
- Messwerte, die nach einer Verbindungsstörung mehr als 120 Sekunden alt ankommen, werden verworfen
- Kommen nach einer Störung mehr als 10 gepufferte Nachrichten innerhalb von 60 Sekunden an, verwirft die Paketrate den Rest, noch vor der Frischeprüfung
- In beiden Fällen bleiben die Werte in der CSV-Datei auf dem Zonensensor erhalten und können von dort manuell ausgewertet werden

**Weitere Eingänge:**
- Der Weg über die Kommandozeile (`receiver.py --file`) prüft nur die Signatur, nicht Frische und Duplikate

### Dashboard

**Prüfsumme statt Signatur:**
- Die Prüfsumme erkennt beschädigte oder vertauschte Modelldateien
- Gegen einen Angreifer mit Schreibzugriff auf den Rechner schützt sie nicht: Er kann Modell und Prüfsummendatei gemeinsam ersetzen
- Schutz dagegen wäre eine digitale Signatur des Modells (nicht umgesetzt)

**Keine Anmeldung:**
- Das Dashboard hat keine Benutzeranmeldung; der Schutz beruht allein darauf, dass es nur auf `127.0.0.1` lauscht
- Jeder Benutzer und jedes Programm auf dem Leitstand-Rechner kann es aufrufen

### Adaptive Security

**Fehlalarme:**
- Ein defekter Zonensensor, der viele kaputte Pakete sendet, kann einen Lockout auslösen
- Echte Messwerte landen dann 60 Sekunden lang in der Quarantäne und müssen von Hand geprüft werden

**Ein Lockout für alle Zonen:**
- Der Lockout gilt für den ganzen Leitstand, nicht je Zone: Ein Angriff auf eine Zone hält auch die Werte der anderen Zonen an

---

## Security Testing

### Test Coverage

| Angriff / Fehler | Erwartung | Tests |
|---|---|---|
| Manipulierte Nutzlast, Signatur alt | rejected, `invalid_signature` | `integration/security/test_mqtt_tampering.py`, `test_security_attacks.py`, `test_demo_attack.py` |
| Replay derselben Nutzlast in neuem Umschlag | `DROP_DUPLICATE` (Signatur-Cache) | `integration/security/test_mqtt_replay.py`, `unit/control_center/test_mqtt_processing.py` |
| Alte Nachricht (signierter `ts` außerhalb ±120 s) | `DROP_STALE` | `unit/control_center/test_mqtt_processing.py`, `test_mqtt_guard.py` |
| Flut von Nachrichten | Paketrate vor HMAC, nichts auf der Platte | `unit/control_center/test_mqtt_processing.py` |
| Kaputter Umschlag oder Nutzlast | verworfen, an den SecurityManager gemeldet | `unit/control_center/test_mqtt_processing.py`, `integration/security/` |
| Gehäufte Fehler | Lockout, gültige Werte in Quarantäne; Schwelle 0,4 bzw. 0,2 im Cooldown | `unit/control_center/security/test_security_manager.py`, `integration/security/test_demo_attack.py` |
| Broker ohne oder mit falschem Passwort, falsches Topic | abgelehnt (CONNACK 5) bzw. ACL sperrt | `integration/security/test_mqtt_auth.py` |
| Fehlender oder ungültiger Schlüssel | Start verweigert | `integration/control_center/test_key_fail_secure.py` |
| Beschädigtes Modell, parallele Analysen | `503` bzw. `429` | `unit/dashboard/` |

### Test-Strategie

- Getestet wird dort, wo ein Fehler den Schutz bricht oder unbemerkt bliebe; Angriffe sind als Tests formuliert
- MQTT-Tests laufen gegen einen eigenen Test-Broker (Port 18830) mit derselben Konfiguration und ACL wie im Betrieb
- Tests schreiben in einen temporären Datenordner (`tests/conftest.py`), nie in das echte `data/`

---

## Empfehlungen für Produktionsumgebung

### Kurzfristig (Quick Wins)

1. **TLS für MQTT**
   - Broker mit TLS-Zertifikat
   - Client-seitige Zertifikatsvalidierung

2. **Secret Management**
   - Umgesetzt: Secrets nur aus Umgebungsvariablen bzw. lokaler `.env`, Wechsel per Skript
   - Offen: Schlüsseltresor, regelmäßige Rotation, Schlüssel je Gerät

3. **Monitoring & Alerting**
   - Security-Events in SIEM
   - Alarm bei Lockout

### Mittelfristig

4. **mTLS (Mutual TLS)**
   - Client-Zertifikate für Zonensensoren
   - Broker prüft Client-Identität

5. **Rate Limiting**
   - Umgesetzt: Leitstand begrenzt je Zone auf 10 Nachrichten in 60 s, vor der Signaturprüfung
   - Offen: Begrenzung schon am Broker oder im Netz, damit eine Flut den Leitstand gar nicht erst erreicht

6. **Key Rotation**
   - Regelmäßiger HMAC-Schlüsselwechsel
   - Unterstützung für Schlüssel-Versioning

### Langfristig

7. **PKI-basierte Authentifizierung**
   - Asymmetrische Kryptographie (z.B. Ed25519)
   - Zertifikatsketten

8. **Payload-Verschlüsselung**
   - AES-GCM für Vertraulichkeit
   - Zusätzlich zu HMAC (Encrypt-then-MAC)

9. **Hardware Security Module (HSM)**
   - Schlüssel verlassen nie HSM
   - FIPS 140-2/3 Compliance

---

*Letzte Aktualisierung: November 2026*
