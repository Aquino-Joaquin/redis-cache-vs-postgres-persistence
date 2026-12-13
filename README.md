# Redis (in-memory cache) vs. PostgreSQL (persistence)

A runnable demo that measures the trade-off between speed and durability.
The dataset is 100,000 synthetic products generated with [Faker](https://faker.readthedocs.io/)
(`generate_data.py`, fixed seed 42, so every run produces the same data).

## What is measured?

| Experiment | Question | File |
| --- | --- | --- |
| Read latency | How fast are PostgreSQL only, cache-aside (PostgreSQL + Redis) and Redis only, for a simple key lookup and for an expensive query? | `bench_reads.py` |
| Hit ratio | How do cache size and access distribution (Zipf / uniform) affect the hit ratio? | `bench_reads.py` |
| Write throughput | How much does each persistence setting cost in write speed? | `bench_writes.py` |
| Crash test | After `docker kill` during writes, how many acknowledged writes are lost? | `crash_test.py` |

Configurations compared (`docker-compose.yml`):

| Container | Setting |
| --- | --- |
| `redis-none` | No persistence (pure cache) |
| `redis-rdb` | RDB snapshot: ≥1000 changes within 5 s |
| `redis-aof-everysec` | AOF, fsync once per second |
| `redis-aof-always` | AOF, fsync on every write |
| `postgres-async` | PostgreSQL, `synchronous_commit=off` |
| `postgres` | PostgreSQL, default (`synchronous_commit=on`) |

The two read workloads:
- **Simple lookup:** `SELECT ... WHERE id = ?` (primary key). Keys follow a Zipf distribution.
- **Expensive query:** price and stock statistics for a category. There is no index on
  `category`, so PostgreSQL scans all 100,000 rows. With cache-aside the result is stored in
  Redis with a TTL of 300 s.

## How to run

Requirements: Docker Desktop, Python 3.10+.

```bash
docker compose up -d
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run_all.py
```

It takes a few minutes. Outputs:
- `results/*.json`: raw measurements
- `charts/*.png`: slide-ready charts
- `results/pg_recovery_log_*.txt`: PostgreSQL's recovery log (replaying the WAL)

Each step can also be run on its own: `generate_data.py`, `bench_reads.py`, `bench_writes.py`,
`crash_test.py [configuration ...]`, `make_charts.py`.

Live demo (data must already be loaded): `python demo_live.py`

To remove everything: `docker compose down -v`

The PostgreSQL containers listen on host ports 55432 and 55433, so they do not clash with a
local PostgreSQL on the default port 5432.

## How is the crash test calculated?

1. Rows are written continuously with sequential IDs; every ID the server answers **OK**
   for counts as "confirmed".
2. While writes are running, the container is killed with `docker kill` (not `docker stop`,
   which shuts down cleanly).
3. The container is restarted and the script counts how many confirmed IDs still exist.
4. `lost = confirmed − recovered`. For PostgreSQL a `LEFT JOIN` query also looks for
   confirmed rows that are missing from the table.

**Important limitation:** `docker kill` only kills the database process; the operating system
keeps running. Data that is in the OS buffer (page cache) but has not been `fsync`ed yet
therefore survives. In a real power outage it would be lost; for example `appendfsync everysec`
can lose up to ~1 second of writes.

## Why a simple key lookup shows almost no difference

When the whole table fits in PostgreSQL's memory, a primary-key lookup is also served from RAM.
The round trip over the network (here through Docker Desktop) then dominates, and it is the
same for both systems. A cache pays off when the result is expensive to compute, which is
what the second read workload shows.

## Environment

Results depend on the hardware. The measurements in the presentation were taken on
macOS + Docker Desktop, with the client and the servers on the same machine.
