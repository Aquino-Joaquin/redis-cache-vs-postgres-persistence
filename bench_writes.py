"""Write test: N_WRITES single writes on every persistence configuration.

Each write is its own request (no pipelining), so the cost of fsync is visible.
"""
import json
import time

from config import N_WRITES, TARGETS
from db import connect, ensure_running, latency_stats, save_json

PAYLOAD = json.dumps({
    "name": "Ergonomic Blue Chair", "category": "Office", "price": 349.90, "stock": 120,
    "description": "Adjustable chair with lumbar support, designed for long working hours.",
})


def prepare(name, conn):
    if TARGETS[name]["kind"] == "redis":
        conn.flushall()
    else:
        conn.execute("CREATE TABLE IF NOT EXISTS write_test (id INT PRIMARY KEY, data TEXT)")
        conn.execute("TRUNCATE write_test")


def write_one(name, conn, i):
    if TARGETS[name]["kind"] == "redis":
        conn.set(f"w:{i}", PAYLOAD)
    else:
        conn.execute("INSERT INTO write_test (id, data) VALUES (%s, %s)", (i, PAYLOAD))


def main():
    ensure_running()
    results = {}
    print(f"Write test: {N_WRITES:,} writes per configuration\n")
    print(f"{'Configuration':<32}{'p50 (ms)':>10}{'p95 (ms)':>10}{'ops/s':>12}")
    for name, t in TARGETS.items():
        conn = connect(name)
        prepare(name, conn)
        lat = []
        t_start = time.perf_counter()
        for i in range(1, N_WRITES + 1):
            t0 = time.perf_counter_ns()
            write_one(name, conn, i)
            lat.append(time.perf_counter_ns() - t0)
        s = latency_stats(lat, time.perf_counter() - t_start)
        s["label"] = t["label"]
        results[name] = s
        prepare(name, conn)   # clean up
        conn.close()
        print(f"{t['label'].replace(chr(10), ' '):<32}{s['p50_ms']:>10.3f}"
              f"{s['p95_ms']:>10.3f}{s['ops_per_sec']:>12,.0f}")
    save_json("writes.json", results)
    print("\nSaved: results/writes.json")


if __name__ == "__main__":
    main()
