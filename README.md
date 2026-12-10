# SeatWise

SeatWise assigns exam students to centers in their own city, keeping travel short without overfilling any center.

Sending everyone to their nearest center doesn't work, because popular centers run out of seats. SeatWise treats this as an optimization problem and compares three ways of solving it.

![Admin dashboard comparing the three strategies](docs/dashboard.png)

## Features

**For the admin**
- Upload centers and students as CSV files. If any row is wrong, nothing is imported and every error is listed.
- Run all three strategies and compare total, average and longest distances.
- See how full each center is, who couldn't be placed, and everything on a map.
- Publish one run for students and export it as CSV.

**For students**
- Find your center with your student ID and name. No account needed.

![Student lookup result](docs/lookup.png)

## Results

| Strategy | How it works | Average distance | Longest trip | Total vs optimal |
|---|---|---|---|---|
| Random | Ignores distance (baseline) | 21.26 km | 64.54 km | +89.6% |
| Greedy | Each student in turn gets the nearest center with a free seat | 12.80 km | 60.19 km | +13.4% |
| Min-total ("Optimal" in the app) | Finds the smallest possible total distance | **11.29 km** | **47.46 km** | optimal |

These are means over 10 synthetic datasets, each with 2,000 students, 5 cities, 8 centers per city and 15% spare seats.

Greedy does worse when seats are tight: 18.1% above optimal with no spare seats, but only 4.3% with three seats per student.

Reproduce both results (no database needed, after the [setup](#run-it-locally) steps 1 and 2):

```
python backend/scripts/compare_strategies.py --students 2000
python backend/scripts/compare_strategies.py --students 2000 --sweep
```

## How it works

```mermaid
flowchart LR
    B[React + Leaflet] -->|/api| F[FastAPI]
    F --> A[Allocation module<br/>numpy + scipy]
    F --> P[(PostgreSQL)]
    F -->|rows without coordinates| N[Nominatim geocoding]
```

Each city is solved separately. For min-total, every center is split into one slot per seat. Matching students to slots is then the classic assignment problem, which SciPy's `linear_sum_assignment` solves exactly.

If a city has too few seats, as many students as possible are placed and the rest are flagged.

The allocation code in [`backend/app/allocation`](backend/app/allocation) uses no database or web code, so the API, tests and comparison script all share it.

**Stack:** Python, FastAPI, SQLAlchemy, PostgreSQL, NumPy, SciPy, React, Vite, Leaflet, pytest, Vitest

## Run it locally

You need Python 3.14, Node.js 24 and Docker.

**1. Get the code and create a virtual environment**

```
git clone https://github.com/varunika11/seatwise.git
cd seatwise
python -m venv .venv
```

Activate it on Windows (PowerShell). The first line allows scripts in this window only:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.venv\Scripts\Activate.ps1
```

Or on macOS/Linux:

```bash
source .venv/bin/activate
```

**2. Install the dependencies**

```
pip install -r backend/requirements-dev.txt
```

**3. Create your settings file**

Copy `.env.example` to `.env`, then change `ADMIN_PASSWORD` and `JWT_SECRET`. The app won't start with the example values. This command generates a suitable secret:

```
python -c "import secrets; print(secrets.token_hex(32))"
```

**4. Start the database and build the frontend**

```
docker compose up -d --wait db
cd frontend
npm ci
npm run build
```

**5. Start the app**

```
cd ../backend
uvicorn app.main:create_app --factory
```

**6. Try it**

1. Log in at <http://127.0.0.1:8000/admin/login>.
2. Upload `sample_data/centers.csv` and `sample_data/students.csv`.
3. Click **Run comparison**, then publish a run.
4. At <http://127.0.0.1:8000>, look up ID `S00001`, name `Student 00001`.

Interactive API docs are at <http://127.0.0.1:8000/docs>. For frontend development, run `npm run dev` in `frontend/` while the app is running.

## Tests

From the repository root:

```
cd backend
pytest
cd ../frontend
npm test
```

Backend tests use in-memory SQLite, so they don't need Docker.

## CSV format

| File | Columns |
|---|---|
| Centers | `center_code, name, city, address, capacity, lat, lng` |
| Students | `student_id, name, city, address, lat, lng` |

All columns must be in the header, and coordinates must be inside India. If a row's `lat` and `lng` are both blank, its address is looked up, with at most 20 new lookups per upload.

## Limitations

- **Distances are straight lines,** not road distances.
- **Min-total lowers the total, not each trip.** One student may still travel far.
- **Large cities are limited.** Min-total refuses a city needing more than 4 million student-seat combinations, or about 2,000 students with 2,000 seats.
- **Address lookup can be imprecise** and sends addresses to OpenStreetMap's public Nominatim service. For real student data, supply coordinates.
- **Security is basic.** There is one admin account, the login token is kept in browser `localStorage`, and rate limits reset when the app restarts.
- **Replacing data clears results.** Each upload replaces that table and deletes earlier runs.

All names and addresses in `sample_data` are synthetic.

## License

[MIT](LICENSE). Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
