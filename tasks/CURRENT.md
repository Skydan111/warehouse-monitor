# CURRENT.md – Aktuelle Aufgabenliste

Stand: 29.11.2026

Arbeitsweise: ein Block je Feature-Branch, Pull Request nach grünem Testlauf
und Live-Prüfung mit dem Raspberry Pi. Ältere Listen: `tasks/archive/`.

---

## Erledigt (November 2026)

| PR | Inhalt | Abgleich |
|---|---|---|
| #7 | Umbenennung CubeSat → Warehouse Monitor (zone_sensor, control_center, zone_id) | – |
| #8 | Geräteschlüssel nur aus `.env`, neuer Schlüssel; Mosquitto mit Anmeldung und ACL | 1–3, 8 |
| #9 | Prüfkette auf signierten Daten (Frische, Duplikat), MQTT-Fehler an den SecurityManager | 4–6, 15 |
| #10 | Paketrate je Zone, Wiederverbindung 1–30 s | 7, 9 |
| #11 | Dashboard: 429, Modell-Prüfsumme/503, nur 127.0.0.1, deutsche Oberfläche, „KI-generiert“, lokale Ressourcen | 10–13 |
| #12 | Tests isoliert von echten Daten (`WAREHOUSE_DATA_DIR`), Tests für prompt_builder und csv_reader | 14 |
| #13 | Angriffsskript für die Demo, Lockout-Schwelle wie in der Policy, Beispieldateien, GGUF-Export im Notebook, Dokumentation | 16, 17 |

---

## Offen

### Dokumentation (Projektarbeit)
- Abgleichliste gegen den finalen Code prüfen, offene Angaben `[OFFEN]` füllen
- Kapitel 4.4: Grenzen nach Verbindungsstörung (120 s, Paketrate 10/60 s, Werte bleiben auf dem Zonensensor)
- Dashboard-Maßnahmen und Beobachtungen zur Qualität der KI-Berichte ergänzen
- Hinweis: Grenzwerte 2–8 °C (Kühllager) → in der Demo im Raum immer Alarm

### Präsentation
- TODO-Stellen füllen: Anzahl Tests, Laufzeit M3, Quantisierung/Größe/Loss, Screenshot, Live-Angriff
- Folie KI: Modell gibt Zahlen nicht immer fehlerfrei wieder → Messwerte maßgeblich
- PDF als Reserve (Folien laden Schriften aus dem Internet)

### Bekannte Grenzen (bewusst nicht umgesetzt)
- Kein TLS für MQTT
- Ein gemeinsamer Geräteschlüssel, kein geregelter Wechsel
- Duplikat-Speicher nur im Arbeitsspeicher (Replay kurz nach Neustart möglich)
- Dashboard ohne Anmeldung (nur lokal erreichbar)
