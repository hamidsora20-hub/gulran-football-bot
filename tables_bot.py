
import os
import re
import json
import time
import html
import hashlib
import logging
from urllib.parse import urljoin, urlparse, urlunparse

import requests
import feedparser
from bs4 import BeautifulSoup


# =========================================================
# تنظیمات
# =========================================================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHANNEL = "@FootballGolran"

HISTORY_FILE = "tables_published.json"
MAX_NEWS_PER_RUN = 6
MAX_HISTORY = 5000

TIMEOUT = 20
TRANSLATE_TIMEOUT = 20

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 Chrome/125.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "fa,en-US;q=0.9,en;q=0.8",
}


# =========================================================
# منابع RSS
# =========================================================

RSS_SOURCES = [
    {
        "name": "BBC Sport",
        "url": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    },
    {
        "name": "Sky Sports",
        "url": "https://www.skysports.com/rss/11095",
    },
    {
        "name": "ESPN",
        "url": "https://www.espn.com/espn/rss/soccer/news",
    },
    {
        "name": "The Guardian",
        "url": "https://www.theguardian.com/football/rss",
    },
    {
        "name": "CBS Sports",
        "url": "https://www.cbssports.com/rss/headlines/soccer/",
    },
    {
        "name": "Varzesh3",
        "url": "https://www.varzesh3.com/rss",
    },
    {
        "name": "Sport Persian",
        "url": "https://sportpersian.com/rss",
    },
    {
        "name": "Sport Persian JSON",
        "url": "https://sportpersian.com/feed.json",
    },
    {
        "name": "Purson Football",
        "url": "https://purson.ir/fa/rss/service/1335/football",
    },
    {
        "name": "Khaama Press",
        "url": "https://www.khaama.com/category/sports/feed/",
    },
    {
        "name": "Khaama Press RSS",
        "url": "https://www.khaama.com/feed/",
    },
]


# =========================================================
# منابعی که از صفحه سایت خوانده می‌شوند
# =========================================================

HTML_SOURCES = [
    {
        "name": "ASJF News",
        "url": "https://asjfnews.com/",
    },
    {
        "name": "Khaama Press Sports",
        "url": "https://www.khaama.com/category/sports/",
    },
    {
        "name": "Afghanistan Football Federation",
        "url": "https://aff.org.af/",
    },
    {
        "name": "Footballi",
        "url": "https://footballi.net/",
    },
    {
        "name": "Tarafdari",
        "url": "https://www.tarafdari.com/",
    },
    {
        "name": "Pars Football",
        "url": "https://www.parsfootball.com/",
    },
]


# =========================================================
# کلیدواژه‌های فیلتر
# =========================================================

FOOTBALL_WORDS = [
    "football", "soccer", "futsal", "fifa", "uefa",
    "premier league", "champions league", "europa league",
    "conference league", "world cup", "club world cup",
    "national team", "football federation", "football club",
    "football team", "transfer", "transfer window",
    "goalkeeper", "striker", "midfielder", "defender",
    "penalty", "hat-trick", "hat trick", "offside",
    "لیگ", "فوتبال", "فوتسال", "تیم ملی",
    "باشگاه", "بازیکن", "مربی", "سرمربی",
    "دروازه بان", "دروازه‌بان", "گلزنی",
    "قهرمانی", "جام", "مسابقه", "دیدار",
    "انتقال", "نقل و انتقالات", "لیگ قهرمانان",
    "جام جهانی", "فدراسیون فوتبال", "لیگ برتر",
    "فوتبال افغانستان", "فوتسال افغانستان",
    "بارسلونا", "رئال مادرید", "منچستر",
    "لیورپول", "آرسنال", "چلسی", "بایرن",
    "پاری سن ژرمن", "مسی", "رونالدو",
    "امباپه", "هالند", "نیمار",
]

EXCLUDED_WORDS = [
    "cricket", "کریکت", "کرکت",
    "handball", "هندبال",
    "volleyball", "والیبال",
    "basketball", "بسکتبال",
    "tennis", "تنیس",
    "boxing", "بوکس",
    "wrestling", "کشتی",
    "badminton", "بدمینتون",
    "formula 1", "فرمول یک",
    "rugby", "راگبی",
    "table tennis", "تنیس روی میز",
    "golf", "گلف",
    "hockey", "هاکی",
    "athletics", "دوومیدانی",
    "swimming", "شنا",
    "cycling", "دوچرخه سواری",
    "chess", "شطرنج",
    "esports", "ورزش الکترونیکی",
]

EXPLICIT_FOOTBALL = [
    "football", "soccer", "futsal",
    "فوتبال", "فوتسال",
    "فدراسیون فوتبال",
    "تیم فوتبال",
    "فوتبال افغانستان",
    "فوتسال افغانستان",
]


