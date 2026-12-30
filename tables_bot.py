import os
import re
import json
import time
import html
import logging
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse, urldefrag

import requests
from bs4 import BeautifulSoup


# =====================================================
# تنظیمات
# =====================================================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHANNEL = "@FootballGolran"

HISTORY_FILE = "tables_published.json"
MAX_NEWS_PER_RUN = 6

TIMEOUT = (10, 25)

SOURCES = [
    {
        "name": "FIFA",
        "url": "https://www.fifa.com/en/news",
        "domain": "fifa.com",
        "prefix": "/en/news/",
    },
    {
        "name": "UEFA",
        "url": "https://www.uefa.com/news-media/news/",
        "domain": "uefa.com",
        "prefix": "/news-media/news/",
    },
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

session = requests.Session()
session.headers.update(HEADERS)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s",
)


# =====================================================
# دریافت صفحات
# =====================================================

def get_page(url):
    try:
        response = session.get(
            url,
            timeout=TIMEOUT,
            allow_redirects=True,
        )
        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "html" not in content_type:
            logging.warning(
                "پاسخ HTML نیست: %s",
                url,
            )
            return None

        return response

    except requests.RequestException as error:
        logging.warning(
            "دریافت صفحه ناموفق بود: %s | %s",
            url,
            error,
        )
        return None


# =====================================================
# تاریخچه
# =====================================================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return set()

    try:
        with open(
            HISTORY_FILE,
            "r",
            encoding="utf-8",
        ) as file:
            data = json.load(file)

        if isinstance(data, list):
            return set(str(x) for x in data)

        if isinstance(data, dict):
            items = data.get("published", [])
            if isinstance(items, list):
                return set(str(x) for x in items)

        return set()

    except (OSError, json.JSONDecodeError) as error:
        logging.warning(
            "خواندن تاریخچه ناموفق بود: %s",
            error,
        )
        return set()


def save_history(history):
    data = {
        "updated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "published": sorted(history),
    }

    temp_file = HISTORY_FILE + ".tmp"

    with open(
        temp_file,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=2,
        )

    os.replace(temp_file, HISTORY_FILE)


# =====================================================
# بررسی لینک مقاله
# =====================================================

def clean_url(url):
    url = urldefrag(url)[0]
    return url.rstrip("/")


def is_valid_article_url(url, source):
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path.lower()

        domain = source["domain"]

        if not (
            host == domain
            or host.endswith("." + domain)
        ):
            return False

        if not path.startswith(source["prefix"]):
            return False

        remaining = path[
            len(source["prefix"]):
        ].strip("/")

        if not remaining:
            return False

        blocked = {
            "category",
            "categories",
            "tag",
            "tags",
            "topic",
            "topics",
            "page",
            "search",
            "video",
            "videos",
        }

        if any(
            part in blocked
            for part in remaining.split("/")
        ):
            return False

        # لینک باید از صفحه فهرست عمیق‌تر باشد
        if len(path.strip("/").split("/")) < 3:
            return False

        return True

    except Exception:
        return False


# =====================================================
# استخراج JSON-LD
# =====================================================

def find_article_schema(soup):
    article_types = {
        "article",
        "newsarticle",
        "report",
        "blogposting",
    }

    def walk(value):
        if isinstance(value, dict):
            raw_type = value.get("@type", [])

            if isinstance(raw_type, str):
                types = {raw_type.lower()}
            elif isinstance(raw_type, list):
                types = {
                    str(x).lower()
                    for x in raw_type
                }
            else:
                types = set()

            if types.intersection(article_types):
                return value

            for child in value.values():
                result = walk(child)
                if result:
                    return result

        elif isinstance(value, list):
            for child in value:
                result = walk(child)
                if result:
                    return result

        return None

    for script in soup.find_all(
        "script",
        type="application/ld+json",
    ):
        try:
            raw = script.string or script.get_text()
            data = json.loads(raw)
            result = walk(data)

            if result:
                return result

        except (json.JSONDecodeError, TypeError):
            continue

    return {}


# =====================================================
# متادیتای صفحه
# =====================================================

def meta_content(soup, key, attribute="property"):
    tag = soup.find(
        "meta",
        attrs={attribute: key},
    )

    if tag:
        return (tag.get("content") or "").strip()

    return ""


def schema_image(schema):
    image = schema.get("image")

    if isinstance(image, str):
        return image

    if isinstance(image, dict):
        return image.get("url", "")

    if isinstance(image, list) and image:
        first = image[0]

        if isinstance(first, str):
            return first

        if isinstance(first, dict):
            return first.get("url", "")

    return ""


# =====================================================
# استخراج لینک‌های خبر از صفحه رسمی
# =====================================================

