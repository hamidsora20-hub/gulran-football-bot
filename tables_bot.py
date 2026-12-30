
import os
import re
import json
import time
import html
import hashlib
import logging
from datetime import datetime, timezone, timedelta
from urllib.parse import urljoin, urlparse, urlunparse

import requests
import feedparser
from bs4 import BeautifulSoup


# =========================================================
# تنظیمات اصلی
# =========================================================

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

HISTORY_FILE = "tables_published.json"

# حداکثر خبر از هر منبع در هر اجرا
MAX_POSTS_PER_SOURCE = 2

# خبرهای قدیمی‌تر از این مدت نادیده گرفته می‌شوند
MAX_AGE_HOURS = 168

REQUEST_TIMEOUT = 25
SLEEP_BETWEEN_POSTS = 2

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
    )
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# =========================================================
# منابع RSS
# =========================================================

RSS_SOURCES = [
    {
        "name": "BBC Sport",
        "url": "https://feeds.bbci.co.uk/sport/football/rss.xml",
        "trusted": True
    },
    {
        "name": "Sky Sports",
        "url": "https://www.skysports.com/rss/11095",
        "trusted": True
    },
    {
        "name": "ESPN",
        "url": "https://www.espn.com/espn/rss/soccer/news",
        "trusted": True
    },
    {
        "name": "The Guardian",
        "url": "https://www.theguardian.com/football/rss",
        "trusted": True
    },
    {
        "name": "CBS Sports",
        "url": "https://www.cbssports.com/rss/headlines/soccer/",
        "trusted": True
    },
    {
        "name": "Varzesh3",
        "url": "https://www.varzesh3.com/rss",
        "trusted": False
    },
    {
        "name": "Sport Persian",
        "url": "https://sportpersian.com/rss",
        "trusted": False
    },
    {
        "name": "Purson Football",
        "url": "https://purson.ir/fa/rss/service/1335/football",
        "trusted": True
    },
    {
        "name": "Khaama Press RSS",
        "url": "https://www.khaama.com/category/sports/feed/",
        "trusted": False
    },
]


# =========================================================
# منابع وب‌سایت‌های خبری
# =========================================================

HTML_SOURCES = [
    {
        "name": "ASJF News",
        "url": "https://asjfnews.com/",
        "trusted": False
    },
    {
        "name": "Khaama Press Sports",
        "url": "https://www.khaama.com/category/sports/",
        "trusted": False
    },
    {
        "name": "Afghanistan Football Federation",
        "url": "https://aff.org.af/",
        "trusted": False
    },
    {
        "name": "Footballi",
        "url": "https://footballi.net/",
        "trusted": False
    },
    {
        "name": "Tarafdari",
        "url": "https://www.tarafdari.com/",
        "trusted": False
    },
    {
        "name": "Pars Football",
        "url": "https://www.parsfootball.com/",
        "trusted": False
    },
]


# =========================================================
# کلمات تشخیص فوتبال
# =========================================================

PERSIAN_FOOTBALL = [
    "فوتبال",
    "فوتسال",
    "لیگ برتر فوتبال",
    "لیگ قهرمانان",
    "جام جهانی فوتبال",
    "تیم ملی فوتبال",
    "فدراسیون فوتبال",
    "بازیکن فوتبال",
    "مربی فوتبال",
    "باشگاه فوتبال",
    "مسابقه فوتبال",
]

ENGLISH_FOOTBALL = [
    "football",
    "soccer",
    "futsal",
    "premier league",
    "champions league",
    "world cup",
    "fa cup",
    "uefa",
    "fifa",
    "la liga",
    "serie a",
    "bundesliga",
    "ligue 1",
    "europa league",
    "conference league",
    "copa america",
    "afcon",
    "mls",
]

