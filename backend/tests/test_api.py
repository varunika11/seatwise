"""API tests through FastAPI's TestClient.

They use the shared `engine` fixture (SQLite by default, Postgres with TEST_DATABASE_URL),
mocked geocoding (no network), and assert status codes and properties, never run figures.
"""

import csv
import functools
import io
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from app.allocation import strategies
from app.auth import RateLimiter, create_token
from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.services.export import EXPORT_COLUMNS
from app.services.geocoding import Geocoder

SAMPLE = Path(__file__).resolve().parents[2] / "sample_data"
SETTINGS = Settings(admin_username="admin", admin_password="test-password", jwt_secret="s" * 40)

CENTER_HEADER = "center_code,name,city,address,capacity,lat,lng\n"
STUDENT_HEADER = "student_id,name,city,address,lat,lng\n"

ADMIN_ROUTES = [
    ("post", "/api/centers/upload"), ("post", "/api/students/upload"),
    ("get", "/api/centers"), ("get", "/api/students"), ("get", "/api/dataset/summary"),
    ("post", "/api/runs"), ("get", "/api/runs"), ("get", "/api/runs/1"),
    ("get", "/api/runs/1/allocations"), ("post", "/api/runs/1/publish"), ("get", "/api/runs/1/export.csv"),
]


class GeocoderFactory:
    """Builds mocked geocoders and remembers them, to prove one is made (and closed) per upload."""

    def __init__(self):
        self.built = []

    def __call__(self, session_factory):
        client = httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json=[{"lat": "28.63", "lon": "77.22", "addresstype": "road"}])))
        geo = Geocoder(session_factory, client=client, user_agent="seatwise-test/1", sleep=lambda s: None)
        self.built.append(geo)
        return geo


@pytest.fixture
def geo_factory():
    return GeocoderFactory()


@pytest.fixture
def client(engine, geo_factory, tmp_path):
    settings = replace(SETTINGS, static_dir=str(tmp_path / "no-frontend"))
    with TestClient(create_app(settings, engine, geo_factory)) as c:
        yield c


@pytest.fixture
def auth(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "test-password"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def upload(client, auth, kind, data):
    if isinstance(data, Path):
        data = data.read_bytes()
    if isinstance(data, str):
        data = data.encode()
    return client.post(f"/api/{kind}/upload", headers=auth, files={"file": (f"{kind}.csv", data, "text/csv")})


@pytest.fixture
def loaded(client, auth):
    assert upload(client, auth, "centers", SAMPLE / "centers.csv").status_code == 200
    assert upload(client, auth, "students", SAMPLE / "students.csv").status_code == 200
    return client


def run_all(client, auth):
    r = client.post("/api/runs", headers=auth, json={})
    assert r.status_code == 201, r.text
    return {run["strategy"]: run for run in r.json()}


def csv_rows(text):
    return list(csv.DictReader(io.StringIO(text)))


# --- health --------------------------------------------------------------------

def test_health_never_touches_database(tmp_path):
    dead = make_engine(f"sqlite:///{tmp_path / 'missing' / 'x.db'}")  # folder doesn't exist: can't connect
    c = TestClient(create_app(replace(SETTINGS, static_dir=str(tmp_path)), dead))  # no lifespan: no init_db
    assert c.get("/api/health").status_code == 200
    r = c.get("/api/health/db")
    assert r.status_code == 503 and r.json()["database"] == "unavailable"


def test_health_db_ok(client):
    assert client.get("/api/health/db").json() == {"status": "ok", "database": "ok"}


# --- login and tokens ------------------------------------------------------------

def test_login_token_works(client, auth):
    assert client.get("/api/centers", headers=auth).status_code == 200


@pytest.mark.parametrize("username, password", [("admin", "wrong"), ("someone", "test-password")])
def test_login_wrong_credentials_same_message(client, username, password):
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 401 and r.json()["detail"] == "invalid username or password"


def test_login_missing_field(client):
    assert client.post("/api/auth/login", json={"username": "admin"}).status_code == 422


def test_login_locks_after_repeated_failures(client):
    now = [0.0]
    client.app.state.login_limiter = RateLimiter(5, 900, clock=lambda: now[0])
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "admin", "password": "x"}).status_code == 401
    good = {"username": "admin", "password": "test-password"}
    assert client.post("/api/auth/login", json=good).status_code == 429
    now[0] += 901
    assert client.post("/api/auth/login", json=good).status_code == 200