def extract_listing_news(source):
    response = get_page(source["url"])

    if response is None:
        logging.warning(
            "%s: صفحه فهرست قابل دریافت نبود.",
            source["name"],
        )
        return []

    soup = BeautifulSoup(
        response.text,
        "html.parser",
    )

    found = {}

    for anchor in soup.find_all("a", href=True):
        url = urljoin(
            source["url"],
            anchor["href"],
        )
        url = clean_url(url)

        if not is_valid_article_url(url, source):
            continue

        title = anchor.get_text(
            " ",
            strip=True,
        )

        parent = anchor

        # پیدا کردن عنوان کارت خبر
        for _ in range(4):
            if len(title) >= 15:
                break

            parent = parent.parent

            if parent is None:
                break

            heading = parent.find(
                ["h1", "h2", "h3", "h4"]
            )

            if heading:
                candidate = heading.get_text(
                    " ",
                    strip=True,
                )

                if len(candidate) > len(title):
                    title = candidate

        title = re.sub(
            r"\s+",
            " ",
            title,
        ).strip()

        if len(title) < 15:
            continue

        image_url = None

        image = anchor.find("img")

        if image is None:
            parent = anchor.parent

            for _ in range(3):
                if parent is None:
                    break

                image = parent.find("img")

                if image:
                    break

                parent = parent.parent

        if image:
            image_url = (
                image.get("src")
                or image.get("data-src")
                or image.get("data-lazy-src")
                or image.get("srcset", "").split(",")[0].split(" ")[0]
            )

            if image_url:
                image_url = urljoin(
                    source["url"],
                    image_url,
                )

        if url not in found:
            found[url] = {
                "url": url,
                "title": title,
                "source": source["name"],
                "image": image_url,
            }

    result = list(found.values())

    logging.info(
        "%s: %d لینک احتمالی پیدا شد.",
        source["name"],
        len(result),
    )

    return result


# =====================================================
# استخراج مقاله کامل
# =====================================================

def extract_article_details(item):
    response = get_page(item["url"])

    if response is None:
        return None

    soup = BeautifulSoup(
        response.text,
        "html.parser",
    )

    schema = find_article_schema(soup)

    canonical = soup.find(
        "link",
        rel=lambda value: (
            value and "canonical" in value
        ),
    )

    if canonical and canonical.get("href"):
        canonical_url = clean_url(
            urljoin(
                item["url"],
                canonical["href"],
            )
        )

        source = next(
            (
                s for s in SOURCES
                if s["name"] == item["source"]
            ),
            None,
        )

        if source and is_valid_article_url(
            canonical_url,
            source,
        ):
            item["url"] = canonical_url

    title = (
        meta_content(soup, "og:title")
        or schema.get("headline")
        or (
            soup.title.get_text(" ", strip=True)
            if soup.title
            else ""
        )
        or item["title"]
    )

    description = (
        meta_content(soup, "og:description")
        or meta_content(
            soup,
            "description",
            "name",
        )
        or schema.get("description", "")
    )

    image = (
        meta_content(soup, "og:image")
        or schema_image(schema)
        or item.get("image")
        or ""
    )

    if image:
        image = urljoin(
            item["url"],
            image,
        )

    title = re.sub(
        r"\s+",
        " ",
        str(title),
    ).strip()

    description = re.sub(
        r"\s+",
        " ",
        str(description),
    ).strip()

    if len(title) < 15:
        logging.info(
            "عنوان نامعتبر است؛ رد شد: %s",
            item["url"],
        )
        return None

    # صفحات عمومی و غیرخبری
    blocked_titles = [
        "fifa | home",
        "home | fifa",
        "legal portal",
        "welcome to the fifa",
        "search results",
        "uefa.com",
        "fifa.com",
    ]

    if any(
        phrase in title.lower()
        for phrase in blocked_titles
    ):
        logging.info(
            "صفحه عمومی رد شد: %s",
            title,
        )
        return None

    # توضیحات خیلی طولانی نشود
    description = description[:1200]

    # اگر نه توضیح دارد و نه ساختار مقاله،
    # احتمالاً صفحه خبر واقعی نیست.
    if not description and not schema:
        logging.info(
            "صفحه بدون توضیح و ساختار مقاله رد شد: %s",
            item["url"],
        )
        return None

    return {
        "title": title,
        "description": description,
        "image": image,
        "url": item["url"],
        "source": item["source"],
    }


# =====================================================
# ترجمه فارسی
# =====================================================

def translate_to_persian(text):
    if not text:
        return ""

    endpoint = (
        "https://translate.googleapis.com/"
        "translate_a/single"
    )

    try:
        response = session.get(
            endpoint,
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": "fa",
                "dt": "t",
                "q": text,
            },
            timeout=20,
        )

        response.raise_for_status()
        data = response.json()

        translated = "".join(
            part[0]
            for part in data[0]
            if part and part[0]
        )

        return translated.strip() or text

    except Exception as error:
        logging.warning(
            "ترجمه انجام نشد: %s",
            error,
        )
        return text


