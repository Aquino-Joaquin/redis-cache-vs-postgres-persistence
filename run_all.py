"""Runs the whole experiment in order: data → reads → writes → crash → charts."""
import subprocess
import sys
import time

STEPS = [
    ("Data generation (Faker)", ["generate_data.py"]),
    ("Read tests", ["bench_reads.py"]),
    ("Write tests", ["bench_writes.py"]),
    ("Crash tests", ["crash_test.py"]),
    ("Charts", ["make_charts.py"]),
]

if __name__ == "__main__":
    t0 = time.time()
    for title, args in STEPS:
        print(f"\n{'=' * 60}\n{title}\n{'=' * 60}")
        subprocess.run([sys.executable, *args], check=True)
    print(f"\nDone ({(time.time() - t0) / 60:.1f} min). Charts: charts/  Results: results/")
