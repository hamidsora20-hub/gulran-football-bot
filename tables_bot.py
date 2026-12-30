
import os
import re
import json
import time
import html
import logging
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup


# =========================================================
# تنظیمات اصلی
# =========================================================

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

HISTORY_FILE = "tables_published.json"

MAX_POSTS_PER_RUN = 6
MAX_HISTORY = 2000
REQUEST_TIMEOUT = 25

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,fa;q=0.8",
}

SOURCES = [
    {
        "name": "FIFA",
        "url": "https://www.fifa.com/news",
        "domain": "fifa.com",
        "kind": "fifa",
    },
    {
        "name": "UEFA",
        "url": "https://www.uefa.com/news-media/news/",
        "domain": "uefa.com",
        "kind": "uefa",
    },
    {
        "name": "ASJF NEWS افغانستان",
        "url": "https://asjfnews.com/",
        "domain": "asjfnews.com",
        "kind": "asjf",
    },
]

# کلمات مرتبط با فوتبال برای فیلتر خبرهای ASJF
FOOTBALL_KEYWORDS = [
    "football", "soccer", "futsal", "afghanistan football",
    "afghan football", "football federation", "national team",
    "premier league", "champions league", "world cup",
    "فوتبال", "فوتسال", "افغانستان", "تیم ملی",
]


# =========================================================
# لاگ
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)


# =========================================================
# درخواست HTTP
# =========================================================

session = requests.Session()
session.headers.update(HEADERS)


def get_page(url):
    try:
        response = session.get(
            url,
            timeout=REQUEST_TIMEOUT,
            allow_redirects=True,
        )
        response.raise_for_status()

        if not response.encoding or response.encoding.lower() == "iso-8859-1":
            response.encoding = response.apparent_encoding

        return response.text

    except requests.RequestException as exc:
        logging.warning("خطا در دریافت صفحه %s: %s", url, exc)
        return None


# =========================================================
# پاک‌سازی لینک
# =========================================================

def clean_url(url):
    if not url:
        return ""

    parts = urlsplit(url)

    if parts.scheme not in ("http", "https"):
        return ""

    # حذف پارامترهای تبلیغاتی و fragment
    return urlunsplit((
        parts.scheme,
        parts.netloc.lower(),
        parts.path.rstrip("/") or "/",
        "",
        "",
    ))


def is_same_domain(url, domain):
    try:
        host = urlsplit(url).netloc.lower()
        return host == domain or host.endswith("." + domain)
    except Exception:
        return False


# =========================================================
# بررسی ارتباط خبر با فوتبال
# =========================================================

def is_football_news(title, url="", description=""):
    text = f"{title} {url} {description}".lower()

    return any(
        keyword.lower() in text
        for keyword in FOOTBALL_KEYWORDS
    )


# =========================================================
# استخراج عنوان و لینک خبرها
# =========================================================

def collect_listing(source):
    logging.info("بررسی منبع: %s", source["name"])

    page = get_page(source["url"])

    if not page:
        return []

    soup = BeautifulSoup(page, "html.parser")
    found = []
    used = set()

    for a in soup.find_all("a", href=True):
        title = a.get_text(" ", strip=True)

        if len(title) < 18:
            continue

        link = clean_url(urljoin(source["url"], a["href"]))

        if not link:
            continue

        if not is_same_domain(link, source["domain"]):
            continue

        path = urlsplit(link).path.lower()

        if path in ("", "/", "/news", "/news-media", "/about", "/contact"):
            continue

        if any(x in path for x in (
            "/privacy", "/terms", "/login", "/register",
            "/tag/", "/category/", "/author/", "/search",
        )):
            continue

        if link in used:
            continue

        if source["kind"] == "fifa":
            if "/news/" not in path:
                continue

        elif source["kind"] == "uefa":
            if "/news/" not in path:
                continue

        elif source["kind"] == "asjf":
            if not is_football_news(title, link):
                continue

        used.add(link)

        found.append({
            "source": source["name"],
            "url": link,
            "title": title,
        })

        if len(found) >= 15:
            break

    logging.info(
        "%s خبر احتمالی پیدا شد: %s",
        source["name"],
        len(found),
    )

    return found


