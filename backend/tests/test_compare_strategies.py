"""Smoke tests for the comparison script. They check structure and properties, never result figures."""

import argparse

import pytest

from scripts.compare_strategies import (
    SHORT_SEATS_NOTE,
    SWEEP_RATIOS,
    collect_runs,
    main,
    summarize,
)
from scripts.generate_data import CENTER_FIELDS, STUDENT_FIELDS, generate_dataset, write_csv

SMALL = ["--students", "300", "--cities", "2", "--runs", "2"]


def small_args(**overrides):
    values = dict(students=300, cities=2, centers_per_city=8, spread_km=12.0, seed=42,
                  runs=3, data_dir=None)
    values.update(overrides)
    return argparse.Namespace(**values)


def test_default_table(capsys):
    assert main(SMALL) == 0
    out = capsys.readouterr().out
    for name in ("random", "greedy", "min_total", "vs_optimal", "["):
        assert name in out
    assert SHORT_SEATS_NOTE not in out


def test_runs_flag(capsys):
    assert main(["--students", "100", "--cities", "2", "--runs", "3"]) == 0
    assert "(3 runs)" in capsys.readouterr().out


def test_sweep(capsys):
    assert main(SMALL + ["--sweep"]) == 0
    out = capsys.readouterr().out
    for ratio in SWEEP_RATIOS:
        assert f"{ratio:.2f}" in out
    assert "min_total" in out


def test_short_seats_hide_vs_optimal(capsys):
    assert main(SMALL + ["--capacity-ratio", "0.8"]) == 0
    out = capsys.readouterr().out
    assert SHORT_SEATS_NOTE in out
    assert "vs_optimal" not in out
    assert "unassigned" in out


def test_data_dir(tmp_path, capsys):
    centers, students = generate_dataset(students=80, cities=2, seed=1)
    write_csv(centers, tmp_path / "centers.csv", CENTER_FIELDS)
    write_csv(students, tmp_path / "students.csv", STUDENT_FIELDS)
    assert main(["--data-dir", str(tmp_path), "--runs", "2"]) == 0
    assert "min_total" in capsys.readouterr().out


def test_sweep_with_data_dir_rejected(tmp_path):
    with pytest.raises(SystemExit):
        main(["--data-dir", str(tmp_path), "--sweep"])


@pytest.mark.parametrize("ratio", [1.0, 1.15, 3.0])
def test_properties_of_summary(ratio):
    runs = collect_runs(small_args(), ratio)
    for run in runs:
        best = run["min_total"]["metrics"]["total_km"]
        assert best <= run["greedy"]["metrics"]["total_km"] + 1e-9
        assert best <= run["random"]["metrics"]["total_km"] + 1e-9
        for record in run.values():
            assert record["vs_optimal"] >= -1e-9

    summary = summarize(runs)
    assert not summary["any_short"]
    for name, stats in summary["strategies"].items():
        for key, s in stats.items():
            if s is not None:
                assert s["min"] <= s["mean"] + 1e-9 and s["mean"] <= s["max"] + 1e-9
    assert summary["strategies"]["min_total"]["vs_optimal"]["max"] == pytest.approx(0.0, abs=1e-9)


def test_summary_drops_vs_optimal_when_short():
    summary = summarize(collect_runs(small_args(), 0.8))
    assert summary["any_short"]
    assert all(s["vs_optimal"] is None for s in summary["strategies"].values())
