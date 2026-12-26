import re
import requests
from bs4 import BeautifulSoup

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/132.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-IN,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
}

def clean_price(price_text: str) -> float:
    cleaned = re.sub(r"[^\d.]", "", price_text)
    return float(cleaned) if cleaned else 0.0

def scrape_product(url: str) -> dict:
    lower = url.lower()
    if "amazon." in lower or "amzn." in lower:
        return scrape_amazon(url)
    if "flipkart." in lower or "fkrt." in lower:
        return scrape_flipkart(url)
    raise ValueError("Please enter a valid Amazon.in or Flipkart product URL.")

def scrape_amazon(url: str) -> dict:
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "lxml")

    title_el = soup.select_one("#productTitle")
    title = title_el.get_text(strip=True) if title_el else "Amazon Product"

    price_el = (
        soup.select_one("span.a-price-whole")
        or soup.select_one("#priceblock_ourprice")
        or soup.select_one("#priceblock_dealprice")
    )
    if not price_el:
        raise RuntimeError("Could not read Amazon price (CAPTCHA or out of stock).")

    price = clean_price(price_el.get_text())
    img_el = soup.select_one("#landingImage")
    image = img_el["src"] if img_el and img_el.has_attr("src") else ""

    return {"platform": "Amazon", "title": title, "price": price, "image": image}

def scrape_flipkart(url: str) -> dict:
    resp = requests.get(url, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "lxml")

    title_el = soup.select_one("span.VU-ZEz") or soup.select_one("h1")
    title = title_el.get_text(strip=True) if title_el else "Flipkart Product"

    price_el = (
        soup.select_one("div.Nx9bqj.CxhGGd")
        or soup.select_one("div.Nx9bqj")
        or soup.find(string=re.compile(r"^₹[\d,]+$"))
    )
    if not price_el:
        raise RuntimeError("Could not read Flipkart price (blocked or layout changed).")

    price_text = price_el.get_text() if hasattr(price_el, "get_text") else str(price_el)
    price = clean_price(price_text)

    img_el = soup.select_one("img.DByuf4") or soup.select_one("img._396cs4")
    image = img_el["src"] if img_el and img_el.has_attr("src") else ""

    return {"platform": "Flipkart", "title": title, "price": price, "image": image}
