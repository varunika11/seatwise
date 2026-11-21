from pathlib import Path

from scripts.import_csv import main

SAMPLE = Path(__file__).resolve().parents[2] / "sample_data"


def test_imports_sample_files(tmp_path, capsys):
    url = f"sqlite:///{tmp_path / 'cli.db'}"
    code = main(["--centers", str(SAMPLE / "centers.csv"), "--students", str(SAMPLE / "students.csv"),
                 "--database-url", url])
    out = capsys.readouterr().out
    assert code == 0
    assert "centers: imported" in out and "students: imported" in out


def test_bad_file_exits_1_and_lists_errors(tmp_path, capsys):
    bad = tmp_path / "centers.csv"
    bad.write_text("center_code,name,city,address,capacity,lat,lng\n"
                   "A,Center A,Delhi,Addr,0,28.6,77.2\n"
                   "B,Center B,Delhi,Addr,5,north,77.2\n", encoding="utf-8")
    code = main(["--centers", str(bad), "--database-url", f"sqlite:///{tmp_path / 'cli.db'}"])
    out = capsys.readouterr().out
    assert code == 1
    assert "REJECTED" in out
    assert "row 2 [capacity]" in out and "row 3 [lat]" in out


def test_geocode_flag_passes_a_geocoder(tmp_path, capsys, monkeypatch):
    import httpx

    from app.services import geocoding

    built = []

    def fake_make_geocoder(session_factory):
        client = httpx.Client(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json=[{"lat": "28.63", "lon": "77.22", "addresstype": "road"}])))
        geo = geocoding.Geocoder(session_factory, client=client, user_agent="seatwise-test/1",
                                 sleep=lambda s: None)
        built.append(geo)
        return geo

    monkeypatch.setattr(geocoding, "make_geocoder", fake_make_geocoder)
    students = tmp_path / "students.csv"
    students.write_text("student_id,name,city,address,lat,lng\n"
                        "S1,Student 1,Delhi,1 Janpath,,\n", encoding="utf-8")
    code = main(["--students", str(students), "--geocode", "--database-url", f"sqlite:///{tmp_path / 'cli.db'}"])
    out = capsys.readouterr().out
    assert code == 0 and len(built) == 1
    assert "imported 1 of 1" in out and "geocoded 1, cache hits 0" in out


def test_without_geocode_flag_no_lookup(tmp_path, capsys):
    students = tmp_path / "students.csv"
    students.write_text("student_id,name,city,address,lat,lng\n"
                        "S1,Student 1,Delhi,1 Janpath,,\n", encoding="utf-8")
    code = main(["--students", str(students), "--database-url", f"sqlite:///{tmp_path / 'cli.db'}"])
    assert code == 1 and "address lookup not enabled" in capsys.readouterr().out