FOOTBALL_CLUBS = [
    "real madrid",
    "barcelona",
    "manchester united",
    "manchester city",
    "liverpool",
    "arsenal",
    "chelsea",
    "tottenham",
    "spurs",
    "newcastle",
    "bayern munich",
    "borussia dortmund",
    "psg",
    "paris saint-germain",
    "juventus",
    "inter milan",
    "ac milan",
    "napoli",
    "atletico madrid",
    "aston villa",
    "brighton",
    "everton",
    "west ham",
    "crystal palace",
    "leicester city",
    "ajax",
    "benfica",
    "porto",
    "sporting cp",
    "celtic",
    "rangers",
    "al hilal",
    "al nassr",
    "al ittihad",
    "al ahli",
    "afghanistan national team",
    "afghanistan football",
    "iran national team",
]

PERSIAN_CLUBS = [
    "پرسپولیس",
    "استقلال",
    "سپاهان",
    "تراکتور",
    "منچستریونایتد",
    "منچسترسیتی",
    "رئال مادرید",
    "بارسلونا",
    "لیورپول",
    "آرسنال",
    "چلسی",
    "بایرن مونیخ",
    "یوونتوس",
    "پاری سن ژرمن",
    "پاری‌سن‌ژرمن",
    "اتلتیکو مادرید",
    "النصر",
    "الهلال",
    "تیم ملی افغانستان",
    "تیم ملی ایران",
]

EXCLUDED_SPORTS = [
    "cricket", "basketball", "volleyball", "tennis",
    "handball", "rugby", "baseball", "boxing",
    "wrestling", "formula 1", "formula one",
    "motorsport", "hockey", "golf",
    "کریکت", "بسکتبال", "والیبال", "تنیس",
    "هندبال", "راگبی", "کشتی", "بوکس", "هاکی", "گلف",
]

EXCLUDED_INCIDENTS = [
    "speedboat",
    "boat accident",
    "car crash",
    "plane crash",
    "air crash",
    "dies in",
    "died in",
    "death of",
    "found dead",
    "killed in",
    "murder",
    "fatal accident",
    "accident",
    "police investigation",
    "court case",
    "arrested over",
    "assault case",
    "درگذشت",
    "درگذشتند",
    "جان باخت",
    "جان باختند",
    "کشته شد",
    "کشته شدند",
    "حادثه رانندگی",
    "تصادف",
    "سانحه",
    "قتل",
    "بازداشت به اتهام",
]


# =========================================================
# ابزارهای عمومی
# =========================================================

def clean_text(value):
    if not value:
        return ""

    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="ignore")

    value = BeautifulSoup(str(value), "html.parser").get_text(" ")
    value = html.unescape(value)
    value = re.sub(r"\s+", " ", value)

    return value.strip()


def normalize_url(url):
    if not url:
        return ""

    try:
        parsed = urlparse(url.strip())

        return urlunparse((
            parsed.scheme.lower() or "https",
            parsed.netloc.lower(),
            parsed.path.rstrip("/"),
            "",
            "",
            ""
        ))
    except Exception:
        return url.strip()


def make_news_id(url, title):
    # شناسه بر اساس عنوان ساخته می‌شود تا خبر یکسان
    # با لینک‌های متفاوت هم دوباره منتشر نشود.
    normalized_title = re.sub(
        r"[^a-z0-9\u0600-\u06FF]+",
        "",
        clean_text(title).lower()
    )

    if not normalized_title:
        normalized_title = normalize_url(url)

    return hashlib.sha256(
        normalized_title.encode("utf-8", errors="ignore")
    ).hexdigest()


def parse_date(entry):
    for key in ("published_parsed", "updated_parsed"):
        value = entry.get(key)

        if value:
            try:
                return datetime(
                    *value[:6],
                    tzinfo=timezone.utc
                )
            except Exception:
                pass

    for key in ("published", "updated", "date"):
        value = entry.get(key)

        if value:
            try:
                parsed = datetime.fromisoformat(
                    str(value).replace("Z", "+00:00")
                )

                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)

                return parsed.astimezone(timezone.utc)
            except Exception:
                pass

    return None


def is_too_old(published):
    if not published:
        return False

    return (
        datetime.now(timezone.utc) - published
        > timedelta(hours=MAX_AGE_HOURS)
    )


