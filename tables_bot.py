
import os
import re
import json
import html
import logging
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


# =====================================================
# تنظیمات
# =====================================================

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

SPORTS_URL = "https://sputnik.af/sport/"
SITE_NAME = "اسپوتنیک افغانستان"

STATE_FILE = "tables_published.json"
MAX_POSTS_PER_RUN = 3
MAX_HISTORY = 1500

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    ),
    "Accept-Language": "fa,en-US;q=0.9,en;q=0.8",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


# =====================================================
# درخواست‌های سایت
# =====================================================

session = requests.Session()
session.headers.update(HEADERS)


def get_page(url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    response.encoding = response.apparent_encoding or "utf-8"
    return BeautifulSoup(response.text, "html.parser")


# =====================================================
# ذخیره سابقه انتشار
# =====================================================

def load_state():
    if not os.path.exists(STATE_FILE):
        return {
            "initialized": False,
            "seen": []
        }

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            raise ValueError("Invalid state")

        data.setdefault("initialized", False)
        data.setdefault("seen", [])

        return data

    except Exception as error:
        logging.error("State read error: %s", error)
        return {
            "initialized": False,
            "seen": []
        }


def save_state(state):
    state["seen"] = list(dict.fromkeys(state["seen"]))[-MAX_HISTORY:]

    temporary_file = STATE_FILE + ".tmp"

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(
            state,
            file,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temporary_file, STATE_FILE)


# =====================================================
# تشخیص لینک خبرهای اسپوتنیک
# =====================================================

def is_article_url(url):
    parsed = urlparse(url)

    if parsed.netloc and not (
        parsed.netloc == "sputnik.af"
        or parsed.netloc.endswith(".sputnik.af")
    ):
        return False

    path = parsed.path

    # قالب معمول لینک خبرهای اسپوتنیک:
    # /20261230/12345678.html
    if re.search(r"/\d{8}/\d+\.html$", path):
        return True

    return False


def get_articles():
    logging.info("Reading Sputnik sports page")

    soup = get_page(SPORTS_URL)

    articles = []
    found = set()

    for link in soup.select("a[href]"):
        href = link.get("href", "").strip()

        if not href:
            continue

        url = urljoin(SPORTS_URL, href).split("#")[0]

        if not is_article_url(url):
            continue

        if url in found:
            continue

        title = link.get_text(" ", strip=True)

        if not title or len(title) < 5:
            continue

        found.add(url)

        articles.append({
            "url": url,
            "title": title
        })

    logging.info("Found %s article links", len(articles))

    return articles


# =====================================================
# استخراج متن و عکس خبر
# =====================================================

def clean_text(text):
    text = html.unescape(text or "")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def get_article_details(article_url, fallback_title):
    soup = get_page(article_url)

    # عنوان
    title_tag = soup.select_one("h1")

    title = (
        clean_text(title_tag.get_text(" ", strip=True))
        if title_tag
        else fallback_title
    )

    # توضیحات متا
    description = ""

    for selector in (
        'meta[property="og:description"]',
        'meta[name="description"]',
    ):
        tag = soup.select_one(selector)

        if tag and tag.get("content"):
            description = clean_text(tag["content"])
            if description:
                break

    # متن خبر
    paragraphs = []

    for selector in (
        "article p",
        ".article__text p",
        ".article__body p",
        ".article p",
        "main p",
    ):
        for paragraph in soup.select(selector):
            text = clean_text(paragraph.get_text(" ", strip=True))

            if len(text) > 35 and text not in paragraphs:
                paragraphs.append(text)

        if paragraphs:
            break

    if description:
        summary = description
    elif paragraphs:
        summary = " ".join(paragraphs[:3])
    else:
        summary = "برای خواندن جزئیات خبر، لینک مطلب اصلی را باز کنید."

    summary = summary[:650].strip()

    # تصویر خبر
    image_url = None

    for selector in (
        'meta[property="og:image"]',
        'meta[name="twitter:image"]',
    ):
        tag = soup.select_one(selector)

        if tag and tag.get("content"):
            image_url = urljoin(article_url, tag["content"])
            break

    if not image_url:
        image = soup.select_one("article img, main img")

        if image:
            image_url = (
                image.get("src")
                or image.get("data-src")
                or image.get("data-original")
            )

            if image_url:
                image_url = urljoin(article_url, image_url)

    # نام نویسنده، در صورت موجودبودن
    author = ""

    author_tag = soup.select_one(
        'meta[name="author"], '
        '[rel="author"], '
        '.article__author'
    )

    if author_tag:
        author = clean_text(
            author_tag.get("content")
            or author_tag.get_text(" ", strip=True)
        )

    return {
        "title": title,
        "summary": summary,
        "image": image_url,
        "author": author,
        "url": article_url,
    }


# =====================================================
# ارسال پیام به تلگرام
# =====================================================

def telegram_request(method, data=None, files=None):
    url = (
        f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    )

    response = requests.post(
        url,
        data=data,
        files=files,
        timeout=60
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(
            result.get("description", "Telegram API error")
        )

    return result


def make_caption(article):
    title = article["title"]
    summary = article["summary"]
    url = article["url"]
    author = article["author"]

    text = (
        f"⚽ <b>{html.escape(title)}</b>\n\n"
        f"{html.escape(summary)}\n\n"
    )

    if author:
        text += f"✍️ نویسنده: {html.escape(author)}\n"

    text += (
        f"📰 منبع: {SITE_NAME}\n"
        f'🔗 <a href="{html.escape(url, quote=True)}">'
        f"متن کامل خبر</a>\n\n"
        f"📢 @FootballGolran"
    )

    return text


def send_article(article):
    caption = make_caption(article)
    image_url = article.get("image")

    # اول تلاش برای ارسال عکس
    if image_url:
        try:
            result = telegram_request(
                "sendPhoto",
                data={
                    "chat_id": CHANNEL,
                    "photo": image_url,
                    "caption": caption,
                    "parse_mode": "HTML",
                }
            )

            logging.info(
                "Photo published: %s",
                article["title"]
            )

            return True

        except Exception as error:
            logging.warning(
                "Photo send failed; trying text: %s",
                error
            )

    # اگر عکس نبود یا ارسال عکس شکست خورد
    try:
        telegram_request(
            "sendMessage",
            data={
                "chat_id": CHANNEL,
                "text": caption,
                "parse_mode": "HTML",
                "disable_web_page_preview": False,
            }
        )

        logging.info(
            "Text published: %s",
            article["title"]
        )

        return True

    except Exception as error:
        logging.error(
            "Message send failed: %s",
            error
        )

        return False


# =====================================================
# اجرای اصلی
# =====================================================

def main():
    state = load_state()

    articles = get_articles()

    if not articles:
        logging.info("No articles found")
        return

    seen = set(state["seen"])

    # اجرای نخست:
    # سه خبر جدیدتر منتشر می‌شوند و خبرهای قدیمی‌تر
    # صفحه به‌عنوان دیده‌شده ثبت می‌شوند.
    if not state["initialized"]:
        logging.info("First run: initializing history")

        first_articles = articles[:MAX_POSTS_PER_RUN]

        successful = set()

        for item in reversed(first_articles):
            try:
                details = get_article_details(
                    item["url"],
                    item["title"]
                )

                if send_article(details):
                    successful.add(item["url"])

            except Exception as error:
                logging.exception(
                    "First-run article error: %s",
                    error
                )

        # جلوگیری از انتشار انبوه خبرهای قدیمی
        for item in articles:
            seen.add(item["url"])

        # اگر ارسال سه خبر نخست موفق نشد، برای جلوگیری
        # از تکرار احتمالی، آن‌ها نیز در سابقه ثبت می‌شوند.
        state["initialized"] = True
        state["seen"] = list(seen)

        save_state(state)
        return

    # خبرهایی که هنوز منتشر نشده‌اند
    new_articles = [
        item for item in articles
        if item["url"] not in seen
    ]

    if not new_articles:
        logging.info("No new articles")
        return

    # حداکثر سه خبر در هر اجرا
    selected = new_articles[:MAX_POSTS_PER_RUN]

    logging.info(
        "%s new articles; publishing up to %s",
        len(new_articles),
        MAX_POSTS_PER_RUN
    )

    # قدیمی‌تر اول منتشر شود تا ترتیب خبرها حفظ شود
    for item in reversed(selected):
        try:
            details = get_article_details(
                item["url"],
                item["title"]
            )

            if send_article(details):
                seen.add(item["url"])
                state["seen"] = list(seen)
                save_state(state)

        except Exception as error:
            logging.exception(
                "Article processing error: %s",
                error
            )

    logging.info("Finished")


if __name__ == "__main__":
    main()
