
import os
import re
import json
import time
import html
import logging
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse, urlunparse, parse_qsl, urlencode

import requests
from bs4 import BeautifulSoup


# =========================================================
# تنظیمات اصلی
# =========================================================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHANNEL = "@FootballGolran"

HISTORY_FILE = "tables_published.json"

MAX_NEWS_PER_RUN = 6
REQUEST_TIMEOUT = (8, 15)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

SOURCES = {
    "FIFA": {
        "domain": "fifa.com",
        "page": "https://www.fifa.com/en/news",
        "rss": (
            "https://news.google.com/rss/search?"
            "q=site%3Afifa.com%2Fen%2Fnews"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
    },
    "UEFA": {
        "domain": "uefa.com",
        "page": "https://www.uefa.com/news-media/news/",
        "rss": (
            "https://news.google.com/rss/search?"
            "q=site%3Auefa.com%2Fnews-media%2Fnews"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
    },
    "ASJF News": {
        "domain": "asjfnews.com",
        "page": "https://asjfnews.com/",
        "rss": None,
    },
}

FOOTBALL_KEYWORDS = [
    "football", "soccer", "fifa", "uefa", "champions league",
    "world cup", "afc", "asia cup", "premier league",
    "la liga", "bundesliga", "serie a", "ligue 1",
    "club", "team", "match", "player", "coach",
    "transfer", "goal", "futsal", "afghanistan",
    "افغانستان", "فوتبال", "فوتسال",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# =========================================================
# ابزارهای عمومی
# =========================================================

def clean_text(value):
    if not value:
        return ""

    value = html.unescape(str(value))
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)

    return value.strip()


def normalize_url(url):
    if not url:
        return ""

    try:
        parsed = urlparse(url.strip())

        if parsed.scheme not in ("http", "https"):
            return ""

        # حذف پارامترهای تبلیغاتی و رهگیری
        tracking = {
            "utm_source", "utm_medium", "utm_campaign",
            "utm_term", "utm_content", "fbclid", "gclid"
        }

        query = [
            (key, value)
            for key, value in parse_qsl(parsed.query)
            if key.lower() not in tracking
        ]

        return urlunparse((
            parsed.scheme,
            parsed.netloc.lower(),
            parsed.path.rstrip("/"),
            "",
            urlencode(query),
            ""
        ))

    except Exception:
        return ""


def belongs_to_domain(url, domain):
    try:
        host = (urlparse(url).hostname or "").lower()

        return (
            host == domain
            or host.endswith("." + domain)
        )

    except Exception:
        return False


def is_football_news(title, description=""):
    text = (title + " " + description).lower()

    return any(
        keyword in text
        for keyword in FOOTBALL_KEYWORDS
    )


def get_page(url, timeout=REQUEST_TIMEOUT):
    try:
        response = session.get(
            url,
            timeout=timeout,
            allow_redirects=True
        )

        response.raise_for_status()

        return response

    except requests.RequestException as error:
        logging.warning("خطا در دریافت %s: %s", url, error)
        return None


# =========================================================
# تاریخچه خبرهای منتشرشده
# =========================================================

def load_history():
    """
    تاریخچه قبلی را حفظ می‌کند.
    اگر فایل قبلی فهرست یا دیکشنری باشد نیز آن را می‌خواند.
    """

    if not os.path.exists(HISTORY_FILE):
        logging.info("تاریخچه قبلی وجود ندارد؛ فایل جدید ساخته می‌شود.")
        return set()

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        urls = set()

        if isinstance(data, list):
            for item in data:
                if isinstance(item, str):
                    urls.add(normalize_url(item))

                elif isinstance(item, dict):
                    url = (
                        item.get("url")
                        or item.get("link")
                        or item.get("source_url")
                    )

                    if url:
                        urls.add(normalize_url(url))

        elif isinstance(data, dict):
            items = (
                data.get("published_urls")
                or data.get("published")
                or data.get("links")
                or data.get("urls")
            )

            if isinstance(items, list):
                for item in items:
                    if isinstance(item, str):
                        urls.add(normalize_url(item))

                    elif isinstance(item, dict):
                        url = item.get("url") or item.get("link")

                        if url:
                            urls.add(normalize_url(url))

            else:
                # پشتیبانی از دیکشنری‌هایی که URL کلید آن‌ها است
                for key, value in data.items():
                    if isinstance(key, str) and key.startswith("http"):
                        urls.add(normalize_url(key))

                    elif isinstance(value, dict):
                        url = value.get("url") or value.get("link")

                        if url:
                            urls.add(normalize_url(url))

        urls.discard("")

        logging.info("تعداد لینک‌های موجود در تاریخچه: %s", len(urls))

        return urls

    except Exception as error:
        logging.error("خواندن تاریخچه ناموفق بود: %s", error)
        return set()


def save_history(history):
    try:
        data = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "published_urls": sorted(history),
        }

        temporary_file = HISTORY_FILE + ".tmp"

        with open(temporary_file, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)

        os.replace(temporary_file, HISTORY_FILE)

        logging.info("تاریخچه ذخیره شد.")

    except Exception as error:
        logging.error("ذخیره تاریخچه ناموفق بود: %s", error)


# =========================================================
# دریافت خبر از RSS گوگل برای FIFA و UEFA
# =========================================================

def resolve_publisher_url(url, domain):
    """
    لینک Google News را باز می‌کند.
    فقط وقتی پذیرفته می‌شود که به دامنه رسمی منبع برسد.
    """

    if belongs_to_domain(url, domain):
        return normalize_url(url)

    response = get_page(url, timeout=(5, 8))

    if not response:
        return ""

    final_url = normalize_url(response.url)

    if belongs_to_domain(final_url, domain):
        return final_url

    return ""


def parse_google_news_rss(source_name, config):
    news = []

    rss_url = config.get("rss")

    if not rss_url:
        return news

    response = get_page(rss_url, timeout=(6, 10))

    if not response:
        logging.warning("%s RSS دریافت نشد.", source_name)
        return news

    try:
        root = ET.fromstring(response.content)

        for item in root.findall(".//item"):
            title = clean_text(
                item.findtext("title", default="")
            )

            description = clean_text(
                item.findtext("description", default="")
            )

            link = clean_text(
                item.findtext("link", default="")
            )

            pub_date = clean_text(
                item.findtext("pubDate", default="")
            )

            if not title or not link:
                continue

            if not is_football_news(title, description):
                continue

            publisher_url = resolve_publisher_url(
                link,
                config["domain"]
            )

            if not publisher_url:
                continue

            image_url = ""

            # تصویر احتمالی RSS
            for child in list(item):
                if child.tag.lower().endswith("enclosure"):
                    image_url = child.attrib.get("url", "")
                    break

                if child.tag.lower().endswith("content"):
                    image_url = child.attrib.get("url", "")
                    if image_url:
                        break

            news.append({
                "source": source_name,
                "title": title,
                "description": description,
                "url": publisher_url,
                "image": image_url,
                "published": pub_date,
            })

        logging.info(
            "%s RSS: %s خبر پیدا شد.",
            source_name,
            len(news)
        )

    except Exception as error:
        logging.warning(
            "%s RSS قابل خواندن نبود: %s",
            source_name,
            error
        )

    return news


# =========================================================
# استخراج خبر از صفحات رسمی FIFA و UEFA
# =========================================================

def extract_jsonld_news(soup, source_name, domain):
    results = []

    for script in soup.find_all(
        "script",
        type="application/ld+json"
    ):
        try:
            data = json.loads(script.string or script.get_text())

            objects = data if isinstance(data, list) else [data]

            for obj in objects:
                if not isinstance(obj, dict):
                    continue

                if obj.get("@graph"):
                    objects.extend(obj["@graph"])

                title = clean_text(
                    obj.get("headline")
                    or obj.get("name")
                    or ""
                )

                url = obj.get("url") or obj.get("mainEntityOfPage")

                if isinstance(url, dict):
                    url = url.get("@id")

                description = clean_text(
                    obj.get("description", "")
                )

                if not title or not url:
                    continue

                url = urljoin(
                    "https://" + domain,
                    str(url)
                )

                if not belongs_to_domain(url, domain):
                    continue

                if not is_football_news(title, description):
                    continue

                results.append({
                    "source": source_name,
                    "title": title,
                    "description": description,
                    "url": normalize_url(url),
                    "image": "",
                    "published": str(
                        obj.get("datePublished", "")
                    ),
                })

        except Exception:
            continue

    return results


def scrape_official_news(source_name, config):
    news = []

    response = get_page(config["page"])

    if not response:
        logging.warning(
            "%s صفحه رسمی قابل دریافت نبود.",
            source_name
        )
        return news

    soup = BeautifulSoup(response.text, "html.parser")
    domain = config["domain"]

    # اول اطلاعات ساختاریافته خبرها
    news.extend(
        extract_jsonld_news(
            soup,
            source_name,
            domain
        )
    )

    # سپس لینک‌های موجود در صفحه
    for anchor in soup.find_all("a", href=True):
        title = clean_text(anchor.get_text(" ", strip=True))

        if len(title) < 18 or len(title) > 220:
            continue

        url = urljoin(response.url, anchor["href"])
        url = normalize_url(url)

        if not url:
            continue

        if not belongs_to_domain(url, domain):
            continue

        path = urlparse(url).path.lower()

        if "/news/" not in path and "/news-media/" not in path:
            continue

        if not is_football_news(title):
            continue

        news.append({
            "source": source_name,
            "title": title,
            "description": "",
            "url": url,
            "image": "",
            "published": "",
        })

    # حذف لینک‌های تکراری
    unique = {}

    for item in news:
        if item["url"]:
            unique[item["url"]] = item

    logging.info(
        "%s صفحه رسمی: %s خبر احتمالی پیدا شد.",
        source_name,
        len(unique)
    )

    return list(unique.values())


# =========================================================
# استخراج خبر از ASJF News افغانستان
# =========================================================

def scrape_asjf():
    source_name = "ASJF News"
    config = SOURCES[source_name]

    response = get_page(config["page"])

    if not response:
        logging.warning("صفحه ASJF دریافت نشد.")
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    news = []

    for anchor in soup.find_all("a", href=True):
        title = clean_text(anchor.get_text(" ", strip=True))

        if len(title) < 18 or len(title) > 220:
            continue

        url = normalize_url(
            urljoin(response.url, anchor["href"])
        )

        if not url:
            continue

        if not belongs_to_domain(url, config["domain"]):
            continue

        if url.rstrip("/") == config["page"].rstrip("/"):
            continue

        if not is_football_news(title):
            continue

        image_url = ""

        image = anchor.find("img")

        if image:
            image_url = (
                image.get("src")
                or image.get("data-src")
                or image.get("data-lazy-src")
                or ""
            )

            if image_url:
                image_url = urljoin(response.url, image_url)

        news.append({
            "source": source_name,
            "title": title,
            "description": "",
            "url": url,
            "image": image_url,
            "published": "",
        })

    unique = {}

    for item in news:
        unique[item["url"]] = item

    logging.info(
        "ASJF: %s خبر احتمالی پیدا شد.",
        len(unique)
    )

    return list(unique.values())


# =========================================================
# گرفتن خلاصه و عکس از صفحه خبر
# =========================================================

def get_article_details(item):
    url = item["url"]

    response = get_page(url, timeout=(5, 9))

    if not response:
        return item

    soup = BeautifulSoup(response.text, "html.parser")

    # عنوان
    if not item.get("title"):
        og_title = soup.find("meta", property="og:title")

        if og_title:
            item["title"] = clean_text(
                og_title.get("content", "")
            )

    # خلاصه
    if not item.get("description"):
        description = ""

        for selector in [
            ("meta", {"property": "og:description"}),
            ("meta", {"name": "description"}),
        ]:
            tag = soup.find(*selector)

            if tag and tag.get("content"):
                description = tag["content"]
                break

        if not description:
            paragraph = soup.find("p")

            if paragraph:
                description = paragraph.get_text(" ", strip=True)

        item["description"] = clean_text(description)

    # تصویر
    if not item.get("image"):
        image = soup.find("meta", property="og:image")

        if image:
            item["image"] = urljoin(
                response.url,
                image.get("content", "")
            )

    item["title"] = clean_text(item.get("title", ""))
    item["description"] = clean_text(
        item.get("description", "")
    )

    return item


# =========================================================
# ترجمه به فارسی
# =========================================================

def translate_to_persian(text):
    if not text:
        return ""

    try:
        response = session.get(
            "https://translate.googleapis.com/translate_a/single",
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": "fa",
                "dt": "t",
                "q": text[:3500],
            },
            timeout=(5, 10)
        )

        response.raise_for_status()

        data = response.json()

        translated = "".join(
            part[0]
            for part in data[0]
            if part and part[0]
        )

        return clean_text(translated) or text

    except Exception as error:
        logging.warning("ترجمه ناموفق بود: %s", error)
        return text