def contains_any(text, words):
    return any(word in text for word in words)


# =========================================================
# فیلتر خبرهای فوتبال
# =========================================================

def is_relevant_news(title, summary, trusted=False):
    title_text = clean_text(title).lower()
    summary_text = clean_text(summary).lower()

    if not title_text:
        return False

    combined = title_text + " " + summary_text

    # حذف خبرهای حادثه و موضوعات غیرمرتبط
    if contains_any(title_text, EXCLUDED_INCIDENTS):
        return False

    # حذف خبرهایی که عنوانشان مربوط به ورزش دیگری است
    if contains_any(title_text, EXCLUDED_SPORTS):
        return False

    explicit_words = (
        PERSIAN_FOOTBALL
        + ENGLISH_FOOTBALL
        + PERSIAN_CLUBS
        + FOOTBALL_CLUBS
    )

    # عنوان صریحاً به فوتبال اشاره دارد
    if contains_any(title_text, explicit_words):
        return True

    # برای منابع تخصصی فوتبال، عنوان کوتاه هم بررسی می‌شود
    if trusted:
        trusted_context = [
            "transfer",
            "manager",
            "coach",
            "striker",
            "goalkeeper",
            "midfielder",
            "defender",
            "match",
            "fixture",
            "qualifier",
            "signing",
            "premier",
            "champions",
            "cup",
            "league",
        ]

        if contains_any(title_text, trusted_context):
            if contains_any(
                combined,
                FOOTBALL_CLUBS + ENGLISH_FOOTBALL + PERSIAN_CLUBS
            ):
                return True

    return False


# =========================================================
# تاریخچه خبرهای منتشرشده
# =========================================================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return set()

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if isinstance(data, list):
            return set(data)

        if isinstance(data, dict):
            return set(data.get("published", []))

    except Exception as error:
        logging.warning("خواندن تاریخچه ناموفق بود: %s", error)

    return set()


def save_history(history):
    data = {
        "published": list(history)[-10000:],
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

    temporary_file = HISTORY_FILE + ".tmp"

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)

    os.replace(temporary_file, HISTORY_FILE)


# =========================================================
# ترجمه به فارسی
# =========================================================

def translate_to_persian(text):
    text = clean_text(text)

    if not text:
        return ""

    # متن فارسی را دوباره ترجمه نکن
    if re.search(r"[\u0600-\u06FF]", text):
        return text

    try:
        response = session.get(
            "https://translate.googleapis.com/translate_a/single",
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": "fa",
                "dt": "t",
                "q": text,
            },
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()
        result = response.json()

        translated = "".join(
            part[0]
            for part in result[0]
            if part and part[0]
        )

        return translated.strip() or text

    except Exception as error:
        logging.warning("ترجمه ناموفق بود: %s", error)
        return text


# =========================================================
# دریافت تصویر خبر
# =========================================================

def get_entry_image(entry):
    try:
        for field in ("media_content", "media_thumbnail"):
            media = entry.get(field)

            if media:
                for item in media:
                    if item.get("url"):
                        return item["url"]

        for item in entry.get("links", []):
            if item.get("type", "").startswith("image/"):
                return item.get("href")

        description = entry.get("summary", "")
        soup = BeautifulSoup(description, "html.parser")
        image = soup.find("img")

        if image:
            return image.get("src")

    except Exception:
        pass

    return None