def _expired_token():
    past = datetime.now(timezone.utc) - timedelta(hours=SETTINGS.jwt_expire_hours + 1)
    return create_token(SETTINGS, now=past)[0]


@pytest.mark.parametrize("method, path", ADMIN_ROUTES)
@pytest.mark.parametrize("token", [None, "not-a-jwt", "wrong-signature", "expired"])
def test_admin_routes_need_valid_token(client, method, path, token):
    if token == "wrong-signature":
        token = jwt.encode({"sub": "admin", "exp": datetime.now(timezone.utc) + timedelta(hours=1)},
                           "x" * 40, algorithm="HS256")
    elif token == "expired":
        token = _expired_token()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    kwargs = {"files": {"file": ("x.csv", b"a,b\n", "text/csv")}} if path.endswith("upload") else {}
    r = getattr(client, method)(path, headers=headers, **kwargs)
    assert r.status_code == 401
    assert r.headers.get("www-authenticate") == "Bearer"


# --- uploads -------------------------------------------------------------------

def test_upload_sample_files(client, auth):
    for kind in ("centers", "students"):
        r = upload(client, auth, kind, SAMPLE / f"{kind}.csv")
        body = r.json()
        assert r.status_code == 200 and body["ok"] and body["imported"] == body["total_rows"] > 0
    assert len(client.get("/api/centers", headers=auth).json()) > 0
    students = client.get("/api/students", headers=auth).json()
    assert {"student_id", "name", "city", "lat", "lng"} <= set(students[0])


def test_upload_bad_row_is_400_with_report_and_changes_nothing(loaded, auth):
    before = loaded.get("/api/centers", headers=auth).json()
    bad = CENTER_HEADER + "X1,Center X,Delhi,Addr,10,28.6,77.2\nX2,Center Y,Delhi,Addr,0,28.6,77.2\n"
    r = upload(loaded, auth, "centers", bad)
    body = r.json()
    assert r.status_code == 400
    assert body["ok"] is False and body["imported"] == 0 and "detail" not in body
    assert body["errors"] == [{"row": 3, "column": "capacity", "message": body["errors"][0]["message"]}]
    assert loaded.get("/api/centers", headers=auth).json() == before


def test_upload_too_large(engine, tmp_path):
    settings = replace(SETTINGS, max_upload_bytes=100, static_dir=str(tmp_path))
    with TestClient(create_app(settings, engine, GeocoderFactory())) as c:
        token = c.post("/api/auth/login", json={"username": "admin", "password": "test-password"}).json()
        headers = {"Authorization": f"Bearer {token['access_token']}"}
        r = upload(c, headers, "centers", CENTER_HEADER + "A,B,C,D,1,28.6,77.2\n" * 5)
        assert r.status_code == 413 and "too large" in r.json()["detail"]


def test_upload_missing_file_field(client, auth):
    assert client.post("/api/centers/upload", headers=auth).status_code == 422


def test_upload_geocodes_rows_without_coordinates_with_fresh_geocoder(client, auth, geo_factory):
    upload(client, auth, "centers", CENTER_HEADER + "D1,Center,Delhi,Addr,10,28.6,77.2\n")
    r = upload(client, auth, "students", STUDENT_HEADER + "S1,Student One,Delhi,1 Janpath,,\n")
    assert r.status_code == 200 and r.json()["geocoded"] == 1
    assert len(geo_factory.built) == 2  # one geocoder per upload request
    assert geo_factory.built[0] is not geo_factory.built[1]
    assert all(g.client.is_closed for g in geo_factory.built)


# --- dataset summary -------------------------------------------------------------

def test_dataset_summary(client, auth):
    upload(client, auth, "centers", CENTER_HEADER + "P1,Pune Center,Pune,Addr,1,18.52,73.85\n"
                                                    "D1,Delhi Center,Delhi,Addr,5,28.6,77.2\n")
    upload(client, auth, "students", STUDENT_HEADER + "".join(
        f"S{i},Student {i},Pune,Addr,18.5,73.8\n" for i in range(3)) + "S9,Student 9,Delhi,Addr,28.6,77.2\n")
    body = client.get("/api/dataset/summary", headers=auth).json()
    by_city = {c["city"]: c for c in body["cities"]}
    assert by_city["Pune"] == {"city": "Pune", "students": 3, "centers": 1, "seats": 1, "feasible": False}
    assert by_city["Delhi"]["feasible"] is True
    assert (body["total_students"], body["total_centers"], body["runs"], body["published_run_id"]) == (4, 2, 0, None)

    runs = run_all(client, auth)
    client.post(f"/api/runs/{runs['greedy']['id']}/publish", headers=auth)
    body = client.get("/api/dataset/summary", headers=auth).json()
    assert body["runs"] == 3 and body["published_run_id"] == runs["greedy"]["id"]