# =========================================================
# استخراج معلومات صفحه خبر
# =========================================================

def get_meta(soup, *names):
    for name in names:
        tag = soup.find("meta", attrs={"property": name})

        if not tag:
            tag = soup.find("meta", attrs={"name": name})

        if tag and tag.get("content"):
            return tag["content"].strip()

    return ""


def get_article_details(item):
    page = get_page(item["url"])

    if not page:
        return item

    soup = BeautifulSoup(page, "html.parser")

    # عنوان اصلی
    h1 = soup.find("h1")

    if h1:
        title = h1.get_text(" ", strip=True)
        if len(title) > 5:
            item["title"] = title

    # توضیحات
    description = get_meta(
        soup,
        "og:description",
        "description",
        "twitter:description",
    )

    # عکس
    image_url = get_meta(
        soup,
        "og:image",
        "twitter:image",
    )

    if image_url:
        item["image"] = urljoin(item["url"], image_url)

    # اگر توضیحات موجود نبود، متن مقاله را استخراج کن
    if not description:
        article = (
            soup.find("article")
            or soup.find("main")
            or soup.body
        )

        if article:
            paragraphs = []

            for p in article.find_all("p"):
                text = p.get_text(" ", strip=True)

                if len(text) > 45:
                    paragraphs.append(text)

                if len(" ".join(paragraphs)) > 1600:
                    break

            description = " ".join(paragraphs)

    item["description"] = re.sub(
        r"\s+",
        " ",
        description,
    ).strip()[:1800]

    return item


# =========================================================
# ترجمه متن به فارسی
# =========================================================

