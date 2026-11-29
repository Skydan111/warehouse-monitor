import json
import time as pytime
import pytest

from control_center.security.security_manager import SecurityManager


def write_policy(tmp_path, **overrides):
    """
    Schreibt eine minimale YAML-Policy nach tmp_path und gibt den Pfad zurück.
    So steuert der Test die Schwellen selbst (ohne Einfluss des echten configs/).
    """
    policy = {
        "window_seconds": 120,
        "max_fail_ratio": 0.4,
        "min_events_in_window": 10,
        "consecutive_fail_threshold": 5,
        "lockout_seconds": 60,
        "cooldown_seconds": 90,
        "action_during_lockout": "quarantine",
        "weights": {
            "invalid_signature": 1.0,
            "corrupt_payload": 0.6,
            "malformed_packet": 0.8,
        },
        "security_log_path": str(tmp_path / "logs" / "security.log"),
        "audit_log_path": str(tmp_path / "logs" / "security_audit.jsonl"),
    }
    policy.update(overrides)

    p = tmp_path / "policy.yaml"
    # Als echtes YAML schreiben (nicht als Zeichenkette):
    import yaml
    p.write_text(yaml.safe_dump(policy, sort_keys=False), encoding="utf-8")
    return str(p), policy


def read_audit_lines(audit_path):
    if not audit_path.exists():
        return []
    txt = audit_path.read_text(encoding="utf-8").strip()
    if not txt:
        return []
    return [json.loads(line) for line in txt.splitlines()]


@pytest.fixture
def sm(tmp_path):
    policy_path, _ = write_policy(tmp_path)
    mgr = SecurityManager(policy_path=policy_path)
    yield mgr
    # Datei sauber schließen, sonst Warnungen unter Windows/CI
    try:
        mgr._audit_fp.close()
    except Exception:
        pass


def test_policy_is_loaded_and_applied(tmp_path):
    policy_path, policy = write_policy(
        tmp_path,
        window_seconds=30,
        max_fail_ratio=0.25,
        min_events_in_window=3,
        consecutive_fail_threshold=2,
        lockout_seconds=7,
        cooldown_seconds=11,
        action_during_lockout="reject",
        weights={"invalid_signature": 2.0},
    )
    mgr = SecurityManager(policy_path=policy_path)
    try:
        assert mgr.window_seconds == 30.0
        assert mgr.max_fail_ratio == 0.25
        assert mgr.min_events_in_window == 3
        assert mgr.consecutive_fail_threshold == 2
        assert mgr.lockout_seconds == 7
        assert mgr.cooldown_seconds == 11
        assert mgr.action_during_lockout == "reject"
        assert mgr.weights["invalid_signature"] == 2.0
        assert mgr.security_log_path.endswith("security.log")
        assert mgr.audit_log_path.endswith("security_audit.jsonl")
    finally:
        try:
            mgr._audit_fp.close()
        except Exception:
            pass


def test_on_packet_before_verify_allows_when_not_locked(sm, tmp_path):
    meta = {"src": "unit-test", "packet_id": 1}
    assert sm.on_packet_before_verify(meta) is True

    audit_path = tmp_path / "logs" / "security_audit.jsonl"
    # Bei Freigabe wird kein Audit geschrieben – aktuelles Verhalten festhalten
    assert read_audit_lines(audit_path) == []


def test_on_packet_before_verify_blocks_and_audits_when_locked(sm, tmp_path, monkeypatch):
    # "Jetzt" festlegen
    t = 1000.0
    monkeypatch.setattr("control_center.security.security_manager.time.time", lambda: t)

    sm._lockout_until = t + 10  # Lockout aktiv

    meta = {"src": "unit-test", "packet_id": 2}
    assert sm.on_packet_before_verify(meta) is False

    audit_path = tmp_path / "logs" / "security_audit.jsonl"
    lines = read_audit_lines(audit_path)
    assert len(lines) == 1
    rec = lines[0]
    assert rec["event"] == "lockout_drop"
    assert rec["ok"] is False
    assert rec["reason"] == "lockout_active"
    assert rec["meta"] == meta


def test_consecutive_fails_trigger_lockout(tmp_path, monkeypatch):
    policy_path, _ = write_policy(
        tmp_path,
        consecutive_fail_threshold=3,
        min_events_in_window=999,      # damit der Ratio-Zweig nicht greift
        max_fail_ratio=0.0001,         # spielt hier keine Rolle
        lockout_seconds=50,
    )
    mgr = SecurityManager(policy_path=policy_path)
    try:
        t = 1000.0
        monkeypatch.setattr(
            "control_center.security.security_manager.time.time",
            lambda: t
        )

        meta = {"src": "unit-test"}
        mgr.on_verification_result(False, "invalid_signature", meta)
        mgr.on_verification_result(False, "invalid_signature", meta)
        assert mgr.is_locked() is False  # Schwelle 3 noch nicht erreicht

        mgr.on_verification_result(False, "invalid_signature", meta)
        assert mgr.is_locked() is True   # Lockout aktiv

        # nach dem Lockout wird der Zähler für Fehler in Folge zurückgesetzt
        assert mgr._consecutive_fail == 0
    finally:
        try:
            mgr._audit_fp.close()
        except Exception:
            pass


