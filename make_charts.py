"""Builds slide-ready charts (charts/) from results/*.json."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402

from config import (CRASH_SECONDS, N_HEAVY_READS, N_PRODUCTS, N_READS,  # noqa: E402
                    N_WRITES)
from db import ROOT, load_json  # noqa: E402

OUT = ROOT / "charts"
OUT.mkdir(exist_ok=True)

REDIS_COLOR = "#D64545"
PG_COLOR = "#336791"
MIXED_COLOR = "#8E6BBF"

plt.rcParams.update({
    "font.size": 15, "axes.titlesize": 18, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 100,
})


def color_for(key):
    if key.startswith("redis"):
        return REDIS_COLOR
    if key.startswith("pg"):
        return PG_COLOR
    return MIXED_COLOR


def plain_log_axis(axis):
    """On a log scale show plain numbers (0.1) instead of 10^-1."""
    axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.10g}"))
    axis.set_minor_formatter(NullFormatter())


def footnote(fig, text):
    fig.text(0.01, 0.01, text, fontsize=10, color="#777777")


def save(fig, name):
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(OUT / name, dpi=200)
    plt.close(fig)
    print(f"  charts/{name}")


def label_bars(ax, bars, fmt, size=13):
    for b in bars:
        ax.annotate(fmt(b.get_height()), (b.get_x() + b.get_width() / 2, b.get_height()),
                    ha="center", va="bottom", fontsize=size, xytext=(0, 3),
                    textcoords="offset points")


def latency_panel(ax, data, keys, colors, title):
    x = range(len(keys))
    w = 0.38
    b1 = ax.bar([i - w / 2 for i in x], [data[k]["p50_ms"] for k in keys], w, color=colors)
    b2 = ax.bar([i + w / 2 for i in x], [data[k]["p95_ms"] for k in keys], w,
                color=colors, alpha=0.45)
    label_bars(ax, list(b1) + list(b2), lambda v: f"{v:.2f}", size=12)
    ax.set_xticks(list(x), [data[k]["label"].replace(" + ", "\n+ ") for k in keys], fontsize=13)
    ax.set_title(title)
    ax.margins(y=0.15)


def chart_reads():
    data = load_json("reads.json")
    simple = data["pg_only"]["p50_ms"] / data["redis_only"]["p50_ms"]
    heavy = data["heavy_pg"]["p50_ms"] / data["heavy_cache"]["p50_ms"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 6.75),
                                   gridspec_kw={"width_ratios": [3, 2]})
    latency_panel(ax1, data, ["pg_only", "cache_aside", "redis_only"],
                  [PG_COLOR, MIXED_COLOR, REDIS_COLOR],
                  f"Simple key lookup: no real difference ({simple:.1f}x)" if simple < 1.5
                  else f"Simple key lookup: {simple:.1f}x faster with Redis")
    latency_panel(ax2, data, ["heavy_pg", "heavy_cache"], [PG_COLOR, MIXED_COLOR],
                  f"Expensive query: {heavy:.0f}x faster")
    ax1.set_ylabel("Latency (ms)  ·  dark = p50, light = p95")
    hr = data["cache_aside"]["hit_ratio"]
    footnote(fig, f"{N_PRODUCTS:,} products · {N_READS:,} key lookups (Zipf, cache hit ratio "
                  f"{hr:.0%}) · {N_HEAVY_READS:,} category-statistics queries (full scan) · "
                  "macOS + Docker Desktop")
    save(fig, "01_read_latency.png")


def chart_writes():
    data = load_json("writes.json")
    keys = list(data)
    fig, ax = plt.subplots(figsize=(12, 6.75))
    bars = ax.bar([data[k]["label"] for k in keys], [data[k]["ops_per_sec"] for k in keys],
                  color=[color_for(k) for k in keys])
    label_bars(ax, bars, lambda v: f"{v:,.0f}")
    ax.set_ylabel("Writes per second")
    ax.set_title("The price of durability: write throughput")
    ax.tick_params(axis="x", labelsize=12)
    footnote(fig, f"{N_WRITES:,} single writes per configuration (no pipelining) · "
                  "macOS + Docker Desktop")
    save(fig, "02_write_throughput.png")


def chart_crash():
    data = load_json("crash.json")
    keys = list(data)
    fig, ax = plt.subplots(figsize=(12, 6.75))
    bars = ax.bar([data[k]["label"] for k in keys], [data[k]["lost_pct"] for k in keys],
                  color=[color_for(k) for k in keys])
    label_bars(ax, bars, lambda v: f"{v:.1f}%" if v >= 0.1 or v == 0 else f"{v:.2f}%")
    ax.set_ylim(0, 110)
    ax.set_ylabel("Confirmed writes lost (%)")
    ax.set_title("What survived the crash?")
    ax.tick_params(axis="x", labelsize=12)
    footnote(fig, f"docker kill after {CRASH_SECONDS} s of writing · only writes the server "
                  "acknowledged with OK are counted")
    save(fig, "03_crash_loss.png")


def chart_hit_ratio():
    data = load_json("hit_ratio.json")
    fig, ax = plt.subplots(figsize=(12, 6.75))
    sizes = data["sizes_mb"]
    ax.plot(sizes, [v * 100 for v in data["zipf"]], marker="o", lw=3, color=REDIS_COLOR,
            label="Zipf (some products are popular)")
    ax.plot(sizes, [v * 100 for v in data["uniform"]], marker="o", lw=3, color="#999999",
            label="Uniform (every product equally likely)")
    for s, v in zip(sizes, data["zipf"]):
        ax.annotate(f"{v * 100:.0f}%", (s, v * 100), xytext=(0, 8),
                    textcoords="offset points", ha="center", fontsize=12)
    ax.set_ylim(0, 100)
    ax.set_xlabel("Cache size (maxmemory, MB)")
    ax.set_ylabel("Hit ratio (%)")
    ax.set_title("A cache only pays off when some data is popular")
    ax.legend(frameon=False)
    footnote(fig, f"{N_READS:,} reads · allkeys-lru · {N_PRODUCTS:,} products · the first "
                  "request for each product is always a miss")
    save(fig, "04_hit_ratio.png")


def chart_tradeoff():
    writes = load_json("writes.json")
    crash = load_json("crash.json")
    fig, ax = plt.subplots(figsize=(12, 6.75))
    xs = [writes[k]["ops_per_sec"] for k in crash]
    # Points with the same durability share a row: their labels alternate above / below
    rows = {}
    for k in sorted(crash, key=lambda k: writes[k]["ops_per_sec"]):
        rows.setdefault(round(100 - crash[k]["lost_pct"]), []).append(k)
    for keys in rows.values():
        for n, k in enumerate(keys):
            x = writes[k]["ops_per_sec"]
            y = 100 - crash[k]["lost_pct"]
            ax.scatter(x, y, s=260, color=color_for(k), zorder=3)
            above = n % 2 == 0
            ax.annotate(crash[k]["label"].replace("\n", " "), (x, y),
                        xytext=(0, 16 if above else -28), textcoords="offset points",
                        ha="center", fontsize=12)
    ax.set_xscale("log")
    ax.set_xlim(min(xs) / 1.8, max(xs) * 1.8)
    ax.xaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
    plain_log_axis(ax.xaxis)
    ax.set_ylim(-12, 115)
    ax.set_xlabel("Speed: writes per second (log scale)  →")
    ax.set_ylabel("Durability: data left after the crash (%)  →")
    ax.set_title("Speed ↔ Durability")
    ax.grid(alpha=0.3)
    footnote(fig, "Top right = fast and durable · docker kill = process crash; in a power "
                  "outage AOF everysec can lose up to ~1 s of writes")
    save(fig, "05_tradeoff.png")


def main():
    print("Building charts:")
    for fn in [chart_reads, chart_writes, chart_crash, chart_hit_ratio, chart_tradeoff]:
        try:
            fn()
        except (FileNotFoundError, KeyError) as e:
            print(f"  skipped ({fn.__name__}): {e}")


if __name__ == "__main__":
    main()