# --- runs ----------------------------------------------------------------------

def test_runs_need_data(client, auth):
    r = client.post("/api/runs", headers=auth, json={})
    assert r.status_code == 400 and "upload" in r.json()["detail"]


@pytest.mark.parametrize("body", [{"strategies": ["fastest"]}, {"strategies": ["greedy", "greedy"]},
                                  {"strategies": []}, {"seed": -1}])
def test_runs_validation(loaded, auth, body):
    assert loaded.post("/api/runs", headers=auth, json=body).status_code == 422


def test_runs_respect_capacity_city_and_ordering(loaded, auth):
    runs = run_all(loaded, auth)
    assert set(runs) == {"random", "greedy", "min_total"}
    assert all(r["status"] == "done" and r["unassigned"] == 0 for r in runs.values())
    assert runs["min_total"]["total_km"] <= runs["greedy"]["total_km"] <= runs["random"]["total_km"]

    centers = {c["center_code"]: c for c in loaded.get("/api/centers", headers=auth).json()}
    student_city = {s["student_id"]: s["city"] for s in loaded.get("/api/students", headers=auth).json()}
    for run in runs.values():
        pairs = loaded.get(f"/api/runs/{run['id']}/allocations", headers=auth).json()
        assert len(pairs) == run["assigned"]
        load = Counter(p["center_code"] for p in pairs)
        assert all(load[code] <= centers[code]["capacity"] for code in load)
        assert all(centers[p["center_code"]]["city"] == student_city[p["student_id"]] for p in pairs)
        assert set(pairs[0]) == {"student_id", "student_lat", "student_lng", "center_code",
                                 "center_lat", "center_lng", "distance_km"}


def test_too_large_city_fails_only_that_run(loaded, auth, monkeypatch):
    tiny = functools.partial(strategies.min_total_allocate, max_cells=2)
    monkeypatch.setitem(strategies.STRATEGIES, "min_total", tiny)
    runs = run_all(loaded, auth)
    assert runs["min_total"]["status"] == "failed" and "exceeds limit" in runs["min_total"]["error"]
    assert runs["greedy"]["status"] == runs["random"]["status"] == "done"


def test_run_list_and_detail(client, auth):
    upload(client, auth, "centers", CENTER_HEADER + "P1,Pune Center,Pune,Addr,1,18.52,73.85\n")
    upload(client, auth, "students", STUDENT_HEADER + "S1,One,Pune,Addr,18.5,73.8\nS2,Two,Pune,Addr,18.5,73.8\n"
                                                      "S3,Three,Indore,Addr,22.7,75.8\n")
    runs = run_all(client, auth)
    listed = client.get("/api/runs", headers=auth).json()
    assert [r["id"] for r in listed] == sorted((r["id"] for r in runs.values()), reverse=True)

    detail = client.get(f"/api/runs/{runs['greedy']['id']}", headers=auth).json()
    assert detail["per_center_load"] == [{"center_code": "P1", "center_name": "Pune Center", "city": "Pune",
                                          "assigned": 1, "capacity": 1}]
    reasons = {u["student_id"]: u["reason"] for u in detail["unassigned_students"]}
    assert reasons["S3"] == "no_centers_in_city"
    assert list(reasons.values()).count("city_over_capacity") == 1
    assert detail["all_feasible"] is False
    assert client.get("/api/runs/99999", headers=auth).status_code == 404


# --- publish -------------------------------------------------------------------

def test_publish_moves_the_flag(loaded, auth, monkeypatch):
    runs = run_all(loaded, auth)
    for name in ("greedy", "min_total"):
        r = loaded.post(f"/api/runs/{runs[name]['id']}/publish", headers=auth)
        assert r.status_code == 200 and r.json()["is_published"] is True
        published = [x["strategy"] for x in loaded.get("/api/runs", headers=auth).json() if x["is_published"]]
        assert published == [name]
    assert loaded.post("/api/runs/99999/publish", headers=auth).status_code == 404

    monkeypatch.setitem(strategies.STRATEGIES, "min_total",
                        functools.partial(strategies.min_total_allocate, max_cells=2))
    failed = loaded.post("/api/runs", headers=auth, json={"strategies": ["min_total"]}).json()[0]
    assert loaded.post(f"/api/runs/{failed['id']}/publish", headers=auth).status_code == 409


