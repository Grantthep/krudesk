"""Pure-logic tests (no database)."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy.engine import make_url

from app.config import Settings
from app.invoicing import display_status
from app.models import Invoice
from app.promptpay import build_payload, crc16, normalize_id
from app.schedule import days_matching, today_bkk


def test_crc16_ccitt_false_check_value():
    assert crc16(b"123456789") == 0x29B1  # standard check value for CRC-16/CCITT-FALSE


def test_promptpay_payload_matches_reference():
    # Test vectors from the reference `promptpay-qr` library (dtinth/promptpay-qr, index.test.js).
    p = "00020101021"
    assert build_payload("080-123-4567") == (
        p + "129370016A000000677010111011300668012345675802TH530376463046197"
    )
    assert build_payload("1111111111111") == (
        p + "129370016A000000677010111021311111111111115802TH530376463047B5A"
    )
    assert build_payload("0123456789012") == (
        p + "129370016A000000677010111021301234567890125802TH530376463040CBD"
    )
    assert build_payload("000-000-0000", 422) == (
        p + "229370016A000000677010111011300660000000005802TH530376454044.226304E469"
    )


def test_promptpay_tax_id_uses_tag_02():
    payload = build_payload("0105556123456", 150000)
    assert "0213" + "0105556123456" in payload
    assert "54071500.00" in payload


def test_promptpay_id_validation():
    assert normalize_id("081 234 5678") == "0812345678"
    for bad in ["12345", "8123456789", "abcdefghij", "01055561234567"]:
        with pytest.raises(ValueError):
            normalize_id(bad)


def test_today_in_bangkok_crosses_midnight_before_utc():
    # 18:30 UTC on Jan 1 is already 01:30 on Jan 2 in Bangkok (UTC+7).
    assert today_bkk(datetime(2026, 1, 1, 18, 30, tzinfo=UTC)) == date(2026, 1, 2)
    assert today_bkk(datetime(2026, 1, 1, 16, 59, tzinfo=UTC)) == date(2026, 1, 1)


def test_days_matching():
    # 2026-10-19 is a Monday.
    assert days_matching([0, 2], date(2026, 10, 19), date(2026, 10, 26)) == [
        date(2026, 10, 19),
        date(2026, 10, 21),
        date(2026, 10, 26),
    ]


def test_display_status():
    inv = Invoice(status="sent", due_date=date(2026, 10, 10))
    assert display_status(inv, today=date(2026, 10, 10)) == "sent"
    assert display_status(inv, today=date(2026, 10, 11)) == "overdue"
    inv.status = "slip_uploaded"  # parent paid; waiting for review is not overdue
    assert display_status(inv, today=date(2026, 10, 11)) == "slip_uploaded"


def test_database_urls_from_one_host_string():
    s = Settings(
        _env_file=None,
        database_url="",
        migration_database_url="postgresql://owner:pw@db.example.com/krudesk?sslmode=require",
        app_db_password="a/b+c=",
    )
    assert s.migration_database_url.startswith("postgresql+psycopg://owner:pw@")
    app = make_url(s.database_url)
    assert (app.username, app.password) == ("krudesk_app", "a/b+c=")
    assert (app.host, app.database) == ("db.example.com", "krudesk")
    assert app.query["sslmode"] == "require"
