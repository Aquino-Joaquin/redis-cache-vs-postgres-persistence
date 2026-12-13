"""Read tests.

1) Simple lookup by primary key: PostgreSQL only / cache-aside / Redis only
2) Expensive query (category statistics, scans all rows): PostgreSQL only / cache-aside
3) Hit ratio as a function of cache size (maxmemory) and access distribution

The access pattern is Zipf: a few "popular" products are requested very often,
as in real traffic.
Usage: python bench_reads.py [--quick]
"""
import json
import random
import sys
import time

import numpy as np

from config import (CACHE_TARGET, CACHE_TTL, DB_TARGET, HIT_RATIO_SIZES_MB, N_HEAVY_READS,
                    N_PRODUCTS, N_READS, READ_LABELS, SEED)
from db import connect, latency_stats, save_json, wait_ready
from generate_data import CATEGORIES

QUERY = ("SELECT id, name, category, price, stock, description, created_at "
         "FROM products WHERE id = %s")
KEYS = ["id", "name", "category", "price", "stock", "description", "created_at"]

# No index on category: PostgreSQL has to scan all 100,000 rows every time
HEAVY_QUERY = ("SELECT count(*), round(avg(price), 2), sum(stock), min(price), max(price) "
               "FROM products WHERE category = %s")


def zipf_ids(n_reads, rng, s=1.0):
    """Zipf distribution: the k-th most popular product is requested with probability ~ 1/k^s."""
    ranks = np.arange(1, N_PRODUCTS + 1)
    p = 1.0 / ranks ** s
    p /= p.sum()
    popularity_order = rng.permutation(N_PRODUCTS) + 1   # which product has which rank
    return popularity_order[rng.choice(N_PRODUCTS, size=n_reads, p=p)]


def uniform_ids(n_reads, rng):
    return rng.integers(1, N_PRODUCTS + 1, size=n_reads)


def to_json(row):
    return json.dumps(dict(zip(KEYS, row)), default=str)


def fetch_pg(cur, pid):
    cur.execute(QUERY, (int(pid),))
    return cur.fetchone()


def fetch_heavy(cur, category):
    cur.execute(HEAVY_QUERY, (category,))
    return cur.fetchone()


def get_cache_aside(r, cur, pid):
    """Look in Redis first; on a miss read PostgreSQL and store the result. (hit?, value)"""
    key = f"product:{pid}"
    cached = r.get(key)
    if cached is not None:
        return True, cached
    value = to_json(fetch_pg(cur, pid))
    r.set(key, value, ex=CACHE_TTL)
    return False, value


def get_heavy_cache_aside(r, cur, category):
    key = f"stats:{category}"
    cached = r.get(key)
    if cached is not None:
        return True, cached
    value = json.dumps(fetch_heavy(cur, category), default=str)
    r.set(key, value, ex=CACHE_TTL)
    return False, value


def measure(fn, items, count_hits=False):
    """Runs fn(item) for every item; returns latency stats and the hit ratio.

    With count_hits, fn must return (hit, value)."""
    lat, hits = [], 0
    t_start = time.perf_counter()
    for item in items:
        t0 = time.perf_counter_ns()
        result = fn(item)
        lat.append(time.perf_counter_ns() - t0)
        if count_hits:
            hits += result[0]
    stats = latency_stats(lat, time.perf_counter() - t_start)
    return stats, hits / len(items)


def run_pg_only(cur, ids):
    for pid in ids[:1000]:          # warm-up
        fetch_pg(cur, pid)
    return measure(lambda pid: fetch_pg(cur, pid), ids)[0]


def run_cache_aside(r, cur, ids):
    r.flushall()                    # start with a cold cache
    stats, hit_ratio = measure(lambda pid: get_cache_aside(r, cur, pid), ids, count_hits=True)
    stats["hit_ratio"] = hit_ratio
    return stats


def run_redis_only(r, cur, ids):
    r.flushall()
    cur.execute("SELECT id, name, category, price, stock, description, created_at FROM products")
    pipe = r.pipeline(transaction=False)
    for i, row in enumerate(cur):
        pipe.set(f"product:{row[0]}", to_json(row))
        if i % 5000 == 4999:
            pipe.execute()
    pipe.execute()
    for pid in ids[:1000]:          # warm-up
        r.get(f"product:{pid}")
    return measure(lambda pid: r.get(f"product:{pid}"), ids)[0]


