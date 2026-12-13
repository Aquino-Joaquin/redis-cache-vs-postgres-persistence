"""Connections and Docker helpers."""
import json
import subprocess
import time
from pathlib import Path

import numpy as np
import psycopg
import redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from config import PG_BASE, TARGETS

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)


def redis_conn(port):
    # Retries disabled: when the container dies, the error must show up immediately
    return redis.Redis(host="localhost", port=port, socket_timeout=3,
                       socket_connect_timeout=3, retry=Retry(NoBackoff(), 0))


def pg_conn(port):
    return psycopg.connect(port=port, autocommit=True, connect_timeout=3, **PG_BASE)


def connect(name):
    t = TARGETS[name]
    return redis_conn(t["port"]) if t["kind"] == "redis" else pg_conn(t["port"])


def ping(name):
    t = TARGETS[name]
    if t["kind"] == "redis":
        r = redis_conn(t["port"])
        r.ping()
        r.close()
    else:
        with pg_conn(t["port"]) as c:
            c.execute("SELECT 1")


def wait_ready(name, timeout=90):
    """Waits until the server accepts connections; returns the elapsed seconds."""
    start = time.perf_counter()
    while True:
        try:
            ping(name)
            return time.perf_counter() - start
        except psycopg.OperationalError as e:
            if "does not exist" in str(e) or "authentication failed" in str(e):
                raise RuntimeError(
                    f"{name}: connected to a PostgreSQL that is not the Docker one "
                    f"(port {TARGETS[name]['port']} is used by another program)."
                ) from e
            if time.perf_counter() - start > timeout:
                raise RuntimeError(f"{name} was not ready after {timeout} s") from e
            time.sleep(0.1)
        except Exception:
            if time.perf_counter() - start > timeout:
                raise RuntimeError(f"{name} was not ready after {timeout} s")
            time.sleep(0.1)


def docker(*args):
    # stdout + stderr: "docker logs" prints the PostgreSQL log to stderr
    out = subprocess.run(["docker", *args], capture_output=True, text=True, check=True)
    return out.stdout + out.stderr


def ensure_running(names=None):
    names = names or list(TARGETS)
    docker("start", *[TARGETS[n]["container"] for n in names])
    for n in names:
        wait_ready(n)


def latency_stats(lat_ns, total_seconds):
    ms = np.array(lat_ns) / 1e6
    return dict(
        p50_ms=float(np.percentile(ms, 50)),
        p95_ms=float(np.percentile(ms, 95)),
        p99_ms=float(np.percentile(ms, 99)),
        mean_ms=float(ms.mean()),
        ops_per_sec=float(len(ms) / total_seconds),
        n=len(ms),
    )


def save_json(filename, data):
    (RESULTS / filename).write_text(json.dumps(data, indent=2, ensure_ascii=False))


def load_json(filename):
    return json.loads((RESULTS / filename).read_text())
