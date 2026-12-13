"""Live demo for the presentation (~2 minutes). Data must be loaded first (generate_data.py).

  1. Short read comparison: simple lookup and expensive query, with and without Redis
  2. Crash test: Redis without persistence vs PostgreSQL
"""
import bench_reads
import crash_test


def pause(msg):
    input(f"\n>>> {msg} [Enter]")


if __name__ == "__main__":
    pause("1) Read speed: PostgreSQL vs Redis cache")
    bench_reads.main(quick=True)
    pause("2) Crash test: docker kill while writing")
    crash_test.main(["redis_none", "pg"])
