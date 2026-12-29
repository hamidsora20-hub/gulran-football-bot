
import os
import re
import json
import hashlib
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from html import unescape
from datetime import datetime
from zoneinfo import ZoneInfo

# تنظیمات اصلی
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"
TZ = ZoneInfo("Asia/Kabul")

STATE_FILE = "published.json"
MAX_NEWS = 5

# منابع خبری فارسی
RSS_SOURCES = [
    {
        "name": "خبرگزاری باختر",
        "url": "https://www.bakhtarnews.af/dr/rss/category/sport-fa"
    },
    {
        "name": "خبرآنلاین",
        "url": "https://www.khabaronline.ir/RSS/Service/sport"
    }
]

# کلمات مربوط به فوتبال
FOOTBALL_KEYWORDS = [
    "فوتبال", "فوتسال", "لیگ", "جام", "تیم ملی",
    "بازیکن", "مربی", "قهرمان", "مسابقه", "دیدار",
    "باشگاه", "گل", "مهاجم", "دروازه بان",
    "پرسپولیس", "استقلال", "رئال مادرید",
    "بارسلونا", "منچستریونایتد", "منچسترسیتی",
    "لیورپول", "بایرن", "یوونتوس", "افغانستان"
]


def load_published():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_published(items):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(
            list(items)[-1000:],
            f,
            ensure_ascii=False,
            indent=2
        )


def clean_text(value):
    value = unescape(value or "")
    value = re.sub(r"<[^>]*>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def local_name(tag):
    return tag.split("}")[-1].lower()


def get_child_text(element, names):
    for child in element:
        if local_name(child.tag) in names:
            text = "".join(child.itertext()).strip()

            if text:
                return text

            href = child.attrib.get("href")
            if href:
                return href

    return ""


def get_link(element):
    for child in element:
        if local_name(child.tag) == "link":
            href = child.attrib.get("href")
            if href:
                return href

            if child.text:
                return child.text.strip()

    return ""


def is_football(title, description):
    text = (title + " " + description).lower()
    return any(word.lower() in text for word in FOOTBALL_KEYWORDS)


def get_feed(url):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 FootballGolranBot"
        }
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        data = response.read()

    root = ET.fromstring(data)
    articles = []

    for element in root.iter():
        tag = local_name(element.tag)

        if tag not in ("item", "entry"):
            continue

        title = clean_text(
            get_child_text(element, {"title"})
        )

        description = clean_text(
            get_child_text(
                element,
                {"description", "summary", "encoded", "content"}
            )
        )

        link = get_link(element)

        if title and link:
            articles.append({
                "title": title,
                "description": description,
                "link": link
            })

    return articles


def send_message(message):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    payload = {
        "chat_id": CHANNEL,
        "text": message,
        "disable_web_page_preview": False
    }

    data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read())

    if not result.get("ok"):
        raise RuntimeError("Telegram message failed")

    return result


def format_news(article, source, now):
    title = article["title"][:250]
    description = article["description"][:350]

    message = (
        "⚽ فوتبال گلران 🇦🇫\n\n"
        f"📰 {title}\n\n"
    )

    if description:
        message += f"{description}\n\n"

    message += (
        f"📌 منبع: {source}\n"
        f"🔗 لینک خبر:\n{article['link']}\n\n"
        f"📅 {now:%Y-%m-%d}\n"
        f"🕒 ساعت افغانستان: {now:%H:%M}\n\n"
        "#فوتبال #فوتبال_گلران"
    )

    return message


def main():
    now = datetime.now(TZ)
    published = load_published()

    print("شروع دریافت اخبار فوتبال...")
    total_found = 0
    sent = 0

    for source in RSS_SOURCES:
        if sent >= MAX_NEWS:
            break

        print("بررسی منبع:", source["name"])

        try:
            articles = get_feed(source["url"])
            print("تعداد خبرهای دریافتی:", len(articles))

        except Exception as error:
            print("خطا در منبع:", source["name"], str(error))
            continue

        for article in articles:
            if sent >= MAX_NEWS:
                break

            if not is_football(
                article["title"],
                article["description"]
            ):
                continue

            total_found += 1

            news_id = hashlib.sha256(
                article["link"].encode("utf-8")
            ).hexdigest()

            if news_id in published:
                continue

            message = format_news(
                article,
                source["name"],
                now
            )

            try:
                send_message(message)
                published.add(news_id)
                save_published(published)

                sent += 1
                print("خبر منتشر شد:", article["title"])

            except Exception as error:
                print("خطا در ارسال تلگرام:", str(error))

    print("----------------------")
    print("خبرهای فوتبالی پیدا شده:", total_found)
    print("خبرهای جدید منتشر شده:", sent)

    if sent == 0:
        print("خبر جدیدی برای انتشار پیدا نشد.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("خطای اصلی ربات:", str(error))
        raise
