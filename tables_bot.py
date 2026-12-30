
import os
import re
import json
import html
import logging
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


# =====================================================
# تنظیمات اصلی
# =====================================================

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

SPORTS_URL = "https://sputnik.af/sport/"
SITE_NAME = "اسپوتنیک افغانستان"

STATE_FILE = "tables_published.json"

MAX_POSTS_PER_RUN = 3
MAX_HISTORY = 2000

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fa,en-US;q=0.9,en;q=0.8",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# =====================================================
# دریافت صفحات سایت
# =====================================================

def get_page(url):
    response = session.get(url, timeout=35)
    response.raise_for_status()

    response.encoding = response.apparent_encoding or "utf-8"

    return BeautifulSoup(response.text, "html.parser")


# =====================================================
# ذخیره تاریخچه خبرها
# =====================================================

def load_state():
    if not os.path.exists(STATE_FILE):
        return {
            "initialized": False,
            "seen": []
        }

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)

        if not isinstance(state, dict):
            raise ValueError("Invalid state file")

        state.setdefault("initialized", False)
        state.setdefault("seen", [])

        return state

    except Exception as error:
        logging.error("Cannot read state: %s", error)

        return {
            "initialized": False,
            "seen": []
        }


def save_state(state):
    state["seen"] = list(
        dict.fromkeys(state["seen"])
    )[-MAX_HISTORY:]

    temp_file = STATE_FILE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(
            state,
            f,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temp_file, STATE_FILE)


# =====================================================
# تشخیص لینک خبر
# =====================================================

def is_article_url(url):
    parsed = urlparse(url)

    host = parsed.netloc.lower()

    if host and not (
        host == "sputnik.af"
        or host.endswith(".sputnik.af")
    ):
        return False

    path = parsed.path

    # ساختار لینک خبر اسپوتنیک:
    # /20220831/title-11881454.html

    pattern = r"/\d{8}/.+-\d+\.html$"

    return bool(re.search(pattern, path))


def get_articles():
    logging.info("Reading Sputnik sports page")

    soup = get_page(SPORTS_URL)

    articles = []
    found = set()

    for link in soup.select("a[href]"):

        href = link.get("href", "").strip()

        if not href:
            continue

        url = urljoin(SPORTS_URL, href)

        url = url.split("#")[0].split("?")[0]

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
# پاک‌سازی متن
# =====================================================

def clean_text(text):
    text = html.unescape(text or "")
    text = re.sub(r"\s+", " ", text)

    return text.strip()


# =====================================================
# دریافت جزئیات خبر
# =====================================================

def get_article_details(article_url, fallback_title):

    logging.info("Reading article: %s", article_url)

    soup = get_page(article_url)

    # عنوان خبر
    title = fallback_title

    title_tag = soup.select_one("h1")

    if title_tag:
        extracted_title = clean_text(
            title_tag.get_text(" ", strip=True)
        )

        if extracted_title:
            title = extracted_title

    # توضیحات خبر
    description = ""

    meta_description = soup.select_one(
        'meta[property="og:description"]'
    )

    if not meta_description:
        meta_description = soup.select_one(
            'meta[name="description"]'
        )

    if meta_description:
        description = clean_text(
            meta_description.get("content", "")
        )

    # متن اصلی خبر
    paragraphs = []

    selectors = [
        "article p",
        ".article__text p",
        ".article__body p",
        ".article p",
        "main p",
    ]

    for selector in selectors:

        for paragraph in soup.select(selector):

            text = clean_text(
                paragraph.get_text(" ", strip=True)
            )

            if len(text) > 35 and text not in paragraphs:
                paragraphs.append(text)

        if paragraphs:
            break

    if description:
        summary = description

    elif paragraphs:
        summary = " ".join(paragraphs[:3])

    else:
        summary = (
            "برای خواندن جزئیات کامل این خبر، "
            "لینک مطلب اصلی را باز کنید."
        )

    # کوتاه کردن متن برای کپشن تلگرام
    summary = summary[:550].strip()

    # عکس خبر
    image_url = None

    image_meta = soup.select_one(
        'meta[property="og:image"]'
    )

    if not image_meta:
        image_meta = soup.select_one(
            'meta[name="twitter:image"]'
        )

    if image_meta:
        image_url = image_meta.get("content")

    if not image_url:

        image = soup.select_one(
            "article img, main img"
        )

        if image:
            image_url = (
                image.get("src")
                or image.get("data-src")
                or image.get("data-original")
            )

    if image_url:
        image_url = urljoin(article_url, image_url)

    return {
        "title": title,
        "summary": summary,
        "image": image_url,
        "url": article_url
    }