def translate_chunk(text):
    if not text.strip():
        return text

    try:
        response = requests.get(
            "https://translate.googleapis.com/translate_a/single",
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

    except Exception as exc:
        logging.warning("ترجمه ناموفق بود: %s", exc)
        return text


def translate_to_persian(text):
    if not text:
        return ""

    # تقسیم متن برای جلوگیری از محدودیت درخواست ترجمه
    chunks = []
    remaining = text.strip()

    while remaining:
        if len(remaining) <= 3000:
            chunks.append(remaining)
            break

        cut = remaining.rfind(" ", 0, 3000)

        if cut < 1000:
            cut = 3000

        chunks.append(remaining[:cut])
        remaining = remaining[cut:].strip()

    translated = []

    for chunk in chunks:
        translated.append(translate_chunk(chunk))
        time.sleep(0.3)

    return " ".join(translated).strip()


# =========================================================
# تاریخچه خبرهای منتشرشده
# =========================================================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return {"seen": []}

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            return {"seen": []}

        if not isinstance(data.get("seen"), list):
            data["seen"] = []

        return data

    except Exception as exc:
        logging.warning("خواندن تاریخچه ناموفق بود: %s", exc)
        return {"seen": []}


def save_history(history):
    history["seen"] = history.get("seen", [])[-MAX_HISTORY:]

    temporary_file = HISTORY_FILE + ".tmp"

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(
            history,
            file,
            ensure_ascii=False,
            indent=2,
        )

    os.replace(temporary_file, HISTORY_FILE)


# =========================================================
# انتخاب متعادل از سه منبع
# =========================================================

def select_fair_news(news_by_source, limit):
    selected = []

    lists = {
        name: list(items)
        for name, items in news_by_source.items()
    }

    # به نوبت از هر منبع یک خبر انتخاب می‌شود
    while len(selected) < limit:
        added = False

        for source_name in lists:
            if lists[source_name] and len(selected) < limit:
                selected.append(lists[source_name].pop(0))
                added = True

        if not added:
            break

    return selected


# =========================================================
# ارسال به تلگرام
# =========================================================

def telegram_request(method, data=None, files=None):
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"

    response = requests.post(
        url,
        data=data,
        files=files,
        timeout=40,
    )

    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram error"))

    return result


def build_message(item):
    title = item.get("title", "خبر فوتبال")
    description = item.get("description", "")

    title_fa = translate_to_persian(title)
    description_fa = translate_to_persian(description)

    if not description_fa:
        description_fa = "برای خواندن جزئیات بیشتر، لینک خبر اصلی را باز کنید."

    description_fa = description_fa[:650]

    source = html.escape(item["source"])
    title_fa = html.escape(title_fa)
    description_fa = html.escape(description_fa)
    link = html.escape(item["url"], quote=True)

    message = (
        f"⚽ <b>{title_fa}</b>\n\n"
        f"{description_fa}\n\n"
        f"📰 منبع: <b>{source}</b>\n"
        f'🔗 <a href="{link}">مشاهده خبر اصلی</a>\n\n'
        f"📣 <b>Football Golran</b>"
    )

    return message


def send_news(item):
    message = build_message(item)
    image_url = item.get("image", "")

    # تلاش برای ارسال عکس
    if image_url:
        try:
            image_response = session.get(
                image_url,
                timeout=25,
            )
            image_response.raise_for_status()

            content_type = image_response.headers.get(
                "Content-Type", ""
            )

            if content_type.startswith("image/"):
                telegram_request(
                    "sendPhoto",
                    data={
                        "chat_id": CHANNEL,
                        "photo": image_url,
                        "caption": message[:1024],
                        "parse_mode": "HTML",
                    },
                )

                logging.info("خبر همراه عکس منتشر شد: %s", item["title"])
                return True

        except Exception as exc:
            logging.warning("ارسال عکس ناموفق بود: %s", exc)

    # اگر عکس نبود یا ارسال عکس موفق نشد، متن ارسال شود
    telegram_request(
        "sendMessage",
        data={
            "chat_id": CHANNEL,
            "text": message[:4000],
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        },
    )

    logging.info("خبر متنی منتشر شد: %s", item["title"])
    return True


# =========================================================
# اجرای اصلی
# =========================================================

def main():
    logging.info("ربات خبر Football Golran شروع شد.")

    history = load_history()
    seen = set(history.get("seen", []))

    news_by_source = {}

    # دریافت خبرها از هر سه سایت
    for source in SOURCES:
        items = collect_listing(source)

        fresh = [
            item for item in items
            if item["url"] not in seen
        ]

        news_by_source[source["name"]] = fresh

    # انتخاب حداکثر شش خبر با رعایت نوبت منابع
    selected = select_fair_news(
        news_by_source,
        MAX_POSTS_PER_RUN,
    )

    if not selected:
        logging.info("خبر جدیدی پیدا نشد.")
        return

    logging.info("تعداد خبرهای انتخاب‌شده: %s", len(selected))

    published_count = 0

    for item in selected:
        try:
            item = get_article_details(item)

            # فیلتر دوباره برای اطمینان از مرتبط بودن خبر
            if item["source"].startswith("ASJF"):
                if not is_football_news(
                    item.get("title", ""),
                    item.get("url", ""),
                    item.get("description", ""),
                ):
                    seen.add(item["url"])
                    continue

            send_news(item)

            seen.add(item["url"])
            published_count += 1

            # ذخیره پس از هر خبر برای کاهش احتمال تکرار
            history["seen"] = list(seen)[-MAX_HISTORY:]
            save_history(history)

            time.sleep(2)

        except Exception as exc:
            logging.exception(
                "خطا در انتشار خبر %s: %s",
                item.get("url"),
                exc,
            )

    history["seen"] = list(seen)[-MAX_HISTORY:]
    save_history(history)

    logging.info(
        "پایان کار. تعداد منتشرشده: %s",
        published_count,
    )


if __name__ == "__main__":
    main()
