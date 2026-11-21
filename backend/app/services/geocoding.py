"""Address -> (lat, lng) lookup with Nominatim (OpenStreetMap), cached in the database.

Follows the Nominatim usage policy (https://operations.osmfoundation.org/policies/nominatim/):
at most one request per second, an identifying User-Agent, and results cached so the
same address is never requested twice.

**Create one Geocoder per upload.** The lookup cap, time limit, "blocked" flag,
per-file memory and stats all live on the instance; a shared long-lived instance
would carry them from one upload into the next.
"""

import hashlib
import math
import os
import re
import time
from dataclasses import dataclass

import httpx
from sqlalchemy.exc import IntegrityError

from app.geo import LAT_RANGE, LNG_RANGE
from app.models import GeocodeCache

# Definite answers: cached.
OK, NOT_FOUND, APPROXIMATE = "ok", "not_found", "approximate"
# Temporary problems or limits: never cached, so a retry can succeed.
ERROR, CAP_REACHED, TIME_LIMIT = "error", "cap_reached", "time_limit"
CACHED_STATUSES = {OK, NOT_FOUND, APPROXIMATE}

# Nominatim `addresstype` values that mean only a city/area/state/country matched,
# not a precise place. Storing those as OK would silently put a student at the city center.
APPROXIMATE_TYPES = {
    "country", "state", "state_district", "region", "county",
    "city", "town", "municipality", "district",
}

DEFAULT_URL = "https://nominatim.openstreetmap.org/search"
DEFAULT_USER_AGENT = "seatwise/0.1"
DEFAULT_MAX_LOOKUPS = 20
MIN_INTERVAL_S = 1.0  # usage policy: max one request per second
REQUEST_TIMEOUT_S = 5.0
TOTAL_TIME_LIMIT_S = 30.0  # network time per upload, so the upload request stays short


@dataclass
class GeocodeResult:
    status: str
    lat: float | None = None
    lng: float | None = None


def build_query(address, city):
    """'address, city, India', without repeating the city if the address already names it."""
    query = address.strip()
    city = city.strip()
    # Whole-word match, so "Pune" is not found inside "Punekar Road".
    if city and not re.search(rf"\b{re.escape(city)}\b", query, flags=re.IGNORECASE):
        query = f"{query}, {city}"
    return f"{query}, India"


def cache_key(query):
    """Hash of the normalised query (always fits the column, whatever the address length)."""
    normalised = re.sub(r"\s+", " ", query).strip().lower()
    normalised = re.sub(r"\s*,\s*", ", ", normalised)
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def _parse_result(data):
    """Turn a Nominatim JSON response into a definite answer, or None if it isn't valid."""
    if not isinstance(data, list):
        return None
    if not data:
        return GeocodeResult(NOT_FOUND)
    first = data[0]
    if not isinstance(first, dict):
        return None
    try:
        lat, lng = float(first["lat"]), float(first["lon"])
    except (KeyError, TypeError, ValueError):
        return GeocodeResult(NOT_FOUND)
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return GeocodeResult(NOT_FOUND)
    if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LNG_RANGE[0] <= lng <= LNG_RANGE[1]):
        return GeocodeResult(NOT_FOUND)
    if first.get("addresstype") in APPROXIMATE_TYPES:
        return GeocodeResult(APPROXIMATE, lat, lng)
    return GeocodeResult(OK, lat, lng)


class Geocoder:
    """Callable used by the CSV importer: geocoder(address, city) -> GeocodeResult."""

    def __init__(self, session_factory, *, client=None, user_agent=None, url=None,
                 max_lookups=None, clock=time.monotonic, sleep=time.sleep):
        self.session_factory = session_factory
        self.client = client or httpx.Client(timeout=REQUEST_TIMEOUT_S)
        self.user_agent = user_agent or os.getenv("GEOCODER_USER_AGENT") or DEFAULT_USER_AGENT
        self.url = url or os.getenv("GEOCODER_URL") or DEFAULT_URL
        if max_lookups is None:  # explicit None check: 0 is a valid cap ("no network lookups")
            max_lookups = int(os.getenv("GEOCODE_MAX_PER_UPLOAD") or DEFAULT_MAX_LOOKUPS)
        self.max_lookups = max_lookups
        self.clock = clock
        self.sleep = sleep

        self.lookups = 0  # network requests sent in this upload
        self.blocked = False  # set after a 429/403: send nothing more
        self.started_at = None  # clock starts at the first network lookup
        self.last_request_at = None
        self.seen = {}  # cache_key -> result, for repeats within this upload
        self.stats = {"geocoded": 0, "cache_hits": 0, "failed": 0}

    def __call__(self, address, city):
        key = cache_key(build_query(address, city))

        if key in self.seen:
            self.stats["cache_hits"] += 1
            return self.seen[key]

        cached = self._read_cache(key)
        if cached is not None:
            self.stats["cache_hits"] += 1
            self.seen[key] = cached
            return cached

        result = self._lookup(build_query(address, city))
        if result.status in CACHED_STATUSES:
            self._write_cache(key, result)
            self.seen[key] = result
        if result.status == OK:
            self.stats["geocoded"] += 1
        else:
            self.stats["failed"] += 1
        return result

    # --- network -------------------------------------------------------------

    def _lookup(self, query):
        if self.blocked:
            return GeocodeResult(ERROR)
        if self.lookups >= self.max_lookups:
            return GeocodeResult(CAP_REACHED)
        now = self.clock()
        if self.started_at is None:
            self.started_at = now
        elif now - self.started_at >= TOTAL_TIME_LIMIT_S:
            return GeocodeResult(TIME_LIMIT)

        if self.last_request_at is not None:
            wait = MIN_INTERVAL_S - (now - self.last_request_at)
            if wait > 0:
                self.sleep(wait)
        self.last_request_at = self.clock()
        self.lookups += 1

        try:
            response = self.client.get(
                self.url,
                params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "in"},
                headers={"User-Agent": self.user_agent, "Accept-Language": "en"},
                timeout=REQUEST_TIMEOUT_S,
            )
        except httpx.HTTPError:
            return GeocodeResult(ERROR)  # network problem or timeout: temporary

        if response.status_code in (429, 403):
            # Rate-limited or blocked: stop for the rest of this upload instead of
            # hammering the service (that is how clients get banned).
            self.blocked = True
            return GeocodeResult(ERROR)
        if response.status_code != 200:
            return GeocodeResult(ERROR)
        try:
            data = response.json()
        except ValueError:
            return GeocodeResult(ERROR)
        return _parse_result(data) or GeocodeResult(ERROR)

    # --- cache (own short sessions, separate from the import transaction) ---

    def _read_cache(self, key):
        with self.session_factory() as session:
            row = session.get(GeocodeCache, key)
            if row is None or row.status not in CACHED_STATUSES:
                return None
            return GeocodeResult(row.status, row.lat, row.lng)

    def _write_cache(self, key, result):
        with self.session_factory() as session:
            session.add(GeocodeCache(query_key=key, lat=result.lat, lng=result.lng, status=result.status))
            try:
                session.commit()
            except IntegrityError:
                # Another upload cached the same address at the same moment; theirs is as good as ours.
                session.rollback()

    def close(self):
        self.client.close()


def make_geocoder(session_factory):
    """A Geocoder with a real HTTP client. Build a fresh one per upload and close() it after."""
    return Geocoder(session_factory)
