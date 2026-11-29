"""Angriff für die Live-Demo: manipulierte oder wiederholte Messwerte senden.

Läuft auf dem Zonensensor (nur der Benutzer zone-01 darf laut ACL senden),
Aufruf über scripts/demo_attack.sh.

Angenommenes Angreifermodell: Der Angreifer kennt die Zugangsdaten des
Brokers (MQTT läuft ohne TLS, das Passwort kann im Netz mitgelesen werden),
aber NICHT den Geräteschlüssel: Der Schlüssel wird nie übertragen. Dieses
Skript benutzt den Schlüssel deshalb bewusst nicht; SENSOR_SECRET_HEX wird
beim Start aus der Umgebung entfernt.

Modi:
  tamper  echte, signierte Messung nehmen, Temperatur ändern, Signatur
          unverändert lassen und senden → Leitstand: REJECT_BAD_SIG
  replay  echte Messung unverändert erneut senden (neuer Umschlag)
          → Leitstand: DROP_DUPLICATE bzw. DROP_STALE

Mit --count 5 im Modus tamper löst der Leitstand einen Lockout aus:
Für 60 s landen auch echte Messwerte in data/quarantine/.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt

from shared.comm.envelope import EnvelopeV1, b64_from_bytes
from shared.comm.mqtt_auth import connect_rc_text, load_mqtt_credentials
from shared.comm.topics import telemetry_topic

PREFIX = "[demo_attack]"


def last_signed_line(path: Path) -> str:
    """Letzte Datenzeile der Telemetrie-Datei des Zonensensors (ohne Kopfzeile)."""
    lines = [l.strip() for l in path.read_text(encoding="utf-8").splitlines()]
    data = [l for l in lines if l and not l.lower().startswith("ts,")]
    if not data:
        raise SystemExit(f"{PREFIX} FEHLER: keine Messwerte in {path}")
    return data[-1]


def tamper(line: str, temperature_c: float) -> str:
    """Temperatur ersetzen, Signatur (letztes Feld) unverändert lassen."""
    parts = line.split(",")
    if len(parts) != 6:
        raise SystemExit(f"{PREFIX} FEHLER: unerwartetes Zeilenformat ({len(parts)} Felder)")
    parts[1] = f"{temperature_c:.2f}"
    return ",".join(parts)


def build_messages(line: str, mode: str, count: int, temperature_c: float) -> list[str]:
    # Zeile genau so wie der echte Publisher senden (unverändert), sonst
    # passt die Signatur auch bei der Wiederholung nicht mehr.
    signed = line
    if mode == "replay":
        return [signed] * count
    return [tamper(signed, temperature_c) for _ in range(count)]


def send(lines: list[str], zone_id: str, host: str, port: int, pause_s: float) -> None:
    creds = load_mqtt_credentials()
    client = mqtt.Client(client_id=f"demo-attack-{uuid.uuid4().hex[:8]}")
    client.username_pw_set(creds.username, creds.password)
    result: dict[str, int] = {}
    client.on_connect = lambda _c, _u, _f, rc: result.setdefault("rc", rc)
    client.connect(host, port, keepalive=30)
    client.loop_start()
    deadline = time.monotonic() + 10
    while "rc" not in result and time.monotonic() < deadline:
        time.sleep(0.05)
    if result.get("rc") != 0:
        client.loop_stop()
        raise SystemExit(f"{PREFIX} FEHLER: Anmeldung am Broker: {connect_rc_text(result.get('rc', -1))}")

    topic = telemetry_topic(zone_id)
    try:
        for i, line in enumerate(lines, start=1):
            env = EnvelopeV1(
                v="1",
                zone_id=zone_id,
                msg_type="telemetry",
                msg_id=str(uuid.uuid4()),
                ts_utc=EnvelopeV1.now_utc_iso(),
                qos=1,
                payload_b64=b64_from_bytes(line.encode("utf-8")),
            )
            client.publish(topic, payload=env.to_json(), qos=1).wait_for_publish(timeout=5)
            fields = line.split(",")
            print(f"{PREFIX} gesendet {i}/{len(lines)}: ts={fields[0]} temperatur={fields[1]} °C")
            if i < len(lines):
                time.sleep(pause_s)
    finally:
        client.loop_stop()
        client.disconnect()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Angriff für die Live-Demo")
    parser.add_argument("--mode", choices=["tamper", "replay"], default="tamper")
    parser.add_argument("--count", type=int, default=1, help="Anzahl Nachrichten (5 = Lockout)")
    parser.add_argument("--temperature", type=float, default=5.0,
                        help="gefälschte Temperatur in °C (Standard 5,0: Alarm verschleiern)")
    parser.add_argument("--file", type=Path,
                        default=Path(os.environ.get("TELEMETRY_FILE", "data/logs/telemetry.csv")))
    parser.add_argument("--pause", type=float, default=0.5, help="Sekunden zwischen Nachrichten")
    args = parser.parse_args(argv)

    # Der Angreifer kennt den Geräteschlüssel nicht – auch nicht versehentlich.
    os.environ.pop("SENSOR_SECRET_HEX", None)

    if args.count < 1:
        raise SystemExit(f"{PREFIX} FEHLER: --count muss mindestens 1 sein")

    line = last_signed_line(args.file)
    messages = build_messages(line, args.mode, args.count, args.temperature)
    real_temp = line.split(",")[1]
    if args.mode == "tamper":
        print(f"{PREFIX} Manipulation: echte Messung {real_temp} °C → {args.temperature:.2f} °C, "
              "Signatur unverändert (Schlüssel unbekannt)")
    else:
        print(f"{PREFIX} Wiederholung: echte Messung {real_temp} °C unverändert, neuer Umschlag")

    send(
        messages,
        zone_id=os.environ.get("ZONE_ID", "ZONE-01"),
        host=os.environ["MQTT_BROKER_HOST"],
        port=int(os.environ.get("MQTT_BROKER_PORT", "1883")),
        pause_s=args.pause,
    )
    print(f"{PREFIX} fertig. Ergebnis im Leitstand: logs/control_center_subscriber.log")
    return 0


if __name__ == "__main__":
    sys.exit(main())