# =========================================================
# لاگ و ابزارهای عمومی
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s",
)
log = logging.getLogger("FootballGolran")


def clean_text(value):
    if not value:
        return ""

    soup = BeautifulSoup(str(value), "html.parser")
    result = soup.get_text(" ", strip=True)
    result = html.unescape(result)
    result = re.sub(r"\s+", " ", result)

    return result.strip()


def normalize_url(url):
    if not url:
        return ""

    url = str(url).strip()

    if url.startswith("//"):
        url = "https:" + url

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        return ""

    # حذف پارامترهای تبلیغاتی و رهگیری
    query_parts = []

    for part in parsed.query.split("&"):
        if not part:
            continue

        key = part.split("=", 1)[0].lower()

        if key.startswith("utm_"):
            continue

        if key in ("fbclid", "gclid", "mc_cid", "mc_eid"):
            continue

        query_parts.append(part)

    return urlunparse((
        parsed.scheme,
        parsed.netloc,
        parsed.path.rstrip("/"),
        "",
        "&".join(query_parts),
        "",
    ))


def news_id(url, title):
    value = normalize_url(url)

    if not value:
        value = clean_text(title).lower()

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def get_page(url):
    try:
        response = requests.get(
            url,
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        response.raise_for_status()

        if not response.encoding:
            response.encoding = response.apparent_encoding or "utf-8"

        return response

    except Exception as exc:
        log.warning("دریافت ناموفق %s: %s", url, exc)
        return None


# =========================================================
# فیلتر فوتبال و فوتسال
# =========================================================

def is_football_news(title, summary=""):
    title_text = clean_text(title).lower()
    summary_text = clean_text(summary).lower()

    if not title_text:
        return False

    # عنوان خبر باید نشانه فوتبال یا فوتسال داشته باشد.
    title_is_explicit = any(
        word in title_text for word in EXPLICIT_FOOTBALL
    )

    # اگر عنوان صریحاً فوتبال باشد، خبر پذیرفته می‌شود؛
    # اما خبرهایی که فقط در متن‌شان فوتبال ذکر شده رد می‌شوند.
    if title_is_explicit:
        return True

    combined = title_text + " " + summary_text

    # خبرهای رشته‌های دیگر که عنوان فوتبالی ندارند رد شوند.
    if any(word in combined for word in EXCLUDED_WORDS):
        return False

    # برای خبرهای فارسی یا انگلیسی باید نشانه فوتبالی باشد.
    return any(word in title_text for word in FOOTBALL_WORDS)


# =========================================================
# تاریخچه انتشار
# =========================================================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return set()

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        if isinstance(data, list):
            return set(str(x) for x in data)

        if isinstance(data, dict):
            return set(
                str(x) for x in data.get("published", [])
            )

    except Exception as exc:
        log.warning("خطا در خواندن تاریخچه: %s", exc)

    return set()


def save_history(history):
    values = sorted(history)

    if len(values) > MAX_HISTORY:
        values = values[-MAX_HISTORY:]

    temp = HISTORY_FILE + ".tmp"

    with open(temp, "w", encoding="utf-8") as file:
        json.dump(
            {"published": values},
            file,
            ensure_ascii=False,
            indent=2,
        )

    os.replace(temp, HISTORY_FILE)


# =========================================================
# ترجمه فارسی
# =========================================================

def translate_to_persian(value):
    value = clean_text(value)

    if not value:
        return ""

    # متن فارسی را دوباره ترجمه نکن.
    persian_count = len(
        re.findall(r"[\u0600-\u06FF]", value)
    )

    if persian_count > max(5, len(value) * 0.25):
        return value

    try:
        response = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": "fa",
                "dt": "t",
                "q": value[:4000],
            },
            headers=HEADERS,
            timeout=TRANSLATE_TIMEOUT,
        )

        response.raise_for_status()
        data = response.json()

        translated = "".join(
            part[0]
            for part in data[0]
            if part and part[0]
        )

        return clean_text(translated) or value

    except Exception as exc:
        log.warning("ترجمه ناموفق بود: %s", exc)
        return value


# =========================================================
# استخراج عکس از RSS
# =========================================================

def get_entry_image(entry):
    for key in ("media_content", "media_thumbnail"):
        items = entry.get(key, [])

        if isinstance(items, dict):
            items = [items]

        for item in items:
            if isinstance(item, dict) and item.get("url"):
                return item["url"]

    for item in entry.get("enclosures", []):
        if not isinstance(item, dict):
            continue

        image_url = item.get("href") or item.get("url")
        mime = item.get("type", "")

        if image_url and (
            mime.startswith("image/")
            or re.search(
                r"\.(jpg|jpeg|png|webp)(\?|$)",
                image_url,
                re.I,
            )
        ):
            return image_url

    parts = []

    if entry.get("summary"):
        parts.append(entry.get("summary"))

    for item in entry.get("content", []):
        if isinstance(item, dict):
            parts.append(item.get("value", ""))

    for part in parts:
        soup = BeautifulSoup(str(part), "html.parser")
        image = soup.find("img")

        if image:
            src = (
                image.get("src")
                or image.get("data-src")
                or image.get("data-original")
            )

            if src:
                return src

    return ""


