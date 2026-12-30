
import os
import json
import re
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

SOURCES = [
    {
        "name": "باختر",
        "url": "https://www.bakhtarnews.af/dr/rss/category/sport-fa"
    },
    {
        "name": "سرپوش فوتبال",
        "url": "https://www.sarpoosh.com/rss/football.xml"
    },
    {
        "name": "سرپوش فوتسال",
        "url": "https://www.sarpoosh.com/rss/futsal.xml"
    }
]

FOOTBALL_WORDS = [
    "فوتبال", "فوتسالی", "فوتسال", "لیگ قهرمانان",
    "جام جهانی", "لیگ برتر", "بازیکن", "مربی",
    "تیم ملی", "گل", "دروازه بان", "باشگاه",
    "football", "futsal", "soccer"
]

EXCLUDE_WORDS = [
    "والیبال", "بسکتبال", "کریکت", "کشتی",
    "بوکس", "تکواندو", "تنیس"
]


def load_state():
    if not os.path.exists(STATE_FILE):
        return {"published": [], "last_slot": ""}

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, list):
            return {"published": data, "last_slot": ""}

        if isinstance(data, dict):
            data.setdefault("published", [])
            data.setdefault("last_slot", "")
            return data

    except Exception as error:
        print("خطا در خواندن فایل وضعیت:", error)

    return {"published": [], "last_slot": ""}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def clean_text(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def get_tag(element, name):
    for child in element:
        if child.tag.split("}")[-1].lower() == name.lower():
            return "".join(child.itertext()) or ""
    return ""


def get_link(element):
    for child in element:
        if child.tag.split("}")[-1].lower() == "link":
            href = child.attrib.get("href")
            if href:
                return href
            return child.text or ""
    return ""


def is_football(title, description):
    text = (title + " " + description).lower()

    if any(word in text for word in EXCLUDE_WORDS):
        return False

    return any(word in text for word in FOOTBALL_WORDS)


def make_id(title, link):
    value = (
        title.strip().lower() + "|" + link.strip()
    ).encode("utf-8")

    return hashlib.sha256(value).hexdigest()


def read_feed(source):
    request = urllib.request.Request(
        source["url"],
        headers={
            "User-Agent": "Mozilla/5.0 GulranFootballBot"
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        content = response.read()

    root = ET.fromstring(content)
    articles = []

    for element in root.iter():
        tag = element.tag.split("}")[-1].lower()

        if tag not in ("item", "entry"):
            continue

        title = clean_text(get_tag(element, "title"))
        link = get_link(element)

        description = clean_text(
            get_tag(element, "description")
            or get_tag(element, "summary")
            or get_tag(element, "content")
        )

        if not title or not link:
            continue

        if not is_football(title, description):
            continue

        articles.append({
            "title": title,
            "link": link,
            "description": description,
            "source": source["name"]
        })

    return articles


def send_message(article):
    title = html.escape(article["title"])
    source = html.escape(article["source"])
    link = html.escape(article["link"], quote=True)

    message = (
        f"⚽ <b>{title}</b>\n\n"
        f"📰 منبع: <a href=\"{link}\">{source}</a>\n\n"
        f"📢 فوتبال گلران"
    )

    data = json.dumps({
        "chat_id": CHANNEL,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }).encode("utf-8")

    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data=data,
        headers={
            "Content-Type": "application/json"
        }
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(
            response.read().decode("utf-8")
        )

    if not result.get("ok"):
        raise Exception(
            "Telegram ارسال پیام را تأیید نکرد."
        )

    print(
        "خبر با موفقیت منتشر شد:",
        article["title"]
    )


def main():
    now = datetime.now(TZ)

    print("زمان افغانستان:", now.strftime("%Y-%m-%d %H:%M:%S"))

    # زمان انتشار: 07:00 صبح تا قبل از 03:00 بامداد
    elapsed = now.hour * 60 + now.minute - 420

    if elapsed < 0:
        print("هنوز ساعت انتشار شروع نشده است.")
        return

    if elapsed >= 1200:
        print("زمان انتشار امروز تمام شده است.")
        return

    # هر 25 دقیقه یک نوبت
    slot_number = elapsed // 25
    slot_id = (
        now.strftime("%Y-%m-%d")
        + "-"
        + str(slot_number)
    )

    state = load_state()

    if state.get("last_slot") == slot_id:
        print("این نوبت قبلاً خبر منتشر کرده است.")
        return

    published = set(state.get("published", []))
    candidates = []

    # دریافت خبرها از تمام منابع
    for source in SOURCES:
        try:
            articles = read_feed(source)

            print(
                source["name"],
                "خبرهای فوتبالی:",
                len(articles)
            )

            candidates.extend(articles)

        except Exception as error:
            print(
                "خطا در منبع",
                source["name"],
                ":",
                error
            )

    # انتشار فقط یک خبر تازه در هر نوبت
    for article in candidates:
        article_id = make_id(
            article["title"],
            article["link"]
        )

        if article_id in published:
            continue

        try:
            send_message(article)

            state["published"].append(article_id)
            state["published"] = state["published"][-5000:]

            state["last_slot"] = slot_id

            save_state(state)

            print("نوبت انتشار با موفقیت تکمیل شد.")
            return

        except Exception as error:
            print("خطا در ارسال خبر:", error)
            raise

    print("خبر تازه و تکرارنشده پیدا نشد.")


if __name__ == "__main__":
    main()
