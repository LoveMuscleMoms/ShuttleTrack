# ShuttleTrack – Campus Shuttle Management System

CSC 2920 team project · Release 1.0 · Daniel Barry (back end & architecture), Sadhak Chapagain (front end & QA)

ShuttleTrack is a responsive web application that gives students one place to see shuttle routes, stops, published
schedules, estimated arrival times and service alerts, and to find the best route between two points (Dijkstra's
algorithm). Administrators manage routes, stops, schedules, shuttles, drivers and assignments, broadcast delays,
disable routes in an emergency and view usage statistics.

## Requirements

* Python 3.10 or newer
* Flask 3 (`pip install -r requirements.txt`) – everything else is the Python standard library
  (sqlite3, hashlib.scrypt, zoneinfo, unittest)

## Run it

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m shuttletrack.seed        # creates instance/shuttletrack.db with sample data
python run.py                      # http://127.0.0.1:5000
```

Sample accounts (created by the seed script – administrators cannot self-register, BR-2):

| Role          | E-mail             | Password      |
|---------------|--------------------|---------------|
| Administrator | `admin@uncp.edu`   | `Admin2026!`  |
| Student       | `student@uncp.edu` | `Shuttle2026` |

New students can register with any `@uncp.edu` or `@bravemail.uncp.edu` address (configurable, TBD-4).

`python -m shuttletrack.seed` resets the database at any time. Copy `.env.example` to `.env` to change settings.

## Run the tests

```bash
python -m unittest discover -s tests -t .
```

130 tests: unit tests for the Route Finder module (`tests/test_routefinder.py`), acceptance tests that follow the SRS
test cases TC-01-1 … TC-15-3 (`test_auth.py`, `test_student.py`, `test_admin.py`), component tests for the services
(`test_components.py`), and unit, security, performance, reliability and compatibility tests added in the testing
phase (`test_supplementary.py`). The tests use a temporary database and a fixed clock (Wednesday 21 Oct 2026,
2:00 PM) so time-based rules are repeatable. See the Software Testing report for the full results.

Load test (200 concurrent users) against a running server. Needs `pip install gunicorn`, which runs on macOS and
Linux only:

```bash
gunicorn -w 4 -b 127.0.0.1:5056 "shuttletrack:create_app()"
python tests/load_check.py http://127.0.0.1:5056 200
```

## Static website (GitHub Pages)

`site/` is a browser-only version of ShuttleTrack that GitHub Pages hosts at
**https://lovemusclemoms.github.io/ShuttleTrack/**. It has the same student and administrator features, with the
business rules ported to JavaScript (`site/js/services.js`) and the Route Finder ported to `site/js/routefinder.js`
(it returns the same plans as the Python module for every stop pair). There is no server: each visitor's data is
saved in their own browser (localStorage), starting from the same sample data as `python -m shuttletrack.seed`.
"Reset demo data" at the bottom of every page starts over.

Run it locally with `python -m http.server -d site 8000` and open http://127.0.0.1:8000. The `gh-pages` branch
holds the published copy of `site/`.

## Deploy (GitHub + Render)

The live site runs on [Render](https://render.com) straight from this GitHub repo. GitHub Pages can only host
static files, so it can't run the Flask server and database.

1. Sign in at [dashboard.render.com](https://dashboard.render.com) with GitHub.
2. **New → Blueprint**, pick this repository. Render reads `render.yaml`, installs the requirements and starts
   `gunicorn wsgi:app` with a generated `SECRET_KEY`.
3. Every push to `main` redeploys. GitHub Actions (`.github/workflows/tests.yml`) runs the 130 tests on each push.

On the free plan the database is temporary: it is re-seeded with the sample data whenever the service restarts,
and the first visit after about 15 idle minutes takes roughly a minute while the service wakes up.

## Project layout (layered MVC – see SDD §2)

```
run.py                         start the development server
shuttletrack/
  __init__.py                  application factory (create_app)
  config.py                    settings from environment / .env
  container.py                 composition root – wires repositories and services
  web/                         Presentation layer (controllers)
    auth_views.py              UC-01, UC-02
    student_views.py           UC-03 – UC-08
    admin_views.py             UC-09 – UC-15
    api.py                     REST/JSON API
    security.py                sessions, 30-min timeout, RBAC, CSRF
  templates/, static/          Views (Jinja templates, CSS, small JS)
  services/                    Business layer – all rules live here
  routefinder/                 Self-contained Route Finder (Graph, MinHeap, Dijkstra)
  repositories/                Data-access layer – all SQL lives here
  models.py                    Entity classes
  schema.sql                   Database schema (SDD §7)
  seed.py                      Sample data
tests/
```

## Main REST endpoints

All require a logged-in session; POST requests need the `X-CSRF-Token` header.

| Method | Path | Purpose |
|--------|------|---------|
| GET  | `/api/routes` | Routes with status and next departure (UC-03) |
| GET  | `/api/routes/<id>` | Ordered stops and next times (UC-04) |
| GET  | `/api/routes/<id>/schedule?day=0-6` | Published timetable (UC-05) |
| GET  | `/api/stops`, `/api/stops/<id>/arrivals` | Stops; next 3 ETAs per route (UC-06) |
| POST | `/api/finder/search` `{"origin": 1, "destination": "landmark:Walmart"}` | Route Finder (UC-07) |
| GET  | `/api/alerts` | Active alerts (UC-08) |

## Deployment notes

Set `SHUTTLETRACK_ENV=production` and a long random `SECRET_KEY`, run behind a TLS-terminating reverse proxy
(HTTPS only, CI-1) with a production WSGI server, e.g. `gunicorn "shuttletrack:create_app()"`. Back up
`instance/shuttletrack.db` daily (NFR-SA-6) and run `flask --app shuttletrack purge-audit` daily (NFR-SE-7).
The repository layer is the only code that touches SQL, so it can be switched to PostgreSQL later without
changing services or views.
