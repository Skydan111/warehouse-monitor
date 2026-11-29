from pathlib import Path
import pytest

from control_center import receiver
from shared.crypto.hmac_sha256 import sign as hmac_sign


CSV_HEADER_STR = "ts,temperature_c,humidity_pct,pressure_hpa,mode,sig"
SECRET = "aabbccddeeff00112233445566778899"
from control_center import input_modes
from control_center import packet_pipeline



class SecmanSimple:
    """
    Ersatzobjekt für den Integrationstest:
    - bei locked=True blockiert on_packet_before_verify
    - nach der Prüfung werden die Ereignisse festgehalten
    """
    def __init__(self, locked=False, action="quarantine"):
        self.locked = locked
        self.action = action
        self.events = []
        self.before = 0

    def on_packet_before_verify(self, meta):
        self.before += 1
        return not self.locked

    def action_when_locked(self):
        return self.action

    def on_verification_result(self, ok, reason, meta):
        self.events.append((ok, reason, meta))


def patch_paths(monkeypatch, tmp_path: Path):
    raw = tmp_path / "data" / "raw" / "telemetry.csv"
    proc = tmp_path / "data" / "processed" / "telemetry.csv"
    rej = tmp_path / "data" / "rejected" / "telemetry.csv"

    monkeypatch.setattr(input_modes, "RAW_PATH", raw)
    monkeypatch.setattr(packet_pipeline, "PROC_PATH", proc)
    monkeypatch.setattr(packet_pipeline, "REJ_PATH", rej)

    return raw, proc, rej



def data_lines(path: Path):
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines and lines[0] == CSV_HEADER_STR:
        return lines[1:]
    return lines


def make_signed_line(payload: str) -> str:
    sig = hmac_sign(payload, SECRET)
    return f"{payload},{sig}"


def test_pipeline_ok_goes_to_processed(monkeypatch, tmp_path):
    raw, proc, rej = patch_paths(monkeypatch, tmp_path)

    # verify_with_env_key erhält payload_bytes und mac_hex
    def verify_with_env_key(payload_bytes: bytes, mac_hex: str) -> bool:
        payload = payload_bytes.decode("utf-8")
        return hmac_sign(payload, SECRET) == mac_hex

    monkeypatch.setattr(packet_pipeline, "verify_with_env_key", verify_with_env_key)

    payload = "2025-11-24T17:52:54Z,22.50,45.20,1013.20,NOMINAL"
    line = make_signed_line(payload)

    sec = SecmanSimple(locked=False)
    input_modes.ingest_raw_line(line)
    packet_pipeline.handle_line(line, secman=sec, source="it")

    assert data_lines(raw) == [line]
    assert data_lines(proc) == [line]
    assert data_lines(rej) == []
    assert sec.events and sec.events[0][0] is True


def test_pipeline_bad_sig_goes_to_rejected(monkeypatch, tmp_path):
    raw, proc, rej = patch_paths(monkeypatch, tmp_path)

    def verify_with_env_key(payload_bytes: bytes, mac_hex: str) -> bool:
        payload = payload_bytes.decode("utf-8")
        return hmac_sign(payload, SECRET) == mac_hex

    monkeypatch.setattr(packet_pipeline, "verify_with_env_key", verify_with_env_key)

    payload = "2025-11-24T17:52:54Z,22.50,45.20,1013.20,NOMINAL"
    line = f"{payload},WRONGSIG"

    sec = SecmanSimple(locked=False)
    input_modes.ingest_raw_line(line)
    packet_pipeline.handle_line(line, secman=sec, source="it")

    assert data_lines(raw) == [line]
    assert data_lines(proc) == []
    out = data_lines(rej)
    assert len(out) == 1
    assert "reason=invalid_signature" in out[0]
    assert sec.events and sec.events[0][0] is False


def test_pipeline_lockout_quarantines_before_verify(monkeypatch, tmp_path):
    raw, proc, rej = patch_paths(monkeypatch, tmp_path)

    # bei Lockout darf das Ergebnis der Prüfung keine Rolle spielen
    monkeypatch.setattr(packet_pipeline, "verify_with_env_key", lambda *_: True)

    payload = "2025-11-24T17:52:54Z,22.50,45.20,1013.20,NOMINAL"
    line = make_signed_line(payload)

    sec = SecmanSimple(locked=True, action="quarantine")
    qpath = tmp_path / "data" / "quarantine" / "telemetry.csv"

    input_modes.ingest_raw_line(line)
    packet_pipeline.handle_line(line, secman=sec, source="it", quarantine_path=qpath)

    assert data_lines(raw) == [line]
    assert data_lines(proc) == []
    assert data_lines(rej) == []
    q = data_lines(qpath)
    assert len(q) == 1
    assert "reason=lockout_active" in q[0]
    # verify_result darf nicht geschrieben werden, da vor der Prüfung abgebrochen wurde
    assert sec.events == []
