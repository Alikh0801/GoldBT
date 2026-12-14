import pytest

from goldbt.data.twelvedata import TwelveDataClient, TwelveDataError, parse_values


class FakeResp:
    def __init__(self, payload, status=200):
        self._p, self.status_code = payload, status

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400 and self.status_code != 429:
            raise RuntimeError(self.status_code)


class FakeSession:
    def __init__(self, responses):
        self.headers, self.calls, self._r = {}, [], list(responses)

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        return self._r.pop(0)


def test_parse_values_sorted_and_typed():
    df = parse_values([
        {"datetime": "2026-12-14 10:01:00", "open": "2", "high": "3", "low": "1", "close": "2.5"},
        {"datetime": "2026-12-14 10:00:00", "open": "1", "high": "2", "low": "0.5", "close": "1.5"},
    ])
    assert list(df["close"]) == [1.5, 2.5]
    assert str(df.index.tz) == "UTC"


def test_client_sends_key_in_header_not_url():
    s = FakeSession([FakeResp({"status": "ok", "values": [
        {"datetime": "2026-12-14 10:00:00", "open": "1", "high": "2", "low": "0.5", "close": "1.5"}]})])
    c = TwelveDataClient("SECRET", request_interval_sec=0, session=s)
    c.time_series("XAU/USD", "1h", 10)
    assert s.headers["Authorization"] == "apikey SECRET"
    assert "SECRET" not in str(s.calls)
    assert s.calls[0][1]["timezone"] == "UTC"


def test_client_raises_on_api_error():
    s = FakeSession([FakeResp({"status": "error", "code": 400, "message": "bad symbol"})])
    with pytest.raises(TwelveDataError, match="bad symbol"):
        TwelveDataClient("k", request_interval_sec=0, session=s).time_series("X", "1h", 10)
