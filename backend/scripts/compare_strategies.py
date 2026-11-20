"""Compare allocation strategies (random, greedy, min_total) on synthetic or CSV data.

Each comparison is repeated over several seeds and reported as mean [min..max],
so one lucky dataset can't drive the conclusion. No database needed.

Usage:
    python backend/scripts/compare_strategies.py --students 2000
    python backend/scripts/compare_strategies.py --students 2000 --sweep
    python backend/scripts/compare_strategies.py --data-dir sample_data
"""

import argparse
import csv
import sys
from pathlib import Path

# Let `python backend/scripts/<this file>` import the `app` and `scripts` packages.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.allocation.citywise import allocate_all  # noqa: E402
from app.allocation.strategies import STRATEGIES, ProblemTooLargeError  # noqa: E402
from scripts.generate_data import add_dataset_args, generate_dataset  # noqa: E402

SWEEP_RATIOS = (1.0, 1.15, 1.5, 3.0)
SHORT_SEATS_NOTE = (
    "Seats are short, so each strategy leaves out different students. "
    "Totals are not directly comparable."
)


# --- data --------------------------------------------------------------------

def to_inputs(center_rows, student_rows):
    """Convert CSV-style rows into the dicts allocate_all expects."""
    centers = [
        {"id": r["center_code"], "city": r["city"], "lat": float(r["lat"]),
         "lng": float(r["lng"]), "capacity": int(r["capacity"])}
        for r in center_rows
    ]
    students = [
        {"id": r["student_id"], "city": r["city"], "lat": float(r["lat"]), "lng": float(r["lng"])}
        for r in student_rows
    ]
    return centers, students


def read_dataset(data_dir):
    data_dir = Path(data_dir)
    with (data_dir / "centers.csv").open(newline="", encoding="utf-8") as f:
        center_rows = list(csv.DictReader(f))
    with (data_dir / "students.csv").open(newline="", encoding="utf-8") as f:
        student_rows = list(csv.DictReader(f))
    return to_inputs(center_rows, student_rows)


# --- running -----------------------------------------------------------------

def run_once(centers, students, seed):
    """Run every strategy on one dataset. Returns {strategy: record}."""
    run = {}
    for name in STRATEGIES:
        try:
            result = allocate_all(name, students, centers, seed=seed)
            run[name] = {"metrics": result.metrics, "cities": result.cities,
                         "all_feasible": result.all_feasible, "skipped": None}
        except ProblemTooLargeError as e:
            run[name] = {"metrics": None, "cities": None, "all_feasible": None, "skipped": str(e)}

    # vs_optimal only makes sense when everyone is placed and min_total ran.
    best = run["min_total"]["metrics"]
    feasible = all(r["all_feasible"] for r in run.values() if r["skipped"] is None)
    for record in run.values():
        record["vs_optimal"] = None
        if record["skipped"] is None and best is not None and feasible and best["total_km"] > 0:
            record["vs_optimal"] = record["metrics"]["total_km"] / best["total_km"] - 1
    return run


def collect_runs(args, capacity_ratio):
    """One run per seed: seed, seed+1, ..., seed+runs-1."""
    seeds = range(args.seed, args.seed + args.runs)
    if args.data_dir:
        centers, students = read_dataset(args.data_dir)
        return [run_once(centers, students, seed) for seed in seeds]  # only random's seed varies
    runs = []
    for seed in seeds:
        center_rows, student_rows = generate_dataset(
            students=args.students, cities=args.cities, centers_per_city=args.centers_per_city,
            capacity_ratio=capacity_ratio, spread_km=args.spread_km, seed=seed,
        )
        runs.append(run_once(*to_inputs(center_rows, student_rows), seed))
    return runs


# --- summarising -------------------------------------------------------------

