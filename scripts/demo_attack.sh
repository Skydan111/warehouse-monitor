#!/usr/bin/env bash
# Angriff für die Live-Demo (auf dem Zonensensor ausführen).
#
#   ./scripts/demo_attack.sh                     # 1 manipulierte Nachricht
#   ./scripts/demo_attack.sh --count 5           # 5 manipulierte → Lockout
#   ./scripts/demo_attack.sh --mode replay       # echte Nachricht wiederholen
#
# Lädt aus .env nur die Broker-Zugangsdaten; den Geräteschlüssel entfernt das
# Skript, bevor Python startet. Details: scripts/demo_attack.py
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# shellcheck source=lib/env.sh
source "$ROOT/scripts/lib/env.sh"
load_dotenv
unset SENSOR_SECRET_HEX
require_env MQTT_USERNAME MQTT_PASSWORD MQTT_BROKER_HOST

source .venv/bin/activate
export TELEMETRY_FILE="${TELEMETRY_FILE:-data/logs/telemetry.csv}"

exec python -u scripts/demo_attack.py "$@"