def test_weighted_fail_ratio_can_trigger_lockout(tmp_path, monkeypatch):
    # So eingestellt, dass die Ratio auslöst
    # und die Fehler in Folge NICHT.
    policy_path, _ = write_policy(
        tmp_path,
        consecutive_fail_threshold=999,
        min_events_in_window=4,
        max_fail_ratio=0.20,     # Lockout ab ratio >= 0.2 (Schwelle = max_fail_ratio)
        lockout_seconds=60,
        weights={"invalid_signature": 1.0},
    )
    mgr = SecurityManager(policy_path=policy_path)
    try:
        t = 2000.0
        monkeypatch.setattr("control_center.security.security_manager.time.time", lambda: t)

        meta = {"src": "unit-test"}

        # 4 Ereignisse: 2 Fehler + 2 ok => fail_w=2, total_w=4 => ratio=0.5
        mgr.on_verification_result(False, "invalid_signature", meta)
        mgr.on_verification_result(True, "ok", meta)
        mgr.on_verification_result(False, "invalid_signature", meta)
        mgr.on_verification_result(True, "ok", meta)

        assert mgr.is_locked() is True
    finally:
        try:
            mgr._audit_fp.close()
        except Exception:
            pass


def test_trim_window_removes_old_events(tmp_path, monkeypatch):
    policy_path, _ = write_policy(
        tmp_path,
        window_seconds=10,
        consecutive_fail_threshold=999,
        min_events_in_window=999,
    )
    mgr = SecurityManager(policy_path=policy_path)
    try:
        meta = {"src": "unit-test"}

        # Zeit 0..2: einige Ereignisse hinzufügen
        t = 0.0
        monkeypatch.setattr("control_center.security.security_manager.time.time", lambda: t)
        mgr.on_verification_result(True, "ok", meta)

        t = 2.0
        monkeypatch.setattr("control_center.security.security_manager.time.time", lambda: t)
        mgr.on_verification_result(True, "ok", meta)

        assert len(mgr._events) == 2

        # weit hinter das Fenster springen
        t = 25.0
        monkeypatch.setattr("control_center.security.security_manager.time.time", lambda: t)
        mgr.on_verification_result(True, "ok", meta)

        # nach dem Trim dürfen nur "frische" Ereignisse im Fenster bleiben
        # (genaue Anzahl hängt von border ab, die alten müssen aber weg sein)
        assert all(ev.ts >= (t - mgr.window_seconds) for ev in mgr._events)
    finally:
        try:
            mgr._audit_fp.close()
        except Exception:
            pass


def test_safe_meta_strips_sensitive_fields():
    from control_center.security.security_manager import SecurityManager as SM
    meta = {"hmac": "aaa", "secret": "bbb", "key": "ccc", "packet_id": 7, "src": "x"}
    safe = SM._safe_meta(meta)

    assert safe["hmac"] == "***"
    assert safe["secret"] == "***"
    assert safe["key"] == "***"
    assert safe["packet_id"] == 7
    assert safe["src"] == "x"


# ---------------------------------------------------------------- Schwelle der Fehlerrate

def _ratio_manager(tmp_path, **overrides):
    policy_path, _ = write_policy(
        tmp_path,
        consecutive_fail_threshold=999,   # nur die Ratio-Regel prüfen
        min_events_in_window=10,
        max_fail_ratio=0.4,
        cooldown_ratio_factor=0.5,
        weights={"invalid_signature": 1.0},
        **overrides,
    )
    return SecurityManager(policy_path=policy_path)


def _feed(mgr, fails, oks):
    meta = {"src": "unit-test"}
    for _ in range(oks):
        mgr.on_verification_result(True, "ok", meta)
    for _ in range(fails):
        mgr.on_verification_result(False, "invalid_signature", meta)


def test_threshold_equals_policy_value(tmp_path, monkeypatch):
    """Normalbetrieb: Schwelle ist genau max_fail_ratio (0,4), nicht das Doppelte."""
    monkeypatch.setattr("control_center.security.security_manager.time.time", lambda: 5000.0)
    with _ratio_manager(tmp_path) as mgr:
        assert mgr._ratio_threshold(5000.0) == pytest.approx(0.4)
        _feed(mgr, fails=3, oks=7)       # 30 % → kein Lockout
        assert mgr.is_locked() is False
        _feed(mgr, fails=1, oks=0)       # 4 von 11 = 36 % → kein Lockout
        assert mgr.is_locked() is False
        _feed(mgr, fails=1, oks=0)       # 5 von 12 = 42 % → Lockout
        assert mgr.is_locked() is True


def test_threshold_is_stricter_during_cooldown(tmp_path, monkeypatch):
    t = {"now": 6000.0}
    monkeypatch.setattr("control_center.security.security_manager.time.time", lambda: t["now"])
    with _ratio_manager(tmp_path, lockout_seconds=60, cooldown_seconds=90) as mgr:
        mgr._lockout_until = 6000.0 - 10          # Lockout vor 10 s beendet → Cooldown
        assert mgr._ratio_threshold(t["now"]) == pytest.approx(0.2)
        _feed(mgr, fails=3, oks=9)                # 25 %: normal kein Lockout, im Cooldown schon
        assert mgr.is_locked() is True


def test_cooldown_ends_after_cooldown_seconds(tmp_path):
    with _ratio_manager(tmp_path, cooldown_seconds=90) as mgr:
        mgr._lockout_until = 1000.0
        assert mgr._ratio_threshold(1000.0 + 89) == pytest.approx(0.2)
        assert mgr._ratio_threshold(1000.0 + 91) == pytest.approx(0.4)


def test_real_policy_values():
    """Werte der ausgelieferten Policy, wie in docs/security.md beschrieben."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[4]
    with SecurityManager(str(root / "configs" / "security_policy.yaml")) as mgr:
        assert (mgr.window_seconds, mgr.max_fail_ratio, mgr.min_events_in_window) == (120, 0.4, 10)
        assert (mgr.consecutive_fail_threshold, mgr.lockout_seconds, mgr.cooldown_seconds) == (5, 60, 90)
        assert mgr.cooldown_ratio_factor == 0.5