def get_article_image(url):
    if not url:
        return None

    try:
        response = session.get(
            url,
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        for attrs in [
            {"property": "og:image"},
            {"name": "twitter:image"},
        ]:
            tag = soup.find("meta", attrs=attrs)

            if tag and tag.get("content"):
                return urljoin(url, tag["content"])

    except Exception:
        pass

    return None


# =========================================================
# خواندن RSS
# =========================================================

def read_rss_source(source):
    results = []

    try:
        response = session.get(
            source["url"],
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        feed = feedparser.parse(response.content)

        if not feed.entries:
            logging.warning(
                "%s: فید خبر ندارد.",
                source["name"]
            )
            return results

        for entry in feed.entries:
            title = clean_text(entry.get("title", ""))
            link = entry.get("link", "")

            summary = clean_text(
                entry.get("summary", "")
                or entry.get("description", "")
            )

            if not title or not link:
                continue

            if not is_relevant_news(
                title,
                summary,
                source.get("trusted", False)
            ):
                continue

            published = parse_date(entry)

            if is_too_old(published):
                continue

            results.append({
                "title": title,
                "summary": summary[:1200],
                "url": link,
                "source": source["name"],
                "published": published,
                "image": get_entry_image(entry),
            })

        logging.info(
            "%s: %s خبر فوتبال/فوتسال پیدا شد.",
            source["name"],
            len(results)
        )

    except Exception as error:
        logging.warning(
            "دریافت ناموفق %s: %s",
            source["url"],
            error
        )

    return results


# =========================================================
# خواندن سایت‌های HTML
# =========================================================

def extract_html_date(soup):
    for attrs in [
        {"property": "article:published_time"},
        {"name": "date"},
        {"name": "pubdate"},
    ]:
        tag = soup.find("meta", attrs=attrs)

        if tag and tag.get("content"):
            try:
                value = datetime.fromisoformat(
                    tag["content"].replace("Z", "+00:00")
                )

                if value.tzinfo is None:
                    value = value.replace(tzinfo=timezone.utc)

                return value.astimezone(timezone.utc)
            except Exception:
                pass

    time_tag = soup.find("time")

    if time_tag and time_tag.get("datetime"):
        try:
            parsed = datetime.fromisoformat(
                time_tag["datetime"].replace("Z", "+00:00")
            )

            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)

            return parsed.astimezone(timezone.utc)
        except Exception:
            pass

    return None


def read_html_source(source):
    results = []

    try:
        response = session.get(
            source["url"],
            timeout=REQUEST_TIMEOUT
        )

        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        candidates = soup.select(
            "article a[href], h1 a[href], h2 a[href], h3 a[href]"
        )

        if not candidates:
            candidates = soup.find_all("a", href=True)

        seen_links = set()

        for anchor in candidates:
            title = clean_text(
                anchor.get_text(" ", strip=True)
            )

            if len(title) < 18 or len(title) > 220:
                continue

            link = urljoin(
                source["url"],
                anchor.get("href", "")
            )

            if not link.startswith(("http://", "https://")):
                continue

            normalized_link = normalize_url(link)

            if normalized_link in seen_links:
                continue

            seen_links.add(normalized_link)

            if not is_relevant_news(
                title,
                "",
                source.get("trusted", False)
            ):
                continue

            results.append({
                "title": title,
                "summary": "",
                "url": link,
                "source": source["name"],
                "published": None,
                "image": None,
            })

            if len(results) >= 30:
                break

        logging.info(
            "%s: %s خبر فوتبال/فوتسال پیدا شد.",
            source["name"],
            len(results)
        )

    except Exception as error:
        logging.warning(
            "دریافت ناموفق %s: %s",
            source["name"],
            error
        )

    return results


# =========================================================
# جمع‌آوری خبرها از تمام منابع
# =========================================================

def collect_all_news():
    all_news = []

    for source in RSS_SOURCES:
        all_news.extend(read_rss_source(source))

    for source in HTML_SOURCES:
        all_news.extend(read_html_source(source))

    return all_news


# =========================================================
# حذف خبرهای تکراری
# =========================================================

def remove_duplicates(news):
    unique = []
    seen_ids = set()

    for item in news:
        news_id = make_news_id(
            item["url"],
            item["title"]
        )

        if news_id in seen_ids:
            continue

        seen_ids.add(news_id)
        item["news_id"] = news_id
        unique.append(item)

    return unique


# =========================================================
# مرتب‌سازی بر اساس جدیدترین تاریخ
# =========================================================

def sort_by_date(news):
    return sorted(
        news,
        key=lambda item: (
            item.get("published") is not None,
            item.get("published") or datetime.min.replace(
                tzinfo=timezone.utc
            )
        ),
        reverse=True
    )


# =========================================================
# انتخاب حداکثر دو خبر از هر منبع
# =========================================================

def select_news(news, history):
    fresh_news = [
        item for item in news
        if item["news_id"] not in history
    ]

    fresh_news = sort_by_date(fresh_news)

    logging.info(
        "تعداد خبرهای تازه و منتشرنشده: %s",
        len(fresh_news)
    )

    selected = []
    source_counts = {}

    for item in fresh_news:
        source_name = item["source"]

        current_count = source_counts.get(source_name, 0)

        if current_count >= MAX_POSTS_PER_SOURCE:
            continue

        selected.append(item)
        source_counts[source_name] = current_count + 1

    for source_name, count in source_counts.items():
        logging.info(
            "%s: %s خبر برای انتشار انتخاب شد.",
            source_name,
            count
        )

    logging.info(
        "مجموع خبرهای انتخاب‌شده از تمام منابع: %s",
        len(selected)
    )

    return selected


# =========================================================
# ارسال پیام به تلگرام
# =========================================================

def telegram_send_message(message):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    response = session.post(
        url,
        data={
            "chat_id": CHANNEL,
            "text": message,
            "disable_web_page_preview": False,
        },
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(str(result))

    return True


def telegram_send_photo(image_url, caption):
    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"

    response = session.post(
        url,
        data={
            "chat_id": CHANNEL,
            "photo": image_url,
            "caption": caption[:1000],
        },
        timeout=REQUEST_TIMEOUT
    )

    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(str(result))

    return True


# =========================================================
# ساخت و انتشار خبر فارسی
# =========================================================

def publish_news(item):
    original_title = item["title"]
    original_summary = item.get("summary", "")

    persian_title = translate_to_persian(original_title)

    if original_summary:
        persian_summary = translate_to_persian(
            original_summary[:700]
        )
    else:
        persian_summary = ""

    caption = (
        "⚽ فوتبال گلران | اخبار فوتبال\n\n"
        f"📰 {persian_title}\n\n"
    )

    if persian_summary:
        caption += f"{persian_summary[:400]}\n\n"

    caption += (
        f"🌐 منبع: {item['source']}\n"
        f"🔗 لینک خبر: {item['url']}\n\n"
        "📢 Football Golran"
    )

    caption = caption[:1000]

    image_url = item.get("image")

    if not image_url:
        image_url = get_article_image(item["url"])

    if image_url:
        try:
            telegram_send_photo(image_url, caption)
            return True

        except Exception as error:
            logging.warning(
                "ارسال عکس ناموفق بود؛ ارسال متن انجام می‌شود: %s",
                error
            )

    telegram_send_message(caption)
    return True


# =========================================================
# اجرای اصلی
# =========================================================

def main():
    logging.info("ربات Football Golran شروع شد.")

    history = load_history()

    logging.info(
        "تعداد خبرهای موجود در تاریخچه: %s",
        len(history)
    )

    all_news = collect_all_news()

    all_news = remove_duplicates(all_news)

    logging.info(
        "مجموع خبرهای یکتای پیدا شده: %s",
        len(all_news)
    )

    selected_news = select_news(
        all_news,
        history
    )

    published_count = 0

    for item in selected_news:
        try:
            logging.info(
                "در حال انتشار از %s: %s",
                item["source"],
                item["title"]
            )

            publish_news(item)

            # فقط بعد از ارسال موفق، خبر وارد تاریخچه می‌شود
            history.add(item["news_id"])
            save_history(history)

            published_count += 1

            logging.info("خبر با موفقیت منتشر شد.")

            time.sleep(SLEEP_BETWEEN_POSTS)

        except Exception as error:
            logging.error(
                "انتشار خبر از %s ناموفق بود: %s",
                item["source"],
                error
            )

    logging.info(
        "پایان کار؛ تعداد خبرهای منتشرشده: %s",
        published_count
    )


if __name__ == "__main__":
    main()