# =========================================================
# ارسال خبر به تلگرام
# =========================================================

def telegram_request(method, data=None, files=None):
    url = (
        "https://api.telegram.org/bot"
        + TOKEN
        + "/"
        + method
    )

    try:
        response = session.post(
            url,
            data=data,
            files=files,
            timeout=(8, 20)
        )

        response.raise_for_status()

        result = response.json()

        if not result.get("ok"):
            logging.error(
                "خطای تلگرام: %s",
                result
            )
            return False

        return True

    except requests.RequestException as error:
        logging.error("خطای ارسال تلگرام: %s", error)
        return False

    except Exception as error:
        logging.error("خطای نامشخص تلگرام: %s", error)
        return False


def send_news(item):
    title_fa = translate_to_persian(
        item.get("title", "")
    )

    description_fa = translate_to_persian(
        item.get("description", "")
    )

    if len(title_fa) > 180:
        title_fa = title_fa[:177] + "..."

    if len(description_fa) > 550:
        description_fa = description_fa[:547] + "..."

    caption = (
        "⚽ <b>اخبار فوتبال | Football Golran</b>\n\n"
        f"📰 <b>{html.escape(title_fa)}</b>\n\n"
    )

    if description_fa:
        caption += (
            html.escape(description_fa)
            + "\n\n"
        )

    caption += (
        f"🌐 منبع: {html.escape(item['source'])}\n"
        f"🔗 <a href=\"{html.escape(item['url'], quote=True)}\">"
        "مشاهده خبر اصلی</a>"
    )

    # حداکثر طول کپشن عکس تلگرام ۱۰۲۴ کاراکتر است
    if len(caption) > 1000:
        caption = caption[:970] + "\n\nمشاهده لینک خبر در پیام بعدی."

    image_url = item.get("image", "")

    if image_url:
        try:
            image_response = session.get(
                image_url,
                timeout=(5, 10),
                stream=True
            )

            image_response.raise_for_status()

            content_type = image_response.headers.get(
                "Content-Type",
                ""
            )

            if content_type.startswith("image/"):
                image_bytes = image_response.content

                if image_bytes:
                    success = telegram_request(
                        "sendPhoto",
                        data={
                            "chat_id": CHANNEL,
                            "caption": caption,
                            "parse_mode": "HTML",
                        },
                        files={
                            "photo": (
                                "news.jpg",
                                image_bytes,
                                content_type
                            )
                        }
                    )

                    if success:
                        return True

        except Exception as error:
            logging.warning(
                "ارسال عکس ممکن نشد؛ متن ارسال می‌شود: %s",
                error
            )

    # اگر عکس وجود نداشت یا ارسال عکس موفق نشد
    text = (
        caption
        + "\n\n"
        + html.escape(item["url"])
    )

    return telegram_request(
        "sendMessage",
        data={
            "chat_id": CHANNEL,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }
    )