# =========================================================
# استخراج عکس و توضیحات از صفحه مقاله
# =========================================================

def get_article_metadata(url):
    if not url:
        return "", ""

    response = get_page(url)

    if not response:
        return "", ""

    soup = BeautifulSoup(response.text, "html.parser")

    image_url = ""

    for key in (
        "og:image",
        "twitter:image",
        "twitter:image:src",
    ):
        tag = soup.find("meta", attrs={"property": key})

        if not tag:
            tag = soup.find("meta", attrs={"name": key})

        if tag and tag.get("content"):
            image_url = urljoin(url, tag["content"].strip())
            break

    description = ""

    for key in (
        "og:description",
        "description",
        "twitter:description",
    ):
        tag = soup.find("meta", attrs={"property": key})

        if not tag:
            tag = soup.find("meta", attrs={"name": key})

        if tag and tag.get("content"):
            description = clean_text(tag["content"])
            break

    if not description:
        article = soup.find("article")

        if article:
            paragraphs = [
                clean_text(p.get_text(" ", strip=True))
                for p in article.find_all("p")
            ]

            paragraphs = [
                p for p in paragraphs if len(p) > 35
            ]

            description = " ".join(paragraphs[:3])[:1200]

    return image_url, description


# =========================================================
# خواندن RSS و JSON Feed
# =========================================================

def parse_rss(source):
    name = source["name"]
    url = source["url"]

    response = get_page(url)

    if not response:
        log.warning("%s: فید قابل دریافت نبود.", name)
        return []

    try:
        parsed = feedparser.parse(response.content)

        if not parsed.entries:
            log.warning("%s: فید خبر ندارد.", name)
            return []

        results = []

        for entry in parsed.entries[:40]:
            title = clean_text(entry.get("title", ""))
            link = normalize_url(entry.get("link", ""))

            if not title or not link:
                continue

            summary = clean_text(
                entry.get("summary")
                or entry.get("description")
                or ""
            )

            if not is_football_news(title, summary):
                continue

            image = get_entry_image(entry)

            results.append({
                "source": name,
                "title": title,
                "summary": summary[:2500],
                "url": link,
                "image": image,
                "published": (
                    entry.get("published")
                    or entry.get("updated")
                    or ""
                ),
            })

        log.info(
            "%s: %d خبر فوتبال/فوتسال پیدا شد.",
            name,
            len(results),
        )

        return results

    except Exception as exc:
        log.exception("%s: خطای RSS: %s", name, exc)
        return []


# =========================================================
# خواندن خبر از صفحه سایت
# =========================================================

def parse_html(source):
    name = source["name"]
    base_url = source["url"]

    response = get_page(base_url)

    if not response:
        log.warning("%s: صفحه قابل دریافت نبود.", name)
        return []

    soup = BeautifulSoup(response.text, "html.parser")

    results = []
    seen = set()

    containers = soup.select(
        "article, .post, .news-item, .article, "
        ".item, .blog-post, .td_module_wrap"
    )

    if not containers:
        containers = [soup]

    for container in containers:
        if len(results) >= 35:
            break

        anchors = container.find_all("a", href=True)

        for anchor in anchors:
            href = anchor.get("href", "").strip()

            title = clean_text(
                anchor.get("title")
                or anchor.get_text(" ", strip=True)
            )

            if not href or len(title) < 12:
                continue

            link = normalize_url(urljoin(base_url, href))

            if not link or link in seen:
                continue

            if urlparse(link).netloc != urlparse(base_url).netloc:
                continue

            lower_link = link.lower()

            excluded_paths = (
                "/tag/",
                "/category/",
                "/author/",
                "/page/",
                "/wp-content/",
                "/feed/",
                "/login",
                "/register",
                "/contact",
                "/about",
            )

            if any(part in lower_link for part in excluded_paths):
                continue

            if not is_football_news(title):
                continue

            seen.add(link)

            image_url = ""

            parent = anchor

            for _ in range(4):
                if parent is None:
                    break

                if hasattr(parent, "find"):
                    img = parent.find("img")
                else:
                    img = None

                if img:
                    image_url = (
                        img.get("data-src")
                        or img.get("data-lazy-src")
                        or img.get("data-original")
                        or img.get("src")
                        or ""
                    )

                    if image_url:
                        image_url = urljoin(base_url, image_url)
                        break

                parent = parent.parent

            results.append({
                "source": name,
                "title": title,
                "summary": "",
                "url": link,
                "image": image_url,
                "published": "",
            })

            if len(results) >= 35:
                break

    log.info(
        "%s: %d خبر فوتبال/فوتسال پیدا شد.",
        name,
        len(results),
    )

    return results


