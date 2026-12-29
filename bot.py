
import os
import json
import re
import hashlib
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from zoneinfo import ZoneInfo

# تنظیمات
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"
TZ = ZoneInfo("Asia/Kabul")

RSS_URL = "https://www.varzesh3.com/rss/all"
STATE_FILE = "published.json"
MAX_NEWS = 5


# خواندن خبرهای منتشرشده
def load_published():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            return set(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


# ذخیره خبرهای منتشرشده
def save_published(items):
    with open(STATE_FILE, "w", encoding="utf-8") as file:
        json.dump(
            list(items)[-1000:],
            file,
            ensure_ascii=False,
            indent=2
        )


# پاک‌سازی متن
def clean_text(value):
    value = value or ""
    value = re.sub(r"<[^>]+>", "", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


# دریافت اخبار ورزش سه
def get_news():
    request = urllib.request.Request(
        RSS_URL,
        headers={"User-Agent": "Mozilla/5.0 FootballGolranBot"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read()

    root = ET.fromstring(data)
    news = []

    for item in root.findall(".//item"):
        title = clean_text(item.findtext("title"))
        link = clean_text(item.findtext("link"))
        description = clean_text(item.findtext("description"))

        if title and link:
            news.append({
                "title": title,
                "link": link,
                "description": description
            })

    return news


# ارسال پیام تلگرام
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
        raise RuntimeError(result)

    return result


# ساخت پیام خبر
def format_news(item, now):
    description = item["description"][:500]

    return (
        "⚽ فوتبال گلران\n\n"
        f"📰 {item['title']}\n\n"
        f"{description}\n\n"
        "🔗 منبع: ورزش سه\n"
        f"{item['link']}\n\n"
        f"📅 {now:%Y-%m-%d}\n"
        f"🕒 ساعت افغانستان: {now:%H:%M}\n\n"
        "🇦🇫 اخبار فوتبال به فارسی افغانستانی"
    )


# اجرای ربات
def main():
    now = datetime.now(TZ)

    if not 8 <= now.hour < 24:
        print("زمان انتشار نیست.")
        return

    print("شروع دریافت اخبار فوتبال...")

    published = load_published()
    news = get_news()

    sent = 0

    for item in news:
        if sent >= MAX_NEWS:
            break

        news_id = hashlib.sha256(
            item["link"].encode("utf-8")
        ).hexdigest()

        if news_id in published:
            continue

        message = format_news(item, now)

        send_message(message)

        published.add(news_id)
        save_published(published)

        sent += 1
        print("خبر منتشر شد:", item["title"])

    print("تعداد خبرهای جدید:", sent)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("خطای ربات:", str(error))
        raise
