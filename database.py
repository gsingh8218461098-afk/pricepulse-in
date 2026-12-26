import sqlite3
from datetime import datetime, timedelta

DB_NAME = "pricepulse.db"

def get_conn():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT UNIQUE NOT NULL,
            platform TEXT NOT NULL,
            title TEXT NOT NULL,
            image TEXT,
            current_price REAL NOT NULL,
            previous_price REAL NOT NULL,
            lowest_price REAL NOT NULL,
            highest_price REAL NOT NULL,
            avg_price REAL NOT NULL,
            compare_group TEXT DEFAULT '',
            last_checked TEXT NOT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            price REAL NOT NULL,
            checked_at TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL,
            target_price REAL NOT NULL,
            email TEXT DEFAULT '',
            telegram_chat_id TEXT DEFAULT '',
            triggered INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        )
    """)
    conn.commit()
    conn.close()

def compute_verdict(current: float, lowest: float, avg: float, highest: float) -> dict:
    if highest <= lowest:
        return {"verdict": "TRACKING", "color": "gray", "reason": "Need more price points for a trend."}
    if current <= lowest * 1.02:
        return {"verdict": "STRONG BUY", "color": "green", "reason": "At or within 2% of its all-time low."}
    if current <= avg:
        return {"verdict": "GOOD BUY", "color": "emerald", "reason": "Below its historical average price."}
    if current <= avg * 1.08:
        return {"verdict": "WAIT", "color": "amber", "reason": "Slightly above average — a drop is likely."}
    return {"verdict": "OVERPRICED", "color": "red", "reason": "Near its highest recorded price. Set an alert."}

def upsert_product(url: str, platform: str, title: str, image: str, price: float, compare_group: str = ""):
    conn = get_conn()
    c = conn.cursor()
    now = datetime.utcnow().isoformat()

    c.execute("SELECT id, current_price, compare_group FROM products WHERE url = ?", (url,))
    row = c.fetchone()

    if row:
        product_id = row["id"]
        prev_price = row["current_price"]
        group = compare_group.strip() or row["compare_group"]
        c.execute("INSERT INTO price_history (product_id, price, checked_at) VALUES (?, ?, ?)", (product_id, price, now))
        c.execute("SELECT MIN(price) AS lo, MAX(price) AS hi, AVG(price) AS av FROM price_history WHERE product_id = ?", (product_id,))
        stats = c.fetchone()
        c.execute("""
            UPDATE products
            SET title = ?, image = ?, previous_price = ?, current_price = ?,
                lowest_price = ?, highest_price = ?, avg_price = ?, compare_group = ?, last_checked = ?
            WHERE id = ?
        """, (title, image, prev_price, price, stats["lo"], stats["hi"], round(stats["av"], 2), group, now, product_id))
    else:
        c.execute("""
            INSERT INTO products
            (url, platform, title, image, current_price, previous_price, lowest_price, highest_price, avg_price, compare_group, last_checked)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (url, platform, title, image, price, price, price, price, price, compare_group.strip(), now))
        product_id = c.lastrowid
        c.execute("INSERT INTO price_history (product_id, price, checked_at) VALUES (?, ?, ?)", (product_id, price, now))

    conn.commit()
    conn.close()
    return product_id

def seed_demo_data():
    """Populates sample Amazon.in & Flipkart products with 10-day history for instant testing."""
    samples = [
        {
            "url": "https://www.amazon.in/dp/DEMO-SONY-XM5",
            "platform": "Amazon",
            "title": "Sony WH-1000XM5 Wireless Noise Cancelling Headphones (Black)",
            "image": "https://placehold.co/300x300/f8fafc/1e293b?text=Sony+XM5",
            "compare_group": "Sony WH-1000XM5",
            "prices": [29990, 29990, 28490, 27990, 28990, 26990, 25990, 24990],
        },
        {
            "url": "https://www.flipkart.com/demo-sony-xm5/p/itm123",
            "platform": "Flipkart",
            "title": "Sony WH-1000XM5 Bluetooth Headset (Black)",
            "image": "https://placehold.co/300x300/eff6ff/1d4ed8?text=Sony+XM5",
            "compare_group": "Sony WH-1000XM5",
            "prices": [29990, 28990, 28990, 27490, 27990, 27490, 26990, 26490],
        },
        {
            "url": "https://www.amazon.in/dp/DEMO-IPHONE-16",
            "platform": "Amazon",
            "title": "Apple iPhone 16 (128 GB) - Ultramarine",
            "image": "https://placehold.co/300x300/f8fafc/1e293b?text=iPhone+16",
            "compare_group": "Apple iPhone 16 128GB",
            "prices": [79900, 79900, 77900, 76900, 74900, 75900, 74900, 73900],
        },
        {
            "url": "https://www.flipkart.com/demo-iphone-16/p/itm456",
            "platform": "Flipkart",
            "title": "Apple iPhone 16 (Ultramarine, 128 GB)",
            "image": "https://placehold.co/300x300/eff6ff/1d4ed8?text=iPhone+16",
            "compare_group": "Apple iPhone 16 128GB",
            "prices": [79900, 78900, 75900, 74000, 72999, 73999, 72999, 70999],
        },
        {
            "url": "https://www.flipkart.com/demo-s24-ultra/p/itm789",
            "platform": "Flipkart",
            "title": "Samsung Galaxy S24 Ultra 5G (Titanium Gray, 256 GB)",
            "image": "https://placehold.co/300x300/eff6ff/1d4ed8?text=S24+Ultra",
            "compare_group": "Galaxy S24 Ultra",
            "prices": [119999, 114999, 109999, 104999, 109999, 112999, 115999, 118999],
        },
    ]

    conn = get_conn()
    c = conn.cursor()
    base = datetime.utcnow() - timedelta(days=8)

    for s in samples:
        c.execute("SELECT id FROM products WHERE url = ?", (s["url"],))
        if c.fetchone():
            continue
        prices = s["prices"]
        curr, prev = prices[-1], prices[-2]
        lo, hi, av = min(prices), max(prices), round(sum(prices) / len(prices), 2)
        c.execute("""
            INSERT INTO products
            (url, platform, title, image, current_price, previous_price, lowest_price, highest_price, avg_price, compare_group, last_checked)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (s["url"], s["platform"], s["title"], s["image"], curr, prev, lo, hi, av, s["compare_group"], datetime.utcnow().isoformat()))
        pid = c.lastrowid
        for idx, p in enumerate(prices):
            ts = (base + timedelta(days=idx)).isoformat()
            c.execute("INSERT INTO price_history (product_id, price, checked_at) VALUES (?, ?, ?)", (pid, p, ts))

    conn.commit()
    conn.close()
