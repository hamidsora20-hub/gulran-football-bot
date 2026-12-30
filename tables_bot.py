
import os
import re
import json
import time
import logging
import requests
import feedparser

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
from email.utils import parsedate_to_datetime


# =====================================================
# تنظیمات
# =====================================================

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

HISTORY_FILE = "tables_published.json"
MAX_POSTS_PER_RUN = 6

TELEGRAM_API = f"https://api.telegram.org/bot{TOKEN}"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
}

SOURCES = {
    "Persiana Sports": "https://persianasports.com/",
    "ESPN": "https://www.espn.com/espn/rss/soccer/news",
    "Sky Sports": "https://www.skysports.com/rss/0,20514,11095,00.xml",
    "BBC Sport": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "GOAL": "https://news.google.com/rss/search?q=site%3Agoal.com%2Fen%2Fnews&hl=en-US&gl=US&ceid=US:en"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# =====================================================
# تاریخچه
# =====================================================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return {"seen": []}

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict):
            data.setdefault("seen", [])
            return data

    except Exception as error:
        logging.warning("History error: %s", error)

    return {"seen": []}


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


# =====================================================
# ترجمه به فارسی
# =====================================================

def translate_to_persian(text):
    if not text:
        return ""

    text = text.strip()

    try:
        response = session.get(
            "https://translate.googleapis.com/translate_a/single",
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": "fa",
                "dt": "t",
                "q": text[:4500]
            },
            timeout=30
        )

        response.raise_for_status()
        data = response.json()

        translated = "".join(
            part[0] for part in data[0] if part[0]
        )

        return translated.strip() or text

    except Exception as error:
        logging.warning("Translation failed: %s", error)
        return text


# =====================================================
# استخراج تصویر و متن از صفحه خبر
# =====================================================

def get_article_details(url):
    try:
        response = session.get(url, timeout=35)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        title = ""

        for selector in [
            'meta[property="og:title"]',
            "h1",
            "title"
        ]:
            element = soup.select_one(selector)

            if element:
                title = (
                    element.get("content")
                    or element.get_text(" ", strip=True)
                )

                if title:
                    break

        description = ""

        for selector in [
            'meta[property="og:description"]',
            'meta[name="description"]'
        ]:
            element = soup.select_one(selector)

            if element and element.get("content"):
                description = element["content"].strip()
                if description:
                    break

        image = None

        for selector in [
            'meta[property="og:image"]',
            'meta[name="twitter:image"]'
        ]:
            element = soup.select_one(selector)

            if element and element.get("content"):
                image = urljoin(url, element["content"])
                break

        paragraphs = []

        for selector in [
            "article p",
            ".article-content p",
            ".news-content p",
            "main p"
        ]:
            elements = soup.select(selector)

            for p in elements:
                value = p.get_text(" ", strip=True)

                if len(value) > 35 and value not in paragraphs:
                    paragraphs.append(value)

            if paragraphs:
                break

        body = "\n\n".join(paragraphs)

        if not body:
            body = description

        return {
            "title": title,
            "body": body,
            "image": image
        }

    except Exception as error:
        logging.warning(
            "Article reading failed %s: %s",
            url,
            error
        )

        return None


# =====================================================
# دریافت خبرهای RSS
# =====================================================

def get_rss_news(source_name, feed_url):
    logging.info("Checking %s", source_name)

    news = []

    try:
        response = session.get(feed_url, timeout=35)
        response.raise_for_status()

        feed = feedparser.parse(response.content)

        for entry in feed.entries[:20]:
            url = entry.get("link", "").strip()
            title = entry.get("title", "").strip()

            if not url or not title:
                continue

            summary = entry.get("summary", "")

            if summary:
                summary = BeautifulSoup(
                    summary,
                    "html.parser"
                ).get_text(" ", strip=True)

            image = None

            for item in entry.get("media_content", []):
                if item.get("url"):
                    image = item["url"]
                    break

            if not image:
                for item in entry.get("links", []):
                    if item.get("type", "").startswith("image/"):
                        image = item.get("href")
                        break

            published = entry.get("published", "")

            news.append({
                "source": source_name,
                "url": url,
                "title": title,
                "body": summary,
                "image": image,
                "published": published
            })

    except Exception as error:
        logging.error(
            "%s RSS error: %s",
            source_name,
            error
        )

    logging.info("%s: %s articles", source_name, len(news))

    return news


# =====================================================
# دریافت خبرهای پرشیانا اسپورت
# =====================================================

