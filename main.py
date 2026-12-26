from datetime import datetime
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from apscheduler.schedulers.background import BackgroundScheduler

from database import init_db, get_conn, upsert_product, compute_verdict, seed_demo_data
from scraper import scrape_product
from alerts import check_and_fire_alerts

scheduler = BackgroundScheduler()

def refresh_all_prices():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT id, url, compare_group FROM products")
    rows = c.fetchall()
    conn.close()

    updated = 0
    for row in rows:
        if "DEMO-" in row["url"] or "/demo-" in row["url"]:
            continue
        try:
            data = scrape_product(row["url"])
            pid = upsert_product(
                row["url"], data["platform"], data["title"], data["image"], data["price"], row["compare_group"]
            )
            check_and_fire_alerts(pid, data["title"], data["platform"], data["price"], row["url"])
            updated += 1
        except Exception as e:
            print(f"Skip {row['url']}: {e}")
    return updated

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    scheduler.add_job(refresh_all_prices, "interval", hours=6)
    scheduler.start()
    yield
    scheduler.shutdown()

app = FastAPI(title="PricePulse IN", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")

class TrackRequest(BaseModel):
    url: str
    compare_group: str = ""

class AlertRequest(BaseModel):
    product_id: int
    target_price: float
    email: str = ""
    telegram_chat_id: str = ""

@app.get("/")
def home():
    return FileResponse("static/index.html")

@app.post("/api/track")
def track_product(req: TrackRequest):
    try:
        data = scrape_product(req.url.strip())
        pid = upsert_product(
            req.url.strip(), data["platform"], data["title"], data["image"], data["price"], req.compare_group
        )
        check_and_fire_alerts(pid, data["title"], data["platform"], data["price"], req.url.strip())
        return {"id": pid, **data}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/demo")
def load_demo():
    seed_demo_data()
    return {"status": "ok"}

@app.post("/api/refresh")
def manual_refresh():
    count = refresh_all_prices()
    return {"updated": count}

@app.get("/api/products")
def get_products():
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM products ORDER BY id DESC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()

    for item in rows:
        prev = item["previous_price"] or item["current_price"]
        curr = item["current_price"]
        item["price_drop"] = round(prev - curr, 2) if prev > curr else 0
        item["drop_percent"] = round(((prev - curr) / prev) * 100, 1) if prev > curr and prev > 0 else 0
        item["below_avg_percent"] = (
            round(((item["avg_price"] - curr) / item["avg_price"]) * 100, 1)
            if item["avg_price"] > curr and item["avg_price"] > 0
            else 0
        )
        item.update(compute_verdict(curr, item["lowest_price"], item["avg_price"], item["highest_price"]))
    return rows

@app.get("/api/products/{product_id}/history")
def get_history(product_id: int):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM products WHERE id = ?", (product_id,))
    product = c.fetchone()
    if not product:
        conn.close()
        raise HTTPException(status_code=404, detail="Product not found")
    c.execute(
        "SELECT price, checked_at FROM price_history WHERE product_id = ? ORDER BY checked_at ASC",
        (product_id,),
    )
    history = [dict(r) for r in c.fetchall()]
    conn.close()
    p = dict(product)
    p.update(compute_verdict(p["current_price"], p["lowest_price"], p["avg_price"], p["highest_price"]))
    return {"product": p, "history": history}

@app.post("/api/alerts")
def create_alert(req: AlertRequest):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT id, title, platform, current_price, url FROM products WHERE id = ?", (req.product_id,))
    product = c.fetchone()
    if not product:
        conn.close()
        raise HTTPException(status_code=404, detail="Product not found")
    c.execute(
        "INSERT INTO alerts (product_id, target_price, email, telegram_chat_id, created_at) VALUES (?, ?, ?, ?, ?)",
        (req.product_id, req.target_price, req.email.strip(), req.telegram_chat_id.strip(), datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()
    check_and_fire_alerts(product["id"], product["title"], product["platform"], product["current_price"], product["url"])
    return {"status": "created"}

@app.get("/api/alerts")
def get_alerts():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        SELECT a.*, p.title, p.platform, p.current_price, p.url
        FROM alerts a
        JOIN products p ON a.product_id = p.id
        ORDER BY a.id DESC
    """)
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows

@app.delete("/api/alerts/{alert_id}")
def delete_alert(alert_id: int):
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
    conn.commit()
    conn.close()
    return {"status": "deleted"}