# =====================================================
# ساخت پیام تلگرام
# =====================================================

def build_message(news):
    title_fa = translate_to_persian(
        news["title"]
    )

    description_fa = translate_to_persian(
        news["description"]
    )

    title_fa = html.escape(title_fa)
    description_fa = html.escape(
        description_fa[:350]
    )

    source_name = html.escape(
        news["source"]
    )

    safe_url = html.escape(
        news["url"],
        quote=True,
    )

    message = (
        "⚽ <b>Football Golran | اخبار فوتبال</b>\n\n"
        f"📰 <b>{title_fa}</b>\n\n"
    )

    if description_fa:
        message += description_fa + "\n\n"

    message += (
        f"🌐 منبع: <b>{source_name}</b>\n"
        f'<a href="{safe_url}">🔗 مشاهده خبر اصلی</a>'
    )

    return message


# =====================================================
# ارسال تلگرام
# =====================================================

def telegram_send(method, data):
    if not TOKEN:
        logging.error(
            "توکن تلگرام تنظیم نشده است."
        )
        return False

    url = (
        f"https://api.telegram.org/"
        f"bot{TOKEN}/{method}"
    )

    try:
        response = requests.post(
            url,
            data=data,
            timeout=35,
        )

        try:
            result = response.json()
        except ValueError:
            result = {}

        if response.ok and result.get("ok"):
            return True

        logging.error(
            "خطای تلگرام: %s",
            result or response.text[:500],
        )

    except requests.RequestException as error:
        logging.error(
            "ارتباط با تلگرام ناموفق بود: %s",
            error,
        )

    return False


def send_news(news):
    message = build_message(news)

    image_url = news.get("image")

    if image_url:
        success = telegram_send(
            "sendPhoto",
            {
                "chat_id": CHANNEL,
                "photo": image_url,
                "caption": message,
                "parse_mode": "HTML",
            },
        )

        if success:
            return True

        logging.warning(
            "ارسال عکس ناموفق بود؛ ارسال متن امتحان می‌شود."
        )

    return telegram_send(
        "sendMessage",
        {
            "chat_id": CHANNEL,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        },
    )


# =====================================================
# اجرای اصلی
# =====================================================

def main():
    if not TOKEN:
        logging.error(
            "Secret با نام TELEGRAM_BOT_TOKEN پیدا نشد."
        )
        return

    logging.info(
        "ربات Football Golran شروع شد."
    )

    history = load_history()

    logging.info(
        "تعداد خبرهای ثبت‌شده در تاریخچه: %d",
        len(history),
    )

    all_news = []

    for source in SOURCES:
        try:
            news = extract_listing_news(source)
            all_news.extend(news)

        except Exception:
            logging.exception(
                "خطا هنگام دریافت اخبار %s",
                source["name"],
            )

    # حذف لینک‌های تکراری
    unique = {}

    for item in all_news:
        unique[item["url"]] = item

    all_news = list(unique.values())

    logging.info(
        "مجموع لینک‌های احتمالی: %d",
        len(all_news),
    )

    new_news = [
        item for item in all_news
        if item["url"] not in history
    ]

    logging.info(
        "تعداد خبرهای جدید: %d",
        len(new_news),
    )

    published = 0

    for item in new_news:
        if published >= MAX_NEWS_PER_RUN:
            break

        logging.info(
            "در حال بررسی: %s",
            item["url"],
        )

        try:
            details = extract_article_details(item)

            if not details:
                continue

            # بررسی دوباره لینک نهایی
            source = next(
                (
                    s for s in SOURCES
                    if s["name"] == details["source"]
                ),
                None,
            )

            if (
                source is None
                or not is_valid_article_url(
                    details["url"],
                    source,
                )
            ):
                logging.warning(
                    "لینک نهایی معتبر نیست؛ رد شد."
                )
                continue

            # اگر لینک canonical قبلاً منتشر شده باشد
            if details["url"] in history:
                continue

            logging.info(
                "مقاله معتبر: %s",
                details["title"],
            )

            if send_news(details):
                history.add(details["url"])
                save_history(history)

                published += 1

                logging.info(
                    "خبر منتشر شد: %s",
                    details["title"],
                )

                time.sleep(3)

            else:
                logging.error(
                    "انتشار ناموفق: %s",
                    details["title"],
                )

        except Exception:
            logging.exception(
                "خطا هنگام پردازش خبر: %s",
                item["url"],
            )

    logging.info(
        "پایان کار؛ تعداد خبرهای منتشرشده: %d",
        published,
    )


if __name__ == "__main__":
    main()
