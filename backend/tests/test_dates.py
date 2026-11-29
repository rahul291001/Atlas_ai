from datetime import date

import pytest

from atlas.core.dates import parse_date, parse_time, parse_when

MON = date(2026, 11, 30)  # a Monday


@pytest.mark.parametrize(
    "text,expected",
    [
        ("today", MON),
        ("tomorrow", date(2026, 12, 1)),
        ("friday", date(2026, 12, 4)),
        ("on monday", date(2026, 12, 7)),  # same weekday means next week
        ("this monday", MON),
        ("next friday", date(2026, 12, 11)),
        ("in 3 days", date(2026, 12, 3)),
        ("in two weeks", date(2026, 12, 14)),
        ("5/12", date(2026, 12, 5)),  # DMY
        ("5/12/2027", date(2027, 12, 5)),
        ("2026-12-24", date(2026, 12, 24)),
        ("24th December", date(2026, 12, 24)),
        ("Jan 3", date(2027, 1, 3)),  # rolls into next year
        ("end of month", date(2026, 11, 30)),
        ("next week", date(2026, 12, 7)),
    ],
)
def test_parse_date(text, expected):
    assert parse_date(text, MON)[0] == expected


def test_mdy_order():
    assert parse_date("5/12", MON, "MDY")[0] == date(2027, 5, 12)


def test_invalid_date_is_ignored():
    assert parse_date("31/02", MON)[0] is None


@pytest.mark.parametrize("text,expected", [("at 3pm", "15:00"), ("9:30am", "09:30"), ("12am", "00:00"),
                                           ("noon", "12:00"), ("15:45", "15:45"), ("at 25:00", None)])
def test_parse_time(text, expected):
    assert parse_time(text)[0] == expected


def test_time_only_implies_today():
    w = parse_when("call mum at 6pm", MON)
    assert (w.date, w.time) == (MON, "18:00")
