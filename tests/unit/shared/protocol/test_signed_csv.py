import pytest

from shared.protocol.signed_csv import (
    format_signed_line,
    parse_signed_line,
    verify_signed_line,
)
from shared.protocol.telemetry_csv import TelemetryUnsigned, format_payload
from shared.crypto.hmac_sha256 import sign as hmac_sign


SECRET = "aabbccddeeff00112233445566778899"

def test_parse_signed_line_ts_is_string():
    u = make_unsigned()
    line = format_signed_line(u, SECRET)
    parsed = parse_signed_line(line)
    assert isinstance(parsed.unsigned.ts, str)

def make_unsigned():
    # Felder wie in TelemetryUnsigned (shared/protocol/telemetry_csv.py)
    return TelemetryUnsigned(
        ts="1700000000",
        temperature_c=21.5,
        humidity_pct=45.2,
        pressure_hpa=1013.2,
        mode="NOMINAL",
    )


def test_format_signed_line_has_6_fields_and_valid_sig():
    u = make_unsigned()
    line = format_signed_line(u, SECRET)

    parts = line.split(",")
    assert len(parts) == 6

    payload = ",".join(parts[:5])
    sig = parts[5]
    assert sig == hmac_sign(payload, SECRET)


def test_parse_signed_line_roundtrip_unsigned_fields():
    u = make_unsigned()
    line = format_signed_line(u, SECRET)

    parsed = parse_signed_line(line)
    assert parsed.unsigned == u
    assert isinstance(parsed.sig, str)
    assert len(parsed.sig) == 64


def test_verify_signed_line_accepts_valid_line():
    u = make_unsigned()
    line = format_signed_line(u, SECRET)
    assert verify_signed_line(line, SECRET) is True


def test_verify_signed_line_rejects_tampered_payload():
    u = make_unsigned()
    line = format_signed_line(u, SECRET)

    # Ein Zeichen in der Nutzlast ändern
    tampered = line.replace("21.5", "21.6", 1)
    assert verify_signed_line(tampered, SECRET) is False


def test_verify_signed_line_rejects_wrong_secret():
    u = make_unsigned()
    line = format_signed_line(u, SECRET)

    wrong_secret = "deadbeefdeadbeefdeadbeefdeadbeef"
    assert verify_signed_line(line, wrong_secret) is False


def test_parse_signed_line_raises_on_wrong_field_count():
    with pytest.raises(ValueError):
        parse_signed_line("a,b,c")  # eindeutig keine 6 Felder


def test_verify_uses_canonical_payload_from_parsed_unsigned():
    """
    Zentraler Test der Semantik: verify prüft nicht den "Rohtext der Zeile",
    sondern die kanonische Nutzlast aus parse_payload + format_payload.

    Festgehalten, damit die Bedeutung von verify() nicht versehentlich geändert wird.
    """
    u = make_unsigned()
    canonical_payload = format_payload(u)
    canonical_sig = hmac_sign(canonical_payload, SECRET)

    # Zeile mit denselben Werten in anderer Schreibweise (zusätzliche Nullen),
    # die parse_payload liest und in die kanonische Form bringt.
    funky_line = f"{u.ts},21.500,45.200,1013.200,{u.mode},{canonical_sig}"

    # Erwartet: True, weil format_payload die Werte wieder in canonical_payload umwandelt.
    assert verify_signed_line(funky_line, SECRET) is True