def run_heavy_pg(cur, categories):
    for c in CATEGORIES:            # warm-up
        fetch_heavy(cur, c)
    return measure(lambda c: fetch_heavy(cur, c), categories)[0]


def run_heavy_cache(r, cur, categories):
    r.flushall()
    stats, hit_ratio = measure(lambda c: get_heavy_cache_aside(r, cur, c), categories, count_hits=True)
    stats["hit_ratio"] = hit_ratio
    return stats


def hit_ratio_experiment(r, cur, n_reads, rng):
    results = {"sizes_mb": HIT_RATIO_SIZES_MB, "zipf": [], "uniform": []}
    r.config_set("maxmemory-policy", "allkeys-lru")
    try:
        for dist, gen in [("zipf", zipf_ids), ("uniform", uniform_ids)]:
            for mb in HIT_RATIO_SIZES_MB:
                r.flushall()
                r.config_set("maxmemory", f"{mb}mb")
                ids = gen(n_reads, rng)
                hits = sum(get_cache_aside(r, cur, pid)[0] for pid in ids)
                results[dist].append(hits / n_reads)
                print(f"  {dist:<8} {mb:>3} MB  hit ratio = {hits / n_reads:6.1%}")
    finally:
        r.config_set("maxmemory", "0")
        r.flushall()
    return results


def print_table(title, results, keys):
    print(f"\n{title}")
    print(f"{'Scenario':<30}{'p50 (ms)':>10}{'p95 (ms)':>10}{'ops/s':>12}{'hit ratio':>11}")
    for key in keys:
        s = results[key]
        hr = f"{s['hit_ratio']:.1%}" if "hit_ratio" in s else "-"
        print(f"{READ_LABELS[key]:<30}{s['p50_ms']:>10.3f}{s['p95_ms']:>10.3f}"
              f"{s['ops_per_sec']:>12,.0f}{hr:>11}")


def main(quick=False):
    n_reads = 2_000 if quick else N_READS
    n_heavy = 200 if quick else N_HEAVY_READS
    rng = np.random.default_rng(SEED)
    random.seed(SEED)
    wait_ready(CACHE_TARGET)
    wait_ready(DB_TARGET)
    r = connect(CACHE_TARGET)
    pg = connect(DB_TARGET)
    cur = pg.cursor()
    r.config_set("maxmemory", "0")

    ids = zipf_ids(n_reads, rng)
    categories = [random.choice(CATEGORIES) for _ in range(n_heavy)]
    print(f"Read test: {n_reads:,} simple lookups (Zipf), {n_heavy:,} expensive queries")
    results = {"pg_only": run_pg_only(cur, ids)}
    if not quick:                   # the live demo skips the cold-cache row
        results["cache_aside"] = run_cache_aside(r, cur, ids)
    results["redis_only"] = run_redis_only(r, cur, ids)
    results["heavy_pg"] = run_heavy_pg(cur, categories)
    results["heavy_cache"] = run_heavy_cache(r, cur, categories)
    for key, s in results.items():
        s["label"] = READ_LABELS[key]

    print_table("1) Simple lookup by primary key", results,
                [k for k in ["pg_only", "cache_aside", "redis_only"] if k in results])
    simple = results["pg_only"]["p50_ms"] / results["redis_only"]["p50_ms"]
    print(f"=> Redis vs PostgreSQL (p50): {simple:.1f}x")

    print_table("2) Expensive query (category statistics over all rows)", results,
                ["heavy_pg", "heavy_cache"])
    heavy = results["heavy_pg"]["p50_ms"] / results["heavy_cache"]["p50_ms"]
    print(f"=> With the Redis cache: {heavy:.0f}x faster (p50)\n")

    if quick:
        r.flushall()
        return
    save_json("reads.json", results)

    print("Hit ratio experiment (cache size x access distribution):")
    save_json("hit_ratio.json", hit_ratio_experiment(r, cur, n_reads, rng))
    print("\nSaved: results/reads.json, results/hit_ratio.json")


if __name__ == "__main__":
    main(quick="--quick" in sys.argv)