# --- export --------------------------------------------------------------------

def test_export_csv(loaded, auth):
    run = run_all(loaded, auth)["min_total"]
    r = loaded.get(f"/api/runs/{run['id']}/export.csv", headers=auth)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert f"seatwise_run_{run['id']}_min_total.csv" in r.headers["content-disposition"]
    assert r.headers["content-disposition"].startswith("attachment")
    rows = csv_rows(r.text)
    assert list(rows[0]) == EXPORT_COLUMNS
    assert len(rows) == len(loaded.get("/api/students", headers=auth).json())


def test_export_escapes_formulas(client, auth):
    upload(client, auth, "centers", CENTER_HEADER + "D1,Center,Delhi,Addr,5,28.6,77.2\n")
    upload(client, auth, "students", STUDENT_HEADER + 'S1,"=HYPERLINK(""http://x"")",Delhi,Addr,28.6,77.2\n')
    run = run_all(client, auth)["greedy"]
    rows = csv_rows(client.get(f"/api/runs/{run['id']}/export.csv", headers=auth).text)
    assert rows[0]["student_name"] == "'=HYPERLINK(\"http://x\")"


# --- lookup --------------------------------------------------------------------

def lookup(client, student_id, name):
    return client.post("/api/lookup", json={"student_id": student_id, "name": name})


def test_lookup_before_publish(loaded):
    r = lookup(loaded, "S00001", "Student 00001")
    assert r.status_code == 404 and r.json()["detail"] == "results are not published yet"


def test_lookup_after_publish(loaded, auth):
    run = run_all(loaded, auth)["min_total"]
    loaded.post(f"/api/runs/{run['id']}/publish", headers=auth)
    r = lookup(loaded, "s00001", "  student   00001 ")  # public: no token; ID and name rules are lenient
    body = r.json()
    assert r.status_code == 200 and body["student_id"] == "S00001" and body["status"] == "assigned"
    assert set(body["center"]) == {"code", "name", "address", "lat", "lng"} and body["distance_km"] >= 0
    assert "lat" not in body and "lng" not in body  # never the student's own location

    wrong_name = lookup(loaded, "S00001", "Someone Else")
    wrong_id = lookup(loaded, "S99999", "Student 00001")
    assert wrong_name.status_code == wrong_id.status_code == 404
    assert wrong_name.json() == wrong_id.json()


def test_lookup_unicode_and_spacing(client, auth):
    upload(client, auth, "centers", CENTER_HEADER + "D1,Center,Delhi,Addr,5,28.6,77.2\n")
    upload(client, auth, "students", STUDENT_HEADER + "S1,Asha Rao,Delhi,Addr,28.6,77.2\n"
                                                      "S2,René Dsouza,Delhi,Addr,28.6,77.2\n")
    run = run_all(client, auth)["greedy"]
    client.post(f"/api/runs/{run['id']}/publish", headers=auth)
    assert lookup(client, "S1", "asha  rao").status_code == 200
    assert lookup(client, "S2", "René Dsouza").status_code == 200  # NFC typed, NFD stored


def test_lookup_unassigned_student(client, auth):
    upload(client, auth, "centers", CENTER_HEADER + "P1,Pune Center,Pune,Addr,1,18.52,73.85\n")
    upload(client, auth, "students", STUDENT_HEADER + "S1,One,Pune,Addr,18.5,73.8\nS2,Two,Indore,Addr,22.7,75.8\n")
    run = run_all(client, auth)["greedy"]
    client.post(f"/api/runs/{run['id']}/publish", headers=auth)
    body = lookup(client, "S2", "Two").json()
    assert body["status"] == "unassigned" and body["center"] is None and body["reason"] == "no_centers_in_city"


def test_lookup_rate_limited(client):
    for _ in range(30):
        assert lookup(client, "S1", "x").status_code == 404
    assert lookup(client, "S1", "x").status_code == 429


def test_upload_unpublishes(loaded, auth):
    run = run_all(loaded, auth)["greedy"]
    loaded.post(f"/api/runs/{run['id']}/publish", headers=auth)
    assert lookup(loaded, "S00001", "Student 00001").status_code == 200
    upload(loaded, auth, "centers", SAMPLE / "centers.csv")  # replaces centers, deletes runs
    assert lookup(loaded, "S00001", "Student 00001").json()["detail"] == "results are not published yet"


