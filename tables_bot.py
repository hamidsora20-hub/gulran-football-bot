
import os
import re
import json
import html
import time
import logging
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse, urlunparse, parse_qsl, urlencode

import requests
from bs4 import BeautifulSoup


# =========================================================
# تنظیمات
# =========================================================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHANNEL = "@FootballGolran"

HISTORY_FILE = "tables_published.json"
MAX_NEWS_PER_RUN = 6

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

TIMEOUT = (7, 12)

SOURCES = {
    "FIFA": {
        "domain": "fifa.com",
        "page": "https://www.fifa.com/en/news",
        "rss": (
            "https://news.google.com/rss/search?"
            "q=site%3Afifa.com%20(football%20OR%20soccer%20OR%20futsal)"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
    },
    "UEFA": {
        "domain": "uefa.com",
        "page": "https://www.uefa.com/news-media/news/",
        "rss": (
            "https://news.google.com/rss/search?"
            "q=site%3Auefa.com%20(football%20OR%20soccer%20OR%20futsal)"
            "&hl=en-US&gl=US&ceid=US:en"
        ),
    },
    "ASJF News": {
        "domain": "asjfnews.com",
        "page": "https://asjfnews.com/",
        "rss": None,
    },
}

# کلمات مربوط به فوتبال و فوتسال
SPORT_KEYWORDS = [
    "football",
    "soccer",
    "futsal",
    "afghanistan premier league",
    "afghan premier league",
    "afpl",
    "apl",
    "premier league",
    "champions league",
    "world cup",
    "fifa",
    "uefa",
    "afc",
    "asia cup",
    "la liga",
    "bundesliga",
    "serie a",
    "ligue 1",
    "goalkeeper",
    "striker",
    "midfielder",
    "defender",
    "footballer",
    "football club",
    "football team",
    "national team",
    "coach",
    "transfer",
    "match",
    "league",
    "cup",
    "soccer team",
    "soccer club",
    "football federation",
    "futsal league",
    "futsal team",
    "futsal club",
    "فوتبال",
    "فوتسال",
    "لیگ برتر",
    "جام فوتبال",
    "تیم ملی فوتبال",
]

# ورزش‌هایی که نباید از ASJF منتشر شوند
EXCLUDED_SPORTS = [
    "handball",
    "volleyball",
    "cricket",
    "basketball",
    "tennis",
    "badminton",
    "boxing",
    "wrestling",
    "athletics",
    "swimming",
    "hockey",
    "kabaddi",
    "rugby",
    "table tennis",
    "وزنه برداری",
    "والیبال",
    "هندبال",
    "کریکت",
    "بسکتبال",
    "کشتی",
    "بوکس",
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

        return host == domain or host.endswith("." + domain)

    except Exception:
        return False


def is_allowed_football_news(title, description="", strict=False):
    text = (title + " " + description).lower()

    if strict:
        if any(word in text for word in EXCLUDED_SPORTS):
            return False

    return any(word in text for word in SPORT_KEYWORDS)


def get_page(url, timeout=TIMEOUT, redirects=True):
    try:
        response = session.get(
            url,
            timeout=timeout,
            allow_redirects=redirects
        )

        response.raise_for_status()
        return response

    except requests.RequestException as error:
        logging.warning("دریافت ناموفق %s: %s", url, error)
        return None


# =========================================================
# تاریخچه خبرهای منتشرشده
# =========================================================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        logging.info("فایل تاریخچه هنوز وجود ندارد.")
        return set()

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        history = set()

        if isinstance(data, list):
            for item in data:
                if isinstance(item, str):
                    history.add(normalize_url(item))
                elif isinstance(item, dict):
                    url = item.get("url") or item.get("link")
                    if url:
                        history.add(normalize_url(url))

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
                        history.add(normalize_url(item))
                    elif isinstance(item, dict):
                        url = item.get("url") or item.get("link")
                        if url:
                            history.add(normalize_url(url))
            else:
                for key, value in data.items():
                    if isinstance(key, str) and key.startswith("http"):
                        history.add(normalize_url(key))
                    elif isinstance(value, dict):
                        url = value.get("url") or value.get("link")
                        if url:
                            history.add(normalize_url(url))

        history.discard("")
        logging.info("تعداد لینک‌های تاریخچه: %s", len(history))

        return history

    except Exception as error:
        logging.error("خطا در خواندن تاریخچه: %s", error)
        return set()


def save_history(history):
    try:
        data = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "published_urls": sorted(history),
        }

        temp_file = HISTORY_FILE + ".tmp"

        with open(temp_file, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)

        os.replace(temp_file, HISTORY_FILE)
        logging.info("تاریخچه ذخیره شد.")

    except Exception as error:
        logging.error("ذخیره تاریخچه ناموفق بود: %s", error)


# =========================================================
# دریافت خبر از Google News RSS برای FIFA و UEFA
# =========================================================

def resolve_news_link(link, domain):
    """
    اگر لینک مستقیم به ناشر باشد همان را می‌پذیرد.
    در غیر این صورت تلاش می‌کند لینک Google News را باز کند.
    اگر بازشدن به دامنه ناشر نرسد، لینک Google News را نگه می‌دارد.
    """

    link = normalize_url(link)

    if belongs_to_domain(link, domain):
        return link

    if "news.google.com" not in (urlparse(link).hostname or ""):
        return ""

    try:
        response = session.get(
            link,
            timeout=(5, 8),
            allow_redirects=True,
            stream=True
        )

        final_url = normalize_url(response.url)
        response.close()

        if belongs_to_domain(final_url, domain):
            return final_url

    except requests.RequestException:
        pass

    return link


def get_rss_news(source_name, config):
    results = []

    rss_url = config.get("rss")
    domain = config["domain"]

    if not rss_url:
        return results

    response = get_page(rss_url, timeout=(6, 10))

    if not response:
        logging.warning("%s RSS دریافت نشد.", source_name)
        return results

    try:
        root = ET.fromstring(response.content)

        for item in root.findall(".//item"):
            title = clean_text(item.findtext("title", ""))
            description = clean_text(item.findtext("description", ""))
            link = clean_text(item.findtext("link", ""))
            pub_date = clean_text(item.findtext("pubDate", ""))

            source_element = item.find("source")
            publisher_url = ""

            if source_element is not None:
                publisher_url = (
                    source_element.attrib.get("url", "")
                )

            # فقط خبرهایی که ناشر آن‌ها FIFA یا UEFA است
            if not belongs_to_domain(publisher_url, domain):
                continue

            if not is_allowed_football_news(title, description):
                continue

            final_link = resolve_news_link(link, domain)

            if not final_link:
                continue

            image_url = ""

            for child in list(item):
                tag = child.tag.lower()

                if tag.endswith("enclosure"):
                    image_url = child.attrib.get("url", "")
                    break

                if tag.endswith("content"):
                    image_url = child.attrib.get("url", "")
                    if image_url:
                        break

            results.append({
                "source": source_name,
                "title": title,
                "description": description,
                "url": final_link,
                "image": image_url,
                "published": pub_date,
            })

        logging.info(
            "%s RSS: %s خبر فوتبال پیدا شد.",
            source_name,
            len(results)
        )

    except Exception as error:
        logging.warning("%s RSS خطا داشت: %s", source_name, error)

    return results


# =========================================================
# استخراج خبر از صفحه رسمی FIFA و UEFA
# =========================================================

def extract_jsonld(soup, source_name, domain):
    results = []

    scripts = soup.find_all(
        "script",
        type="application/ld+json"
    )

    for script in scripts:
        try:
            data = json.loads(
                script.string or script.get_text()
            )

            objects = data if isinstance(data, list) else [data]

            index = 0

            while index < len(objects):
                obj = objects[index]
                index += 1

                if not isinstance(obj, dict):
                    continue

                graph = obj.get("@graph")

                if isinstance(graph, list):
                    objects.extend(graph)

                title = clean_text(
                    obj.get("headline")
                    or obj.get("name")
                    or ""
                )

                url = obj.get("url") or obj.get("mainEntityOfPage")

                if isinstance(url, dict):
                    url = url.get("@id", "")

                if not title or not url:
                    continue

                url = urljoin(
                    "https://" + domain,
                    str(url)
                )

                if not belongs_to_domain(url, domain):
                    continue

                description = clean_text(
                    obj.get("description", "")
                )

                if not is_allowed_football_news(title, description):
                    continue

                image = obj.get("image", "")

                if isinstance(image, dict):
                    image = image.get("url", "")
                elif isinstance(image, list):
                    image = image[0] if image else ""

                results.append({
                    "source": source_name,
                    "title": title,
                    "description": description,
                    "url": normalize_url(url),
                    "image": image,
                    "published": str(obj.get("datePublished", "")),
                })

        except Exception:
            continue

    return results


def scrape_official_page(source_name, config):
    response = get_page(config["page"])

    if not response:
        logging.warning("%s صفحه رسمی در دسترس نیست.", source_name)
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    domain = config["domain"]

    results = extract_jsonld(
        soup,
        source_name,
        domain
    )

    for anchor in soup.find_all("a", href=True):
        title = clean_text(anchor.get_text(" ", strip=True))

        if len(title) < 18 or len(title) > 220:
            continue

        url = normalize_url(
            urljoin(response.url, anchor["href"])
        )

        if not url or not belongs_to_domain(url, domain):
            continue

        path = urlparse(url).path.lower()

        if "/news" not in path:
            continue

        if not is_allowed_football_news(title):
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

        results.append({
            "source": source_name,
            "title": title,
            "description": "",
            "url": url,
            "image": image_url,
            "published": "",
        })

    unique = {}

    for item in results:
        unique[item["url"]] = item

    logging.info(
        "%s صفحه رسمی: %s خبر پیدا شد.",
        source_name,
        len(unique)
    )

    return list(unique.values())


# =========================================================
# استخراج خبر از ASJF
# =========================================================

def scrape_asjf():
    config = SOURCES["ASJF News"]

    response = get_page(config["page"])

    if not response:
        logging.warning("ASJF دریافت نشد.")
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    results = []

    for anchor in soup.find_all("a", href=True):
        title = clean_text(anchor.get_text(" ", strip=True))

        if len(title) < 15 or len(title) > 220:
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

        # فقط فوتبال و فوتسال؛ حذف سایر ورزش‌ها
        if not is_allowed_football_news(title, strict=True):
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

        results.append({
            "source": "ASJF News",
            "title": title,
            "description": "",
            "url": url,
            "image": image_url,
            "published": "",
        })

    unique = {}

    for item in results:
        unique[item["url"]] = item

    logging.info(
        "ASJF: %s خبر فوتبال و فوتسال پیدا شد.",
        len(unique)
    )

    return list(unique.values())


# =========================================================
# اطلاعات تکمیلی خبر
# =========================================================

def get_article_details(item):
    # برای لینک‌های Google News نیازی به بازکردن صفحه واسطه نیست
    host = (urlparse(item["url"]).hostname or "").lower()

    if host == "news.google.com":
        return item

    response = get_page(
        item["url"],
        timeout=(5, 9)
    )

    if not response:
        return item

    soup = BeautifulSoup(response.text, "html.parser")

    if not item.get("title"):
        tag = soup.find("meta", property="og:title")

        if tag:
            item["title"] = clean_text(tag.get("content", ""))

    if not item.get("description"):
        for attrs in [
            {"property": "og:description"},
            {"name": "description"},
        ]:
            tag = soup.find("meta", attrs=attrs)

            if tag and tag.get("content"):
                item["description"] = clean_text(tag["content"])
                break

        if not item.get("description"):
            paragraph = soup.find("p")

            if paragraph:
                item["description"] = clean_text(
                    paragraph.get_text(" ", strip=True)
                )

    if not item.get("image"):
        tag = soup.find("meta", property="og:image")

        if tag:
            item["image"] = urljoin(
                response.url,
                tag.get("content", "")
            )

    return item


# =========================================================
# ترجمه فارسی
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
                "q": text[:3000],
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
# ارسال به تلگرام
# =========================================================

def telegram_send(method, data=None, files=None):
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
            logging.error("خطای تلگرام: %s", result)
            return False

        return True

    except Exception as error:
        logging.error("ارسال به تلگرام ناموفق بود: %s", error)
        return False


def send_news(item):
    title_fa = translate_to_persian(item.get("title", ""))
    description_fa = translate_to_persian(
        item.get("description", "")
    )

    title_fa = title_fa[:180]
    description_fa = description_fa[:450]

    caption = (
        "⚽ <b>Football Golran | اخبار فوتبال</b>\n\n"
        f"📰 <b>{html.escape(title_fa)}</b>\n\n"
    )

    if description_fa:
        caption += html.escape(description_fa) + "\n\n"

    caption += (
        f"🌐 منبع: {html.escape(item['source'])}\n"
        f"🔗 <a href=\"{html.escape(item['url'], quote=True)}\">"
        "مشاهده خبر اصلی</a>"
    )

    if len(caption) > 1000:
        caption = caption[:950] + "\n\nمتن خبر کوتاه شد."

    image_url = item.get("image", "")

    # اگر عکس موجود بود، ابتدا عکس را ارسال می‌کنیم
    if image_url:
        try:
            image_response = session.get(
                image_url,
                timeout=(5, 10)
            )

            image_response.raise_for_status()

            content_type = image_response.headers.get(
                "Content-Type", ""
            )

            if content_type.startswith("image/"):
                success = telegram_send(
                    "sendPhoto",
                    data={
                        "chat_id": CHANNEL,
                        "caption": caption,
                        "parse_mode": "HTML",
                    },
                    files={
                        "photo": (
                            "football-news.jpg",
                            image_response.content,
                            content_type
                        )
                    }
                )

                if success:
                    return True

        except Exception as error:
            logging.warning("عکس ارسال نشد: %s", error)

    # در نبود عکس، خبر به شکل متن ارسال می‌شود
    return telegram_send(
        "sendMessage",
        data={
            "chat_id": CHANNEL,
            "text": caption,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        }
    )


# =========================================================
# جمع‌آوری خبرها
# =========================================================

def collect_all_news():
    all_news = []

    for source_name in ("FIFA", "UEFA"):
        config = SOURCES[source_name]

        try:
            rss_news = get_rss_news(source_name, config)
            all_news.extend(rss_news)
        except Exception as error:
            logging.warning("%s RSS error: %s", source_name, error)

        try:
            page_news = scrape_official_page(source_name, config)
            all_news.extend(page_news)
        except Exception as error:
            logging.warning("%s page error: %s", source_name, error)

    try:
        all_news.extend(scrape_asjf())
    except Exception as error:
        logging.warning("ASJF error: %s", error)

    unique = {}

    for item in all_news:
        url = normalize_url(item.get("url", ""))

        if not url:
            continue

        item["url"] = url
        unique[url] = item

    logging.info(
        "مجموع خبرهای پیدا شده: %s",
        len(unique)
    )

    return list(unique.values())


# =========================================================
# اجرای اصلی
# =========================================================

def main():
    if not TOKEN:
        raise RuntimeError(
            "Secret به نام TELEGRAM_BOT_TOKEN تنظیم نشده است."
        )

    logging.info("ربات Football Golran شروع شد.")

    history = load_history()

    all_news = collect_all_news()

    fresh_news = [
        item for item in all_news
        if normalize_url(item["url"]) not in history
    ]

    logging.info(
        "تعداد خبرهای جدید: %s",
        len(fresh_news)
    )

    selected_news = fresh_news[:MAX_NEWS_PER_RUN]

    published_count = 0

    for item in selected_news:
        try:
            logging.info(
                "آماده‌سازی خبر از %s: %s",
                item["source"],
                item["title"]
            )

            item = get_article_details(item)

            if not item.get("title"):
                continue

            success = send_news(item)

            if success:
                history.add(normalize_url(item["url"]))
                save_history(history)

                published_count += 1

                logging.info(
                    "خبر منتشر شد: %s",
                    item["title"]
                )

                time.sleep(2)

            else:
                logging.error(
                    "خبر منتشر نشد: %s",
                    item["url"]
                )

        except Exception:
            logging.exception("خطا هنگام انتشار یک خبر")

    logging.info(
        "پایان کار؛ تعداد خبرهای منتشرشده: %s",
        published_count
    )


if __name__ == "__main__":
    main()