# =========================================================
# جمع‌آوری همه منابع
# =========================================================

def collect_news():
    all_news = []

    for source in RSS_SOURCES:
        try:
            all_news.extend(parse_rss(source))
        except Exception as exc:
            log.exception(
                "خطا در RSS منبع %s: %s",
                source["name"],
                exc,
            )

        time.sleep(1)

    for source in HTML_SOURCES:
        try:
            all_news.extend(parse_html(source))
        except Exception as exc:
            log.exception(
                "خطا در HTML منبع %s: %s",
                source["name"],
                exc,
            )

        time.sleep(1)

    unique = {}

    for item in all_news:
        key = normalize_url(item.get("url", ""))

        if key and key not in unique:
            unique[key] = item

    result = list(unique.values())

    log.info("مجموع خبرهای یکتا: %d", len(result))

    return result


# =========================================================
# ساخت متن خبر
# =========================================================

def prepare_message(news):
    title = translate_to_persian(news.get("title", ""))

    summary = news.get("summary", "")

    if not summary:
        _, summary = get_article_metadata(
            news.get("url", "")
        )

    summary = translate_to_persian(summary)

    if not summary:
        summary = (
            "برای خواندن جزئیات کامل این خبر، "
            "لینک منبع اصلی را باز کنید."
        )

    source = clean_text(news.get("source", "منبع خبری"))
    link = news.get("url", "")

    # کپشن عکس تلگرام حداکثر 1024 کاراکتر است.
    # متن را کوتاه نگه می‌داریم تا ارسال عکس شکست نخورد.
    title = title[:250]
    summary = summary[:450]

    message = (
        "⚽ <b>Football Golran | اخبار فوتبال</b>\n\n"
        f"📰 <b>{html.escape(title)}</b>\n\n"
        f"{html.escape(summary)}\n\n"
        f"🌐 منبع: {html.escape(source)}\n"
        f'🔗 <a href="{html.escape(link, quote=True)}">'
        "مشاهده خبر اصلی</a>\n\n"
        "📢 <b>@FootballGolran</b>"
    )

    return message


# =========================================================
# ارسال پیام به تلگرام
# =========================================================

def telegram_send(method, data):
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"

    try:
        response = requests.post(
            url,
            data=data,
            timeout=35,
        )

        result = response.json()

        if response.status_code != 200 or not result.get("ok"):
            log.error(
                "خطای تلگرام در %s: %s",
                method,
                result,
            )
            return False

        return True

    except Exception as exc:
        log.error("ارسال به تلگرام ناموفق بود: %s", exc)
        return False


def send_news(news):
    message = prepare_message(news)

    image_url = news.get("image", "")

    if not image_url:
        image_url, _ = get_article_metadata(
            news.get("url", "")
        )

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

        log.warning(
            "ارسال عکس ناموفق بود؛ ارسال متن را امتحان می‌کنیم."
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


# =========================================================
# اجرای اصلی
# =========================================================

def main():
    if not TOKEN:
        raise RuntimeError(
            "توکن ربات پیدا نشد. "
            "Secret باید TELEGRAM_BOT_TOKEN باشد."
        )

    log.info("ربات Football Golran شروع شد.")

    history = load_history()

    log.info(
        "تعداد خبرهای ثبت‌شده در تاریخچه: %d",
        len(history),
    )

    news_list = collect_news()

    new_news = []

    for news in news_list:
        title = news.get("title", "")
        summary = news.get("summary", "")
        url = news.get("url", "")

        if not is_football_news(title, summary):
            continue

        identifier = news_id(url, title)

        if identifier in history:
            continue

        news["news_id"] = identifier
        new_news.append(news)

    log.info("تعداد خبرهای جدید: %d", len(new_news))

    # ابتدا خبرهای دارای تاریخ انتشار در اولویت باشند.
    new_news.sort(
        key=lambda item: bool(item.get("published")),
        reverse=True,
    )

    selected = new_news[:MAX_NEWS_PER_RUN]

    published_count = 0

    for news in selected:
        log.info(
            "در حال انتشار از %s: %s",
            news.get("source", ""),
            news.get("title", ""),
        )

        success = send_news(news)

        if success:
            history.add(news["news_id"])
            published_count += 1

            log.info("خبر با موفقیت منتشر شد.")
        else:
            log.error(
                "انتشار خبر ناموفق بود؛ "
                "در اجرای بعد دوباره بررسی می‌شود."
            )

        time.sleep(2)

    save_history(history)

    log.info(
        "پایان کار؛ تعداد خبرهای منتشرشده: %d",
        published_count,
    )


if __name__ == "__main__":
    main()