# --- frontend catch-all ----------------------------------------------------------

def test_frontend_routes_and_traversal(engine, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>SeatWise</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('app')", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("TOP-SECRET", encoding="utf-8")  # outside the build folder

    with TestClient(create_app(replace(SETTINGS, static_dir=str(dist)), engine)) as c:
        page = c.get("/admin/login")
        assert page.status_code == 200 and "text/html" in page.headers["content-type"] and "SeatWise" in page.text
        assert c.get("/assets/app.js").text == "console.log('app')"
        nope = c.get("/api/nope")
        assert nope.status_code == 404 and nope.json() == {"detail": "Not Found"}
        for path in ["/%2e%2e/secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt", "/..%2fsecret.txt"]:
            assert "TOP-SECRET" not in c.get(path).text, path


# --- rate limiter memory -----------------------------------------------------------

def test_rate_limiter_prunes_old_entries():
    now = [0.0]
    limiter = RateLimiter(3, 60, clock=lambda: now[0])
    limiter.record("a")
    now[0] += 61
    assert not limiter.is_limited("a")
    assert len(limiter) == 0  # expired key removed

    for i in range(5000):
        limiter.record(f"ip-{i}")
    assert len(limiter) == 5000
    now[0] += 61
    for _ in range(RateLimiter.SWEEP_EVERY):
        limiter.is_limited("probe")
    assert len(limiter) == 0  # the periodic sweep dropped every idle key


# --- client IP behind proxies, and inputs Postgres can't handle -----------------------

def _fail_login(client, headers=None):
    return client.post("/api/auth/login", json={"username": "admin", "password": "x"}, headers=headers or {})


def test_forwarded_for_ignored_without_trusted_proxy(client):
    # Changing X-Forwarded-For on each try must not reset the failed-login count.
    for i in range(5):
        assert _fail_login(client, {"X-Forwarded-For": f"10.0.0.{i}"}).status_code == 401
    assert _fail_login(client, {"X-Forwarded-For": "10.0.0.99"}).status_code == 429


def test_trusted_proxy_uses_rightmost_entry(client):
    client.app.state.settings = replace(client.app.state.settings, trusted_proxy_hops=1)
    # The proxy appends the real client (here 203.0.113.7); the left part is client-written and faked.
    for i in range(5):
        assert _fail_login(client, {"X-Forwarded-For": f"1.2.3.{i}, 203.0.113.7"}).status_code == 401
    assert _fail_login(client, {"X-Forwarded-For": "9.9.9.9, 203.0.113.7"}).status_code == 429
    # A different real client still gets in line.
    assert _fail_login(client, {"X-Forwarded-For": "203.0.113.8"}).status_code == 401


@pytest.mark.parametrize("field", ["student_id", "name"])
def test_lookup_rejects_null_character(loaded, field):
    body = {"student_id": "S00001", "name": "Student 00001"}
    body[field] = body[field][:3] + "\x00" + body[field][3:]
    assert loaded.post("/api/lookup", json=body).status_code == 422


@pytest.mark.parametrize("capacity", ["3000000000", "9" * 5000])
def test_upload_huge_capacity_is_a_row_error(client, auth, capacity):
    data = f"center_code,name,city,address,capacity,lat,lng\nC1,One,Delhi,A,{capacity},28.6,77.2\n"
    r = upload(client, auth, "centers", data)
    assert r.status_code == 400 and r.json()["errors"][0]["column"] == "capacity"


def test_upload_null_character_is_a_row_error(client, auth):
    r = upload(client, auth, "students", "student_id,name,city,address,lat,lng\nS1,Stu\x00,Delhi,A,28.6,77.2\n")
    assert r.status_code == 400 and r.json()["errors"][0]["row"] == 2


def test_upload_oversized_cell_is_a_file_error(client, auth):
    r = upload(client, auth, "students", "student_id,name,city,address,lat,lng\nS1,a,Delhi," + "x" * 200_000 + ",28.6,77.2\n")
    assert r.status_code == 400 and "could not be read" in r.json()["errors"][0]["message"]


def test_lookup_name_with_inner_tab_still_matches(loaded, auth):
    run = run_all(loaded, auth)["greedy"]
    loaded.post(f"/api/runs/{run['id']}/publish", headers=auth)
    assert loaded.post("/api/lookup", json={"student_id": "S00001", "name": "Student\t00001"}).status_code == 200