def get_persiana_news():
    logging.info("Checking Persiana Sports")

    news = []

    try:
        response = session.get(
            SOURCES["Persiana Sports"],
            timeout=40
        )

        response.raise_for_status()

        soup = BeautifulSoup(
            response.text,
            "html.parser"
        )

        found = set()

        for a in soup.find_all("a", href=True):
            url = urljoin(
                SOURCES["Persiana Sports"],
                a["href"]
            )

            parsed = urlparse(url)

            if parsed.netloc.lower() not in (
                "persianasports.com",
                "www.persianasports.com"
            ):
                continue

            if not re.match(
                r"^/news/[^/]+/?$",
                parsed.path
            ):
                continue

            url = url.split("#")[0].split("?")[0].rstrip("/")

            if url in found:
                continue

            found.add(url)

            news.append({
                "source": "Persiana Sports",
                "url": url,
                "title": "",
                "body": "",
                "image": None,
                "published": ""
            })

    except Exception as error:
        logging.error("Persiana error: %s", error)

    logging.info("Persiana: %s articles", len(news))

    return news


# =====================================================
# مرتب‌سازی خبرها
# =====================================================

def collect_news():
    all_news = []

    # خبرهای پرشیانا
    all_news.extend(get_persiana_news())

    # خبرهای چهار منبع دیگر
    for source_name, feed_url in SOURCES.items():
        if source_name == "Persiana Sports":
            continue

        all_news.extend(
            get_rss_news(source_name, feed_url)
        )

    unique = []
    seen_urls = set()

    for item in all_news:
        url = item["url"].rstrip("/")

        if url in seen_urls:
            continue

        seen_urls.add(url)
        unique.append(item)

    return unique


# =====================================================
# آماده‌سازی خبر فارسی
# =====================================================

def prepare_news(item):
    details = get_article_details(item["url"])

    if details:
        title = details["title"] or item["title"]
        body = details["body"] or item["body"]
        image = details["image"] or item["image"]
    else:
        title = item["title"]
        body = item["body"]
        image = item["image"]

    if not title:
        return None

    if not body:
        body = "برای خواندن جزئیات بیشتر، لینک منبع را باز کنید."

    title_fa = translate_to_persian(title)
    body_fa = translate_to_persian(body)

    return {
        "source": item["source"],
        "url": item["url"],
        "title": title_fa,
        "body": body_fa,
        "image": image
    }


# =====================================================
# ارسال متن تلگرام
# =====================================================

def send_message(text):
    chunks = []

    while text:
        chunks.append(text[:4000])
        text = text[4000:]

    for chunk in chunks:
        response = session.post(
            f"{TELEGRAM_API}/sendMessage",
            data={
                "chat_id": CHANNEL,
                "text": chunk,
                "disable_web_page_preview": True
            },
            timeout=40
        )

        result = response.json()

        if not result.get("ok"):
            logging.error("Telegram error: %s", result)
            return False

    return True


# =====================================================
# ارسال عکس و خبر
# =====================================================

def publish_news(news):
    text = (
        f"⚽ {news['title']}\n\n"
        f"{news['body']}\n\n"
        f"📰 منبع: {news['source']}\n"
        f"🔗 {news['url']}\n\n"
        f"📢 کانال فوتبال گلران"
    )

    image_url = news.get("image")

    if image_url:
        try:
            image_response = session.get(
                image_url,
                timeout=35
            )

            image_response.raise_for_status()

            caption = text[:1000]

            response = session.post(
                f"{TELEGRAM_API}/sendPhoto",
                data={
                    "chat_id": CHANNEL,
                    "caption": caption
                },
                files={
                    "photo": (
                        "football-news.jpg",
                        image_response.content,
                        "image/jpeg"
                    )
                },
                timeout=60
            )

            result = response.json()

            if result.get("ok"):
                remaining = text[1000:].strip()

                if remaining:
                    return send_message(remaining)

                return True

            logging.warning("Photo failed: %s", result)

        except Exception as error:
            logging.warning("Image error: %s", error)

    return send_message(text)


# =====================================================
# اجرای اصلی
# =====================================================

def main():
    history = load_history()
    seen = set(history["seen"])

    all_news = collect_news()

    new_news = [
        item for item in all_news
        if item["url"].rstrip("/") not in seen
    ]

    logging.info("New news found: %s", len(new_news))

    if not new_news:
        logging.info("No new news")
        return

    # حداکثر ۶ خبر در هر اجرا
    selected = new_news[:MAX_POSTS_PER_RUN]

    published = 0

    for item in selected:
        url = item["url"].rstrip("/")

        try:
            news = prepare_news(item)

            if not news:
                logging.warning("Could not prepare: %s", url)
                continue

            success = publish_news(news)

            if success:
                seen.add(url)
                published += 1

                logging.info(
                    "Published from %s: %s",
                    news["source"],
                    news["title"]
                )

            else:
                logging.error("Publish failed: %s", url)

            time.sleep(2)

        except Exception:
            logging.exception("News error: %s", url)

    history["seen"] = list(seen)[-5000:]
    save_history(history)

    logging.info(
        "Finished. Published %s posts",
        published
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("Bot failed")
        raise
