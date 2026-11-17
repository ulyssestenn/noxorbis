"""Tests for the cloud forecast, with the network replaced by canned answers."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
import requests

from noxorbis import weather

NEW_YORK = ZoneInfo("America/New_York")
START = datetime(2026, 11, 17, 12, tzinfo=NEW_YORK)     # 17:00 UTC
END = datetime(2026, 11, 18, 12, tzinfo=NEW_YORK)


def hourly_answer(first_day, days, cloud_cover):
    """An Open-Meteo style answer with one value per hour from `first_day`."""
    first = datetime.combine(first_day, datetime.min.time(), tzinfo=timezone.utc)
    hours = [first + timedelta(hours=h) for h in range(24 * days)]
    return {"hourly": {"time": [int(h.timestamp()) for h in hours], "cloud_cover": cloud_cover}}


@pytest.fixture
def api(monkeypatch):
    """Make requests.get return a canned answer and record the request."""
    calls = []

    def install(answer, status=200):
        class Response:
            def raise_for_status(self):
                if status >= 400:
                    raise requests.HTTPError(f"{status} error")

            def json(self):
                return answer

        def fake_get(url, params=None, **kwargs):
            calls.append(params)
            return Response()

        monkeypatch.setattr(requests, "get", fake_get)
        return calls

    return install


def test_forecast_requests_the_utc_dates_that_cover_the_night(api):
    calls = api(hourly_answer(date(2026, 11, 17), 2, list(range(48))))
    weather.forecast(42.36, -71.06, START, END)
    assert calls[0]["start_date"] == "2026-11-17"
    assert calls[0]["end_date"] == "2026-11-18"
    assert calls[0]["timeformat"] == "unixtime"
    assert calls[0]["hourly"] == "cloud_cover"


def test_forecast_times_line_up_with_local_time(api):
    # Cloud cover equal to the UTC hour number makes the alignment checkable.
    api(hourly_answer(date(2026, 11, 17), 2, [h % 24 for h in range(48)]))
    forecast = weather.forecast(42.36, -71.06, START, END)
    # 8 PM in New York in November is 01:00 UTC.
    at = forecast.cloud_cover_at([datetime(2026, 11, 17, 20, tzinfo=NEW_YORK)])
    assert at[0] == pytest.approx(0.01)


def test_cloud_cover_is_interpolated_between_hours(api):
    api(hourly_answer(date(2026, 11, 17), 2, [0, 100] * 24))
    forecast = weather.forecast(42.36, -71.06, START, END)
    moments = [datetime(2026, 11, 18, 0, minute, tzinfo=timezone.utc) for minute in (0, 15, 30)]
    assert list(forecast.cloud_cover_at(moments)) == pytest.approx([0.0, 0.25, 0.5])


def test_forecast_that_stops_short_is_an_error(api):
    # Nulls are what the API returns beyond the range of its model.
    api(hourly_answer(date(2026, 11, 17), 2, [10] * 30 + [None] * 18))
    with pytest.raises(weather.WeatherError):
        weather.forecast(42.36, -71.06, START, END)


@pytest.mark.parametrize("answer, status", [({"error": True}, 400), ({}, 200), ({"hourly": {}}, 200)])
def test_bad_answers_are_errors(api, answer, status):
    api(answer, status)
    with pytest.raises(weather.WeatherError):
        weather.forecast(42.36, -71.06, START, END)


def test_network_failure_is_an_error(monkeypatch):
    def broken_get(url, **kwargs):
        raise requests.Timeout("too slow")

    monkeypatch.setattr(requests, "get", broken_get)
    with pytest.raises(weather.WeatherError):
        weather.forecast(42.36, -71.06, START, END)


@pytest.mark.parametrize(
    "days_ahead, expected",
    [(0, True), (1, True), (7, True), (8, False), (-1, False), (300, False)],
)
def test_is_forecastable(days_ahead, expected):
    today = date(2026, 11, 17)
    assert weather.is_forecastable(today + timedelta(days=days_ahead), today) is expected
