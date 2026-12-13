"""Generates 100,000 synthetic products with Faker and loads them into PostgreSQL.

The fixed SEED produces exactly the same data on every run.
"""
import csv
import random
import time

from faker import Faker

from config import DB_TARGET, N_PRODUCTS, SEED
from db import ROOT, connect, wait_ready

ADJECTIVES = ["Ergonomic", "Smart", "Compact", "Professional", "Wireless", "Lightweight",
              "Durable", "Classic", "Modern", "Portable", "Premium", "Mini"]
NOUNS = ["Chair", "Headphones", "Lamp", "Keyboard", "Backpack", "Desk", "Watch", "Speaker",
         "Thermos", "Mouse", "Monitor", "Sneakers", "Jacket", "Camera", "Charger"]
CATEGORIES = ["Electronics", "Home & Living", "Clothing", "Sports", "Office", "Books", "Toys",
              "Kitchen", "Garden", "Beauty"]

COLUMNS = ["id", "name", "category", "price", "stock", "description", "created_at"]


def make_products(n):
    Faker.seed(SEED)
    random.seed(SEED)
    fake = Faker("en_US")
    for i in range(1, n + 1):
        yield (
            i,
            f"{random.choice(ADJECTIVES)} {fake.color_name()} {random.choice(NOUNS)}",
            random.choice(CATEGORIES),
            round(random.uniform(5, 2000), 2),
            random.randint(0, 500),
            fake.sentence(nb_words=12),
            fake.date_time_between(start_date="-2y", end_date="now"),
        )


def main():
    t0 = time.perf_counter()
    rows = list(make_products(N_PRODUCTS))
    print(f"Generated {len(rows):,} products ({time.perf_counter() - t0:.1f} s)")

    data_dir = ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    with open(data_dir / "products.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        w.writerows(rows)
    print("CSV saved: data/products.csv")

    wait_ready(DB_TARGET)
    with connect(DB_TARGET) as conn:
        conn.execute("DROP TABLE IF EXISTS products")
        conn.execute("""
            CREATE TABLE products (
                id INT PRIMARY KEY, name TEXT, category TEXT, price NUMERIC(10,2),
                stock INT, description TEXT, created_at TIMESTAMP)""")
        with conn.cursor() as cur:
            with cur.copy(f"COPY products ({', '.join(COLUMNS)}) FROM STDIN") as copy:
                for row in rows:
                    copy.write_row(row)
        conn.execute("ANALYZE products")
        count = conn.execute("SELECT count(*) FROM products").fetchone()[0]
    print(f"Loaded into PostgreSQL: {count:,} rows")


if __name__ == "__main__":
    main()
