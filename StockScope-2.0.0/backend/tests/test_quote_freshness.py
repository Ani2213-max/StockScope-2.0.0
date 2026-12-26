import time

from app.yahoo import label_quote


def _fresh_timestamp() -> float:
    return time.time() - 20


def test_nasdaq_quote_is_labeled_realtime_when_timestamp_is_fresh():
    quote = label_quote(
        100.0, 99.0, _fresh_timestamp(), "Open", "USD",
        "Yahoo Finance (chart API)", {"exchange": "NasdaqGS", "delay_seconds": 0},
    )
    assert quote["data_status"] == "realtime"
    assert "not a streaming feed" in quote["delay_label"]


def test_fresh_canadian_exchange_without_delay_metadata_is_unverified():
    quote = label_quote(
        50.0, 49.0, _fresh_timestamp(), "Open", "CAD",
        "Yahoo Finance (chart API)", {"exchange": "Toronto Stock Exchange"},
    )
    assert quote["data_status"] == "delayed"


def test_unconfirmed_us_exchange_is_not_called_realtime():
    quote = label_quote(
        100.0, 99.0, _fresh_timestamp(), "Open", "USD",
        "Yahoo Finance (chart API)", {"exchange": "New York Stock Exchange"},
    )
    assert quote["data_status"] == "delayed"
    assert "potentially delayed" in quote["delay_label"]


def test_extended_hours_quote_is_distinguished_from_regular_session():
    quote = label_quote(
        101.0, 99.0, _fresh_timestamp(), "After-hours", "USD",
        "Yahoo Finance (chart API)",
        {"exchange": "NasdaqGS", "extended_hours_price": True},
    )
    assert quote["data_status"] == "extended_hours"


def test_old_last_trade_is_marked_stale_even_on_realtime_venue():
    quote = label_quote(
        100.0, 99.0, time.time() - 20 * 60, "Open", "USD",
        "Yahoo Finance (chart API)", {"exchange": "NasdaqGS"},
    )
    assert quote["data_status"] == "stale"
