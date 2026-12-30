
import os
import re
import json
import logging
import requests

from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse


# =====================================================
# تنظیمات اصلی
# =====================================================

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

SITE_URL = "https://persianasports.com/"
HISTORY_FILE = "tables_published.json"

TELEGRAM_API = f"https://api.telegram.org/bot{TOKEN}"

MAX_POSTS_PER_RUN = 6

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    )
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# =====================================================
# تاریخچه خبرها
# =====================================================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return {"seen": []}

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if isinstance(data, dict):
            data.setdefault("seen", [])
            return data

    except Exception as error:
        logging.warning("History error: %s", error)

    return {"seen": []}


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as file:
        json.dump(
            history,
            file,
            ensure_ascii=False,
            indent=2
        )


# =====================================================
# بررسی آدرس خبر
# =====================================================

def is_news_url(url):
    parsed = urlparse(url)

    host = parsed.netloc.lower()

    if host and host not in (
        "persianasports.com",
        "www.persianasports.com"
    ):
        return False

    path = parsed.path.rstrip("/")

    return bool(
        re.match(r"^/news/[^/]+$", path)
    )


# =====================================================
# دریافت لینک خبرها از صفحه اصلی
# =====================================================

def get_news_links():
    logging.info("Reading Persiana Sports website")

    response = session.get(
        SITE_URL,
        timeout=40
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    links = []
    found = set()

    for element in soup.find_all("a", href=True):
        url = urljoin(
            SITE_URL,
            element["href"]
        )

        if not is_news_url(url):
            continue

        # حذف بخش‌های اضافی آدرس
        url = url.split("#")[0].split("?")[0].rstrip("/")

        if url in found:
            continue

        found.add(url)
        links.append(url)

    logging.info(
        "Found %s news links",
        len(links)
    )

    return links


# =====================================================
# دریافت تصویر خبر
# =====================================================

def get_image(soup):
    selectors = [
        'meta[property="og:image"]',
        'meta[name="twitter:image"]'
    ]

    for selector in selectors:
        element = soup.select_one(selector)

        if element and element.get("content"):
            image_url = urljoin(
                SITE_URL,
                element["content"]
            )

            if image_url.startswith("https://"):
                return image_url

    image_selectors = [
        "article img",
        ".article-content img",
        ".news-content img",
        "main img"
    ]

    for selector in image_selectors:
        image = soup.select_one(selector)

        if not image:
            continue

        image_url = (
            image.get("src")
            or image.get("data-src")
            or image.get("data-lazy-src")
        )

        if image_url:
            image_url = urljoin(
                SITE_URL,
                image_url
            )

            if image_url.startswith("https://"):
                return image_url

    return None


# =====================================================
# دریافت متن و جزئیات خبر
# =====================================================

def get_news_details(url):
    logging.info("Reading article: %s", url)

    response = session.get(
        url,
        timeout=40
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    # عنوان خبر
    title = ""

    for selector in [
        "article h1",
        "main h1",
        "h1",
        'meta[property="og:title"]',
        "title"
    ]:
        element = soup.select_one(selector)

        if not element:
            continue

        title = (
            element.get("content")
            or element.get_text(" ", strip=True)
        )

        if title:
            break

    if not title:
        title = "خبر جدید پرشیانا اسپرت"

    # متن خبر
    paragraphs = []

    content_selectors = [
        "article p",
        ".article-content p",
        ".news-content p",
        "main p"
    ]

    for selector in content_selectors:
        elements = soup.select(selector)

        if not elements:
            continue

        for paragraph in elements:
            text = paragraph.get_text(
                " ",
                strip=True
            )

            if len(text) > 25 and text not in paragraphs:
                paragraphs.append(text)

        if paragraphs:
            break

    # توضیحات صفحه در صورت نبود متن
    if not paragraphs:
        description = soup.select_one(
            'meta[name="description"]'
        )

        if description:
            value = description.get("content", "").strip()

            if value:
                paragraphs.append(value)

    body = "\n\n".join(paragraphs)

    image = get_image(soup)

    return {
        "title": title.strip(),
        "body": body.strip(),
        "image": image,
        "url": url
    }


# =====================================================
# تقسیم متن برای ارسال به تلگرام
# =====================================================

def split_text(text, limit=4000):
    chunks = []

    while len(text) > limit:
        position = text.rfind("\n", 0, limit)

        if position < 1:
            position = limit

        chunks.append(text[:position].strip())
        text = text[position:].strip()

    if text:
        chunks.append(text)

    return chunks


# =====================================================
# ارسال پیام متنی
# =====================================================

def send_message(text):
    chunks = split_text(text)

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
            logging.error(
                "Telegram message error: %s",
                result
            )
            return False

    return True


# =====================================================
# ارسال خبر همراه عکس
# =====================================================

def publish_news(news):
    title = news["title"].strip()
    body = news["body"].strip()
    source = news["url"]

    full_text = (
        f"{title}\n\n"
        f"{body}\n\n"
        f"منبع: {source}"
    )

    image_url = news.get("image")

    if image_url:
        try:
            image_response = session.get(
                image_url,
                timeout=40
            )

            image_response.raise_for_status()

            # محدودیت کپشن تلگرام
            caption = full_text[:1000]

            response = session.post(
                f"{TELEGRAM_API}/sendPhoto",
                data={
                    "chat_id": CHANNEL,
                    "caption": caption
                },
                files={
                    "photo": (
                        "persiana.jpg",
                        image_response.content,
                        "image/jpeg"
                    )
                },
                timeout=60
            )

            result = response.json()

            if result.get("ok"):
                logging.info("Photo sent successfully")

                remaining_text = full_text[1000:].strip()

                if remaining_text:
                    return send_message(remaining_text)

                return True

            logging.warning(
                "Photo sending failed: %s",
                result
            )

        except Exception as error:
            logging.warning(
                "Image error: %s",
                error
            )

    # اگر عکس وجود نداشت یا ارسال عکس موفق نبود
    return send_message(full_text)


# =====================================================
# اجرای اصلی ربات
# =====================================================

def main():
    history = load_history()

    seen = set(history["seen"])

    links = get_news_links()

    if not links:
        logging.warning(
            "No news links found on website"
        )
        return

    new_links = [
        link for link in links
        if link not in seen
    ]

    if not new_links:
        logging.info("No new news found")
        return

    first_run = len(seen) == 0

    logging.info(
        "Found %s new news",
        len(new_links)
    )

    # حداکثر ۶ خبر در هر اجرا
    selected = new_links[:MAX_POSTS_PER_RUN]

    # انتشار از قدیمی به جدید
    selected.reverse()

    published = 0

    for url in selected:
        try:
            news = get_news_details(url)

            if not news["body"]:
                logging.warning(
                    "Article has no readable text: %s",
                    url
                )
                continue

            success = publish_news(news)

            if success:
                seen.add(url)
                published += 1

                logging.info(
                    "Published: %s",
                    news["title"]
                )

            else:
                logging.error(
                    "Publishing failed: %s",
                    url
                )

        except Exception:
            logging.exception(
                "Error processing article: %s",
                url
            )

    # در اولین اجرا، خبرهای قدیمی‌تر از شش خبر انتخاب‌شده
    # به عنوان دیده‌شده ثبت می‌شوند.
    if first_run:
        for url in new_links[MAX_POSTS_PER_RUN:]:
            seen.add(url)

    history["seen"] = list(seen)[-5000:]

    save_history(history)

    logging.info(
        "Finished. Published %s news",
        published
    )


if __name__ == "__main__":
    try:
        main()

    except Exception:
        logging.exception("Bot execution failed")
        raise
