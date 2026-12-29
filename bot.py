
import os
import re
import json
import html
import hashlib
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from zoneinfo import ZoneInfo

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"
TZ = ZoneInfo("Asia/Kabul")

STATE_FILE = "published.json"
MAX_NEWS = 8

# فیدهای تأییدشده
SOURCES = [
    {
        "name": "باختر",
        "url": "https://www.bakhtarnews.af/dr/rss/category/sport-fa",
        "filter": True
    },
    {
        "name": "سرپوش فوتبال",
        "url": "https://www.sarpoosh.com/rss/football.xml",
        "filter": False
    },
    {
        "name": "سرپوش فوتسال",
        "url": "https://www.sarpoosh.com/rss/futsal.xml",
        "filter": False
    }
]

KEYWORDS = [
    "فوتبال", "فوتسال", "لیگ فوتبال", "تیم ملی فوتبال",
    "بازیکن فوتبال", "مربی فوتبال", "جام فوتبال",
    "باشگاه فوتبال", "دروازه بان", "مهاجم",
    "football", "futsal", "soccer"
]

EXCLUDE = [
    "کریکت", "کرکت", "والیبال", "بسکتبال",
    "تکواندو", "کشتی", "بوکس", "شنا",
    "وزنه برداری", "بدنسازی", "اسکی",
    "cricket", "volleyball", "basketball"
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
            list(items)[-3000:],
            f,
            ensure_ascii=False,
            indent=2
        )


def clean_text(value):
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]*>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def tag_name(tag):
    return tag.split("}")[-1].lower()


def child_text(element, names):
    for child in element:
        if tag_name(child.tag) in names:
            return "".join(child.itertext()).strip()
    return ""


def get_link(element):
    for child in element:
        if tag_name(child.tag) == "link":
            href = child.attrib.get("href")
            if href:
                return href
            if child.text:
                return child.text.strip()
    return ""


def fetch_news(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 FootballGolran"}
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        data = response.read()

    root = ET.fromstring(data)
    articles = []

    for item in root.iter():
        if tag_name(item.tag) not in ("item", "entry"):
            continue

        title = clean_text(child_text(item, {"title"}))
        description = clean_text(
            child_text(
                item,
                {"description", "summary", "encoded", "content"}
            )
        )
        link = get_link(item)

        if title and link.startswith("http"):
            articles.append({
                "title": title,
                "description": description,
                "link": link
            })

    return articles


def is_football(article):
    text = (
        article["title"] + " " + article["description"]
    ).lower()

    if any(word in text for word in EXCLUDE):
        return False

    return any(word in text for word in KEYWORDS)


def news_id(title):
    # یک شناسهٔ مشترک برای تشخیص خبر تکراری در تمام منابع
    normalized = title.lower()
    normalized = re.sub(r"[^\w\s]", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()

    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()


def send_message(article, source, now):
    title = html.escape(article["title"][:250])
    description = html.escape(article["description"][:350])

    source_link = html.escape(
        article["link"],
        quote=True
    )

    message = (
        "⚽ <b>فوتبال گلران 🇦🇫</b>\n\n"
        f"📰 <b>{title}</b>\n\n"
    )

    if description:
        message += description + "\n\n"

    message += (
        f'🔗 منبع: <a href="{source_link}">{source}</a>\n\n'
        f"📅 {now:%Y-%m-%d}\n"
        f"🕒 ساعت افغانستان: {now:%H:%M}\n\n"
        "#فوتبال #فوتسال"
    )

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    payload = {
        "chat_id": CHANNEL,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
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
        raise RuntimeError(str(result))


def main():
    now = datetime.now(TZ)
    published = load_published()

    sent = 0
    found = 0

    print("شروع ربات فوتبال گلران")

    for source in SOURCES:
        if sent >= MAX_NEWS:
            break

        print("بررسی:", source["name"])

        try:
            articles = fetch_news(source["url"])
            print("خبرهای دریافتی:", len(articles))

        except Exception as error:
            print("خطای منبع:", source["name"], str(error))
            continue

        for article in articles:
            if sent >= MAX_NEWS:
                break

            if source["filter"] and not is_football(article):
                continue

            if not source["filter"] and not is_football(article):
                continue

            found += 1
            identifier = news_id(article["title"])

            if identifier in published:
                print("خبر تکراری:", article["title"])
                continue

            try:
                send_message(article, source["name"], now)

                published.add(identifier)
                save_published(published)

                sent += 1
                print("منتشر شد:", article["title"])

            except Exception as error:
                print("خطای ارسال:", str(error))

    print("---------------------")
    print("خبرهای فوتبالی:", found)
    print("خبرهای منتشرشده:", sent)
    print("پایان اجرا")


if __name__ == "__main__":
    main()
