"""Geocoder tests. All HTTP is mocked (httpx.MockTransport) and time is faked: no network, no sleeping."""

import httpx
import pytest
from sqlalchemy import func, select

from app.db import make_session_factory
from app.models import GeocodeCache
from app.services import geocoding
from app.services.geocoding import (
    APPROXIMATE,
    CAP_REACHED,
    ERROR,
    MIN_INTERVAL_S,
    NOT_FOUND,
    OK,
    TIME_LIMIT,
    TOTAL_TIME_LIMIT_S,
    Geocoder,
    build_query,
    cache_key,
)


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def found(lat=28.63, lng=77.22, addresstype="suburb"):
    return httpx.Response(200, json=[{"lat": str(lat), "lon": str(lng), "addresstype": addresstype}])


def nothing():
    return httpx.Response(200, json=[])


class Harness:
    """A Geocoder wired to a mock transport; records every request and when it was sent."""

    def __init__(self, engine, handler, **kwargs):
        self.engine = engine
        self.handler = handler
        self.calls = []
        self.clock = FakeClock()
        kwargs.setdefault("user_agent", "seatwise-test/1")
        self.geo = self.new_geocoder(**kwargs)

    def new_geocoder(self, **kwargs):
        def transport(request):
            self.calls.append((self.clock.now, request))
            return self.handler(request)

        client = httpx.Client(transport=httpx.MockTransport(transport))
        return Geocoder(make_session_factory(self.engine), client=client,
                        clock=self.clock, sleep=self.clock.sleep, **kwargs)

    def cached(self):
        with make_session_factory(self.engine)() as s:
            return {row.status for row in s.scalars(select(GeocodeCache))}

    def cache_count(self):
        with make_session_factory(self.engine)() as s:
            return s.scalar(select(func.count()).select_from(GeocodeCache))


# --- answers and caching -------------------------------------------------------

def test_found_is_ok_and_cached(engine):
    h = Harness(engine, lambda r: found())
    result = h.geo("Connaught Place", "New Delhi")
    assert result.status == OK and result.lat == pytest.approx(28.63) and result.lng == pytest.approx(77.22)
    assert h.cached() == {OK}
    assert h.geo.stats["geocoded"] == 1


def test_second_lookup_makes_no_network_call(engine):
    h = Harness(engine, lambda r: found())
    h.geo("Connaught Place", "New Delhi")
    fresh = h.new_geocoder()  # a later upload
    result = fresh("Connaught Place", "New Delhi")
    assert result.status == OK
    assert len(h.calls) == 1
    assert fresh.stats["cache_hits"] == 1 and fresh.stats["geocoded"] == 0


def test_not_found_is_cached(engine):
    h = Harness(engine, lambda r: nothing())
    assert h.geo("zzqx nowhere", "Delhi").status == NOT_FOUND
    assert h.new_geocoder()("zzqx nowhere", "Delhi").status == NOT_FOUND
    assert len(h.calls) == 1
    assert h.cached() == {NOT_FOUND}


def test_network_error_not_cached(engine):
    state = {"fail": True}

    def handler(request):
        if state["fail"]:
            raise httpx.ConnectError("connection refused", request=request)
        return found()

    h = Harness(engine, handler)
    assert h.geo("Connaught Place", "New Delhi").status == ERROR
    assert h.cache_count() == 0
    state["fail"] = False
    assert h.new_geocoder()("Connaught Place", "New Delhi").status == OK  # retried over the network
    assert len(h.calls) == 2


def _raise_timeout(request):
    raise httpx.ReadTimeout("timed out", request=request)


@pytest.mark.parametrize("handler", [
    lambda r: httpx.Response(500),
    lambda r: httpx.Response(429),
    lambda r: httpx.Response(200, text="<html>not json</html>"),
    lambda r: httpx.Response(200, json={"error": "unexpected"}),
    _raise_timeout,
], ids=["http-500", "http-429", "not-json", "object-not-list", "timeout"])
def test_temporary_failures_are_errors_and_not_cached(engine, handler):
    h = Harness(engine, handler)
    assert h.geo("Connaught Place", "New Delhi").status == ERROR
    assert h.cache_count() == 0


def test_result_outside_india_is_not_found(engine):
    h = Harness(engine, lambda r: found(lat=51.5, lng=-0.12))
    assert h.geo("Somewhere", "Delhi").status == NOT_FOUND


@pytest.mark.parametrize("body", [
    [{"lat": "nan", "lon": "77.2", "addresstype": "road"}],
    [{"lat": "28.6", "addresstype": "road"}],
])
def test_bad_coordinates_are_not_found(engine, body):
    h = Harness(engine, lambda r: httpx.Response(200, json=body))
    assert h.geo("Somewhere", "Delhi").status == NOT_FOUND


@pytest.mark.parametrize("addresstype, status", [
    ("city", APPROXIMATE), ("state", APPROXIMATE), ("country", APPROXIMATE),
    ("suburb", OK), ("road", OK), ("building", OK),
])
def test_city_level_matches_are_approximate(engine, addresstype, status):
    h = Harness(engine, lambda r: found(addresstype=addresstype))
    assert h.geo("Pune", "Pune").status == status
    assert h.cached() == {status}


# --- limits --------------------------------------------------------------------

