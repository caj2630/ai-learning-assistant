from datetime import datetime, timezone

import pytest

from app.jobs.nightly import seconds_until_next_run


def test_returns_delay_later_same_day():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    assert seconds_until_next_run("16:10", now) == 4 * 3600 + 10 * 60


def test_rolls_over_to_next_day_after_run_time():
    now = datetime(2026, 1, 1, 17, 0, tzinfo=timezone.utc)
    assert seconds_until_next_run("16:10", now) == 23 * 3600 + 10 * 60


def test_exact_run_time_waits_a_full_day():
    now = datetime(2026, 1, 1, 16, 10, tzinfo=timezone.utc)
    assert seconds_until_next_run("16:10", now) == 86400


def test_rejects_invalid_time():
    with pytest.raises(ValueError):
        seconds_until_next_run("25:00", datetime(2026, 1, 1, tzinfo=timezone.utc))