# =========================================================
# جمع‌آوری تمام منابع
# =========================================================

def collect_all_news():
    all_news = []

    # FIFA و UEFA:
    # اول RSS و سپس صفحه رسمی
    for source_name in ("FIFA", "UEFA"):
        config = SOURCES[source_name]

        try:
            rss_news = parse_google_news_rss(
                source_name,
                config
            )

            all_news.extend(rss_news)

        except Exception as error:
            logging.warning(
                "%s RSS error: %s",
                source_name,
                error
            )

        try:
            page_news = scrape_official_news(
                source_name,
                config
            )

            all_news.extend(page_news)

        except Exception as error:
            logging.warning(
                "%s page error: %s",
                source_name,
                error
            )

    # منبع افغانستان
    try:
        all_news.extend(scrape_asjf())

    except Exception as error:
        logging.warning("ASJF error: %s", error)

    # حذف تکراری‌ها
    unique = {}

    for item in all_news:
        url = normalize_url(item.get("url", ""))

        if not url:
            continue

        item["url"] = url
        unique[url] = item

    logging.info(
        "مجموع خبرهای احتمالی از سه منبع: %s",
        len(unique)
    )

    return list(unique.values())


# =========================================================
# اجرای اصلی
# =========================================================

def main():
    if not TOKEN:
        raise RuntimeError(
            "Secret با نام TELEGRAM_BOT_TOKEN تنظیم نشده است."
        )

    logging.info("ربات Football Golran شروع شد.")

    history = load_history()

    all_news = collect_all_news()

    fresh_news = [
        item
        for item in all_news
        if normalize_url(item["url"]) not in history
    ]

    logging.info(
        "تعداد خبرهای جدید: %s",
        len(fresh_news)
    )

    # حداکثر ۶ خبر
    selected_news = fresh_news[:MAX_NEWS_PER_RUN]

    published_count = 0

    for item in selected_news:
        try:
            logging.info(
                "در حال آماده‌سازی خبر از %s: %s",
                item["source"],
                item["title"]
            )

            item = get_article_details(item)

            if not item.get("title"):
                continue

            success = send_news(item)

            if success:
                history.add(
                    normalize_url(item["url"])
                )

                save_history(history)

                published_count += 1

                logging.info(
                    "خبر با موفقیت منتشر شد: %s",
                    item["title"]
                )

                time.sleep(2)

            else:
                logging.error(
                    "خبر منتشر نشد و در تاریخچه ذخیره نشد: %s",
                    item["url"]
                )

        except Exception as error:
            logging.exception(
                "خطا در پردازش خبر: %s",
                error
            )

    logging.info(
        "پایان کار؛ تعداد خبرهای منتشرشده: %s",
        published_count
    )


if __name__ == "__main__":
    main()
