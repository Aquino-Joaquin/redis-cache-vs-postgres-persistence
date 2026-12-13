"""All experiment settings in one place."""

N_PRODUCTS = 100_000      # number of synthetic products
N_READS = 20_000          # requests per simple-lookup read scenario
N_HEAVY_READS = 2_000     # requests per expensive-query scenario
N_WRITES = 5_000          # writes per configuration
CRASH_SECONDS = 8         # seconds of writing before the container is killed
CACHE_TTL = 300           # cache-aside TTL (seconds)
HIT_RATIO_SIZES_MB = [2, 5, 10, 20, 40]
SEED = 42

PG_BASE = dict(host="localhost", user="demo", password="demo", dbname="demo")

# Configurations for the write and crash tests, ordered by durability
TARGETS = {
    "redis_none": dict(kind="redis", port=6380, container="redis-none",
                       label="Redis\n(no persistence)"),
    "redis_rdb": dict(kind="redis", port=6381, container="redis-rdb",
                      label="Redis\nRDB (5 s)"),
    "redis_aof_everysec": dict(kind="redis", port=6382, container="redis-aof-everysec",
                               label="Redis\nAOF everysec"),
    "redis_aof_always": dict(kind="redis", port=6383, container="redis-aof-always",
                             label="Redis\nAOF always"),
    "pg_async": dict(kind="pg", port=55433, container="postgres-async",
                     label="PostgreSQL\nsync_commit=off"),
    "pg": dict(kind="pg", port=55432, container="postgres",
               label="PostgreSQL\n(default)"),
}

# Used by the read tests
CACHE_TARGET = "redis_none"   # the cache
DB_TARGET = "pg"              # the main database

READ_LABELS = {
    "pg_only": "PostgreSQL only",
    "cache_aside": "PostgreSQL + Redis cache",
    "redis_only": "Redis only",
    "heavy_pg": "PostgreSQL only",
    "heavy_cache": "PostgreSQL + Redis cache",
}