# =====================================================
# ارسال درخواست به تلگرام
# =====================================================

def telegram_request(method, data=None):

    url = (
        f"https://api.telegram.org/bot"
        f"{BOT_TOKEN}/{method}"
    )

    response = requests.post(
        url,
        data=data,
        timeout=60
    )

    response.raise_for_status()

    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(
            result.get("description", "Telegram error")
        )

    return result


# =====================================================
# ساخت متن پست
# =====================================================

def make_caption(article):

    title = html.escape(article["title"])
    summary = html.escape(article["summary"])
    url = html.escape(article["url"], quote=True)

    caption = (
        f"⚽ <b>{title}</b>\n\n"
        f"{summary}\n\n"
        f"📰 منبع: {SITE_NAME}\n"
        f'🔗 <a href="{url}">متن کامل خبر</a>\n\n'
        f"📢 @FootballGolran"
    )

    # محدودیت کپشن عکس تلگرام
    return caption[:1000]


# =====================================================
# ارسال عکس یا متن خبر
# =====================================================

def send_article(article):

    caption = make_caption(article)

    image_url = article.get("image")

    # ارسال عکس
    if image_url:

        try:
            response = session.get(
                image_url,
                timeout=30
            )

            response.raise_for_status()

            content_type = response.headers.get(
                "Content-Type", ""
            )

            if not content_type.startswith("image/"):
                raise ValueError("URL is not an image")

            result = telegram_request(
                "sendPhoto",
                data={
                    "chat_id": CHANNEL,
                    "caption": caption,
                    "parse_mode": "HTML",
                    "photo": image_url,
                }
            )

            logging.info(
                "Photo published: %s",
                article["title"]
            )

            return True

        except Exception as error:

            logging.warning(
                "Photo failed: %s",
                error
            )

    # ارسال متن در صورت نبود عکس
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
            "Telegram send failed: %s",
            error
        )

        return False


# =====================================================
# اجرای اصلی
# =====================================================

def main():

    logging.info("Starting Football Golran Bot")

    state = load_state()

    # دریافت خبرها
    try:
        articles = get_articles()

    except Exception as error:

        logging.exception(
            "Cannot read Sputnik website: %s",
            error
        )

        return

    if not articles:

        logging.warning(
            "No article links found. History unchanged."
        )

        return

    seen = set(state["seen"])

    # اجرای نخست
    if not state["initialized"]:

        logging.info(
            "First run: initializing news history"
        )

        selected = articles[:MAX_POSTS_PER_RUN]

        successful = set()

        # انتشار خبرهای تازه‌تر به ترتیب زمانی
        for item in reversed(selected):

            try:

                details = get_article_details(
                    item["url"],
                    item["title"]
                )

                if send_article(details):
                    successful.add(item["url"])

            except Exception:

                logging.exception(
                    "First run article failed"
                )

        # لینک‌های قدیمی‌تر صفحه را دیده‌شده ثبت می‌کنیم
        for item in articles[MAX_POSTS_PER_RUN:]:
            seen.add(item["url"])

        for url in successful:
            seen.add(url)

        state["initialized"] = True
        state["seen"] = list(seen)

        save_state(state)

        logging.info("First run completed")

        return

    # پیدا کردن خبرهای جدید
    new_articles = [
        item
        for item in articles
        if item["url"] not in seen
    ]

    if not new_articles:

        logging.info("No new articles")

        return

    logging.info(
        "Found %s new articles",
        len(new_articles)
    )

    # حداکثر سه خبر در هر اجرا
    selected = new_articles[:MAX_POSTS_PER_RUN]

    # انتشار از قدیمی‌تر به جدیدتر
    for item in reversed(selected):

        try:

            details = get_article_details(
                item["url"],
                item["title"]
            )

            success = send_article(details)

            if success:

                seen.add(item["url"])

                state["seen"] = list(seen)

                save_state(state)

        except Exception:

            logging.exception(
                "Error processing article: %s",
                item["url"]
            )

    logging.info("Bot finished successfully")


# =====================================================
# شروع ربات
# =====================================================

if __name__ == "__main__":
    main()
