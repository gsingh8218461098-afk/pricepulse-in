import os
import smtplib
from email.mime.text import MIMEText
import requests
from database import get_conn

def send_telegram(chat_id: str, message: str):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message, "parse_mode": "Markdown"},
            timeout=10,
        )
    except Exception as e:
        print(f"Telegram alert failed: {e}")

def send_email(to_email: str, subject: str, body: str):
    host = os.getenv("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASS")
    if not all([host, user, password, to_email]):
        return
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = user
        msg["To"] = to_email
        with smtplib.SMTP(host, port) as server:
            server.starttls()
            server.login(user, password)
            server.sendmail(user, [to_email], msg.as_string())
    except Exception as e:
        print(f"Email alert failed: {e}")

def check_and_fire_alerts(product_id: int, title: str, platform: str, current_price: float, url: str):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT * FROM alerts WHERE product_id = ? AND triggered = 0 AND target_price >= ?",
        (product_id, current_price),
    )
    due_alerts = c.fetchall()

    for alert in due_alerts:
        text = (
            f"🔥 Price Drop Alert ({platform})!\n"
            f"{title}\n"
            f"Current Price: ₹{current_price:,.0f} (Target: ₹{alert['target_price']:,.0f})\n"
            f"Buy here: {url}"
        )
        print(f"[ALERT TRIGGERED] {text}")
        if alert["telegram_chat_id"]:
            send_telegram(alert["telegram_chat_id"], text)
        if alert["email"]:
            send_email(alert["email"], f"Price Drop: {title[:50]}", text)

        c.execute("UPDATE alerts SET triggered = 1 WHERE id = ?", (alert["id"],))

    conn.commit()
    conn.close()
