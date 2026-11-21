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
