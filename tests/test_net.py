"""Tests for the shared HTTP helper."""

import pytest
import requests

from noxorbis import net


class Response:
    def __init__(self, status=200):
        self.status = status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(f"{self.status} error")


def test_retries_once_after_a_dropped_connection(monkeypatch):
    outcomes = [requests.ConnectionError("reset"), Response()]

    def flaky_get(url, **kwargs):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(requests, "get", flaky_get)
    assert isinstance(net.get("https://example.com"), Response)
    assert outcomes == []


def test_gives_up_after_the_second_failure(monkeypatch):
    calls = []

    def broken_get(url, **kwargs):
        calls.append(url)
        raise requests.Timeout("too slow")

    monkeypatch.setattr(requests, "get", broken_get)
    with pytest.raises(requests.Timeout):
        net.get("https://example.com")
    assert len(calls) == 2


def test_error_statuses_are_not_retried(monkeypatch):
    calls = []

    def not_found(url, **kwargs):
        calls.append(url)
        return Response(404)

    monkeypatch.setattr(requests, "get", not_found)
    with pytest.raises(requests.HTTPError):
        net.get("https://example.com")
    assert len(calls) == 1
