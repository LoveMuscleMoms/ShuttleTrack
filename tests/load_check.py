"""Concurrent load check for NFR-PE-4 (not collected by unittest discovery).
Usage: python tests/load_check.py http://127.0.0.1:5056 200
Every simulated user logs in once, then all users hit the server at the same moment:
five page/API reads plus one Route Finder search each."""
import http.client
import json
import re
import statistics
import sys
import threading
import time
from urllib.parse import urlencode, urlparse

base, users = sys.argv[1], int(sys.argv[2])
host = urlparse(base)
lat, errors, lock = [], [], threading.Lock()


def call(conn, method, path, cookie, body=None, headers=None):
    h = {"Cookie": cookie} if cookie else {}
    h.update(headers or {})
    t0 = time.perf_counter()
    conn.request(method, path, body=body, headers=h)
    r = conn.getresponse()
    data = r.read()
    return r.status, data, r.getheader("Set-Cookie"), time.perf_counter() - t0


def user_session(barrier):
    try:
        conn = http.client.HTTPConnection(host.hostname, host.port, timeout=60)
        _, data, sc, _ = call(conn, "GET", "/login", None)
        cookie = sc.split(";")[0]
        token = re.search(rb'name="csrf_token" value="([^"]+)"', data).group(1).decode()
        body = urlencode({"csrf_token": token, "email": "student@uncp.edu", "password": "Shuttle2026"})
        st, _, sc, _ = call(conn, "POST", "/login", cookie, body, {"Content-Type": "application/x-www-form-urlencoded"})
        assert st == 302, f"login {st}"
        cookie = sc.split(";")[0]
        barrier.wait()                                   # all users now hit the server at the same moment
        for path in ("/api/routes", "/api/stops/3/arrivals", "/", "/stops/3", "/api/routes/1/schedule"):
            st, _, _, dt = call(conn, "GET", path, cookie)
            with lock:
                lat.append((path, st, dt))
        _, data, _, _ = call(conn, "GET", "/finder", cookie)
        tok = re.search(rb'name="csrf_token" value="([^"]+)"', data).group(1).decode()
        st, _, _, dt = call(conn, "POST", "/api/finder/search", cookie,
                            json.dumps({"origin": 1, "destination": "landmark:Walmart"}),
                            {"Content-Type": "application/json", "X-CSRF-Token": tok})
        with lock:
            lat.append(("POST /api/finder/search", st, dt))
        conn.close()
    except Exception as e:                               # noqa: BLE001
        with lock:
            errors.append(repr(e))
        try:
            barrier.abort()
        except Exception:                                # noqa: BLE001
            pass


barrier = threading.Barrier(users)
threads = [threading.Thread(target=user_session, args=(barrier,)) for _ in range(users)]
t0 = time.perf_counter()
for t in threads:
    t.start()
for t in threads:
    t.join()
total = time.perf_counter() - t0
ok = [x for x in lat if x[1] == 200]
dts = sorted(x[2] for x in ok)
print(f"simulated concurrent users : {users}")
print(f"requests completed         : {len(lat)}  (HTTP 200: {len(ok)}, other: {len(lat) - len(ok)})")
print(f"client errors/exceptions   : {len(errors)} {errors[:3]}")
if dts:
    print(f"response time avg / median : {statistics.mean(dts) * 1000:.0f} ms / {statistics.median(dts) * 1000:.0f} ms")
    print(f"response time p95 / max    : {dts[int(len(dts) * 0.95) - 1] * 1000:.0f} ms / {dts[-1] * 1000:.0f} ms")
print(f"wall time (login+requests) : {total:.1f} s")