def _stats(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return {"mean": sum(values) / len(values), "min": min(values), "max": max(values)}


def summarize(runs):
    """Aggregate a list of run_once() results into mean/min/max per strategy."""
    any_short = any(r["all_feasible"] is False for run in runs for r in run.values())
    min_total_skipped = any(run["min_total"]["skipped"] for run in runs)
    skips = sorted({r["skipped"] for run in runs for r in run.values() if r["skipped"]})

    strategies = {}
    for name in STRATEGIES:
        done = [run[name]["metrics"] for run in runs if run[name]["skipped"] is None]
        strategies[name] = {
            key: _stats([m[key] for m in done])
            for key in ("assigned", "unassigned", "avg_km", "max_km", "total_km", "runtime_ms")
        }
        valid = not any_short and not min_total_skipped
        strategies[name]["vs_optimal"] = (
            _stats([run[name]["vs_optimal"] for run in runs]) if valid else None
        )
    return {"strategies": strategies, "any_short": any_short,
            "min_total_skipped": min_total_skipped, "skips": skips}


# --- printing ----------------------------------------------------------------

def _fmt_range(s, digits=2):
    if s is None:
        return "n/a"
    return f"{s['mean']:.{digits}f} [{s['min']:.{digits}f}..{s['max']:.{digits}f}]"


def _fmt_pct_range(s):
    if s is None:
        return "n/a"
    return f"{100 * s['mean']:+.1f}% [{100 * s['min']:+.1f}..{100 * s['max']:+.1f}]"


def format_table(headers, rows):
    widths = [max(len(str(x)) for x in col) for col in zip(headers, *rows)]
    line = lambda cells: "  ".join(str(c).ljust(w) for c, w in zip(cells, widths)).rstrip()
    return "\n".join([line(headers)] + [line(r) for r in rows])


def print_city_table(run):
    cities = next(r["cities"] for r in run.values() if r["cities"] is not None)
    rows = [[c["city"], c["students"], c["centers"], c["seats"], "yes" if c["feasible"] else "no"]
            for c in cities]
    print("Cities (first seed):")
    print(format_table(["city", "students", "centers", "seats", "feasible"], rows))


def print_comparison(summary):
    show_vs = not summary["any_short"]
    headers = ["strategy", "assigned", "unassigned", "avg_km", "max_km", "total_km"]
    headers += ["vs_optimal"] if show_vs else []
    headers += ["runtime_ms"]
    rows = []
    for name, s in summary["strategies"].items():
        row = [name, _fmt_range(s["assigned"], 1), _fmt_range(s["unassigned"], 1),
               _fmt_range(s["avg_km"]), _fmt_range(s["max_km"]), _fmt_range(s["total_km"], 1)]
        if show_vs:
            row.append(_fmt_pct_range(s["vs_optimal"]))
        row.append("n/a" if s["runtime_ms"] is None else f"{s['runtime_ms']['mean']:.1f}")
        rows.append(row)
    print(format_table(headers, rows))
    if summary["any_short"]:
        print(SHORT_SEATS_NOTE)
    for msg in summary["skips"]:
        print(f"skipped: {msg}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_dataset_args(parser)
    parser.add_argument("--runs", type=int, default=10, help="number of seeds to average over")
    parser.add_argument("--sweep", action="store_true",
                        help=f"repeat for capacity ratios {', '.join(map(str, SWEEP_RATIOS))}")
    parser.add_argument("--data-dir", help="read centers.csv and students.csv instead of generating")
    args = parser.parse_args(argv)

    if args.runs < 1:
        parser.error("--runs must be >= 1")
    if args.sweep and args.data_dir:
        parser.error("--sweep varies generated capacity, so it can't be combined with --data-dir")

    seeds = f"seeds {args.seed}..{args.seed + args.runs - 1} ({args.runs} runs)"
    try:
        if args.sweep:
            print(f"Sweep: {args.cities} cities x {args.centers_per_city} centers, "
                  f"{args.students} students, {seeds}")
            print("Mean vs_optimal per capacity ratio (total distance above min_total):")
            rows, notes = [], set()
            for ratio in SWEEP_RATIOS:
                summary = summarize(collect_runs(args, ratio))
                cells = []
                for name in STRATEGIES:
                    s = summary["strategies"][name]["vs_optimal"]
                    cells.append("n/a" if s is None else f"{100 * s['mean']:+.1f}%")
                if summary["any_short"]:
                    notes.add(SHORT_SEATS_NOTE)
                notes.update(f"skipped: {m}" for m in summary["skips"])
                rows.append([f"{ratio:.2f}"] + cells)
            print(format_table(["ratio", *STRATEGIES], rows))
            for note in sorted(notes):
                print(note)
            return 0

        runs = collect_runs(args, args.capacity_ratio)
        if args.data_dir:
            print(f"Dataset: {args.data_dir}; --runs varies only the random strategy's seed, {seeds}")
        else:
            print(f"Dataset: {args.cities} cities x {args.centers_per_city} centers, {args.students} "
                  f"students, capacity ratio {args.capacity_ratio}, {seeds}")
        print_city_table(runs[0])
        print()
        print("Results, mean [min..max] over runs:")
        print_comparison(summarize(runs))
        return 0
    except ValueError as e:
        parser.error(str(e))


if __name__ == "__main__":
    raise SystemExit(main())
