"""Crash test.

For every configuration:
  1. Write continuously with sequential IDs (1, 2, 3, ...).
  2. Every ID the server answers "OK" for is added to the "confirmed" list.
  3. After CRASH_SECONDS, while writes are still running: docker kill (like pulling the plug).
  4. Restart the container and measure how long it takes to be ready.
  5. Count how many confirmed IDs still exist.

  lost = confirmed - recovered

Note: docker kill only kills the database PROCESS; the operating system stays up.
Data that is already in the OS buffer (page cache) survives. In a real power
outage that buffer would be lost as well.

Usage:
  python crash_test.py                  # all configurations
  python crash_test.py redis_none pg    # only the selected ones
"""
import sys
import threading
import time

from config import CRASH_SECONDS, TARGETS
from db import RESULTS, connect, docker, ensure_running, save_json, wait_ready

PAYLOAD = "x" * 200
RECOVERY_WORDS = ["not properly shut down", "automatic recovery", "redo starts",
                  "redo done", "ready to accept"]


def prepare(name):
    conn = connect(name)
    if TARGETS[name]["kind"] == "redis":
        conn.flushall()
    else:
        conn.execute("CREATE TABLE IF NOT EXISTS crash_items (id INT PRIMARY KEY, data TEXT)")
        conn.execute("TRUNCATE crash_items")
    conn.close()


def writer(name, acked, errors):
    kind = TARGETS[name]["kind"]
    conn = connect(name)
    i = 0
    try:
        while True:
            i += 1
            if kind == "redis":
                conn.set(f"crash:{i}", PAYLOAD)
            else:
                conn.execute("INSERT INTO crash_items (id, data) VALUES (%s, %s)", (i, PAYLOAD))
            acked.append(i)          # only after the server said OK
    except Exception as e:           # ends up here when the container is killed
        errors.append(type(e).__name__)


def count_recovered(name, acked):
    conn = connect(name)
    if TARGETS[name]["kind"] == "redis":
        present = 0
        for start in range(0, len(acked), 5000):
            pipe = conn.pipeline(transaction=False)
            for i in acked[start:start + 5000]:
                pipe.exists(f"crash:{i}")
            present += sum(pipe.execute())
        conn.close()
        return present, None
    present_ids = {row[0] for row in conn.execute("SELECT id FROM crash_items")}
    # Proof query shown on the slide: confirmed IDs that are missing from the table
    conn.execute("CREATE TEMP TABLE confirmed (id INT PRIMARY KEY)")
    with conn.cursor() as cur:
        with cur.copy("COPY confirmed (id) FROM STDIN") as copy:
            for i in acked:
                copy.write_row((i,))
    missing = conn.execute("""
        SELECT count(*) FROM confirmed c
        LEFT JOIN crash_items p ON p.id = c.id
        WHERE p.id IS NULL""").fetchone()[0]
    conn.close()
    return len(present_ids & set(acked)), missing


def run_one(name):
    t = TARGETS[name]
    label = t["label"].replace("\n", " ")
    print(f"\n=== {label} ===")
    prepare(name)
    acked, errors = [], []
    th = threading.Thread(target=writer, args=(name, acked, errors), daemon=True)
    th.start()
    print(f"  Writing for {CRASH_SECONDS} seconds...")
    time.sleep(CRASH_SECONDS)

    print(f"  docker kill {t['container']}  (while writing)")
    docker("kill", t["container"])
    th.join(timeout=15)
    acked = list(acked)              # copy: nothing is added after this point
    confirmed = len(acked)
    (RESULTS / f"confirmed_{name}.txt").write_text("\n".join(map(str, acked)))

    print("  Restarting...")
    docker("start", t["container"])
    recovery_s = wait_ready(name)
    recovered, missing_rows = count_recovered(name, acked)
    lost = confirmed - recovered
    lost_pct = 100 * lost / confirmed if confirmed else 0.0

    print(f"  Confirmed (got OK): {confirmed:>8,}")
    print(f"  Recovered:          {recovered:>8,}")
    print(f"  Lost:               {lost:>8,}  ({lost_pct:.2f}%)")
    print(f"  Time to ready:      {recovery_s:>8.2f} s")
    if missing_rows is not None:
        print(f"  Proof query (confirmed but missing from the table): {missing_rows} rows")

    log_lines = None
    if t["kind"] == "pg":
        logs = docker("logs", "--tail", "40", t["container"])
        log_lines = [l for l in logs.splitlines() if any(w in l for w in RECOVERY_WORDS)]
        (RESULTS / f"pg_recovery_log_{name}.txt").write_text("\n".join(log_lines))
        print("  PostgreSQL log (recovery from the WAL):")
        for l in log_lines[-4:]:
            print(f"    {l}")

    return dict(label=t["label"], confirmed=confirmed, recovered=recovered, lost=lost,
                lost_pct=lost_pct, recovery_seconds=recovery_s,
                missing_query_rows=missing_rows, pg_log=log_lines,
                writer_error=errors[0] if errors else None)


def main(names):
    ensure_running(names)
    results = {name: run_one(name) for name in names}

    print(f"\n{'Configuration':<32}{'Confirmed':>11}{'Recovered':>11}{'Lost %':>9}")
    for name, r in results.items():
        print(f"{r['label'].replace(chr(10), ' '):<32}{r['confirmed']:>11,}"
              f"{r['recovered']:>11,}{r['lost_pct']:>8.2f}%")

    if set(names) == set(TARGETS):
        save_json("crash.json", results)
        print("\nSaved: results/crash.json")


if __name__ == "__main__":
    selected = sys.argv[1:] or list(TARGETS)
    unknown = [n for n in selected if n not in TARGETS]
    if unknown:
        sys.exit(f"Unknown configuration: {unknown}. Options: {list(TARGETS)}")
    main(selected)