def test_cap_limits_network_lookups(engine):
    h = Harness(engine, lambda r: found(), max_lookups=20)
    h.new_geocoder()("Already cached", "Delhi")  # pre-cache one address
    calls_before = len(h.calls)
    results = [h.geo(f"Address {i}", "Delhi") for i in range(25)] + [h.geo("Already cached", "Delhi")]
    assert len(h.calls) - calls_before == 20
    assert [r.status for r in results[:20]] == [OK] * 20
    assert [r.status for r in results[20:25]] == [CAP_REACHED] * 5
    assert results[25].status == OK  # cache hits don't count toward the cap
    assert h.cache_count() == 21  # nothing cached for the capped rows


def test_rate_limit_spacing(engine):
    h = Harness(engine, lambda r: found())
    for i in range(4):
        h.geo(f"Address {i}", "Delhi")
    times = [t for t, _ in h.calls]
    assert all(b - a >= MIN_INTERVAL_S for a, b in zip(times, times[1:]))
    assert len(h.clock.sleeps) == 3  # the first request didn't wait


def test_time_limit(engine):
    h = Harness(engine, lambda r: found())
    assert h.geo("First", "Delhi").status == OK
    h.clock.now += TOTAL_TIME_LIMIT_S + 1
    assert h.geo("Second", "Delhi").status == TIME_LIMIT
    assert len(h.calls) == 1
    assert h.cache_count() == 1


def test_time_limit_clock_starts_at_first_lookup(engine):
    h = Harness(engine, lambda r: found())
    h.clock.now += TOTAL_TIME_LIMIT_S + 100  # object created long before the first lookup
    assert h.geo("First", "Delhi").status == OK


@pytest.mark.parametrize("code", [429, 403])
def test_stops_after_rate_limited_or_blocked(engine, code):
    responses = iter([found(), httpx.Response(code)])
    h = Harness(engine, lambda r: next(responses))
    assert h.geo("Cached one", "Delhi").status == OK
    assert h.geo("Gets blocked", "Delhi").status == ERROR
    later = [h.geo(f"Later {i}", "Delhi") for i in range(3)]
    assert [r.status for r in later] == [ERROR] * 3
    assert len(h.calls) == 2  # nothing sent after the 429/403
    assert h.geo("Cached one", "Delhi").status == OK  # cache still answers
    assert h.cache_count() == 1


# --- request and query ---------------------------------------------------------

def test_request_format(engine):
    h = Harness(engine, lambda r: found(), user_agent="seatwise-test/1")
    h.geo("Connaught Place", "New Delhi")
    request = h.calls[0][1]
    assert request.headers["User-Agent"] == "seatwise-test/1"
    params = request.url.params
    assert params["format"] == "jsonv2" and params["limit"] == "1" and params["countrycodes"] == "in"
    assert params["q"] == "Connaught Place, New Delhi, India"


def test_repeat_within_upload_uses_one_call(engine):
    h = Harness(engine, lambda r: found())
    h.geo("Connaught Place", "New Delhi")
    h.geo("connaught  place", "NEW DELHI")
    assert len(h.calls) == 1
    assert h.geo.stats["cache_hits"] == 1


def test_cache_key_normalisation():
    assert cache_key(" Addr 1 ,  DELHI") == cache_key("addr 1, delhi")
    assert cache_key("Addr 1, Delhi") != cache_key("Addr 2, Delhi")


def test_city_added_only_when_not_already_a_whole_word():
    assert build_query("12 Punekar Road", "Pune") == "12 Punekar Road, Pune, India"
    assert build_query("4 MG Road, Pune", "pune") == "4 MG Road, Pune, India"


def test_user_agent_default_and_env(engine, monkeypatch):
    factory = make_session_factory(engine)
    monkeypatch.delenv("GEOCODER_USER_AGENT", raising=False)
    assert Geocoder(factory).user_agent == "seatwise/0.1"
    monkeypatch.setenv("GEOCODER_USER_AGENT", "seatwise/0.1 (admin@example.com)")
    assert Geocoder(factory).user_agent == "seatwise/0.1 (admin@example.com)"


def test_concurrent_cache_write_is_ignored(engine):
    key = cache_key(build_query("Connaught Place", "New Delhi"))

    def handler(request):
        # Another upload caches the same address while this request is in flight.
        with make_session_factory(engine)() as s:
            s.add(GeocodeCache(query_key=key, lat=28.6, lng=77.2, status=OK))
            s.commit()
        return found()

    h = Harness(engine, handler)
    assert h.geo("Connaught Place", "New Delhi").status == OK
    assert h.cache_count() == 1


def test_make_geocoder_builds_real_client(engine):
    geo = geocoding.make_geocoder(make_session_factory(engine))
    assert isinstance(geo.client, httpx.Client)
    geo.close()


def test_cap_from_env_and_zero_means_no_lookups(engine, monkeypatch):
    factory = make_session_factory(engine)
    monkeypatch.setenv("GEOCODE_MAX_PER_UPLOAD", "7")
    assert Geocoder(factory).max_lookups == 7
    monkeypatch.setenv("GEOCODE_MAX_PER_UPLOAD", "0")
    assert Geocoder(factory).max_lookups == 0
    h = Harness(engine, lambda r: found(), max_lookups=0)
    assert h.geo("Connaught Place", "New Delhi").status == CAP_REACHED
    assert h.calls == []
