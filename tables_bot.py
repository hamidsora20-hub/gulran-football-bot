
import os
import json
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import date, timedelta, datetime, timezone
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
import arabic_reshaper
from bidi.algorithm import get_display


# ==========================================
# تنظیمات اصلی
# ==========================================

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

API = "https://sportscore.com/api/v1"
STATE_FILE = "tables_published.json"

REQUEST_DELAY = 0.15
MAX_RETRIES = 3

IMAGE_WIDTH = 1400
BACKGROUND = (15, 25, 40)
HEADER_COLOR = (20, 90, 65)
TEXT_COLOR = (245, 245, 245)
ALT_COLOR = (25, 40, 55)


# ==========================================
# لیگ‌ها
# ==========================================

COMPETITIONS = {
    "english-premier-league": "لیگ برتر انگلیس",
    "spanish-la-liga": "لالیگا اسپانیا",
    "italian-serie-a": "سری آ ایتالیا",
    "bundesliga": "بوندسلیگا آلمان",
    "french-ligue-1": "لیگ یک فرانسه",
    "netherlands-eredivisie": "اردیویسه هلند",
    "portuguese-primeira-liga": "لیگ پرتغال",
    "belgian-pro-league": "لیگ بلژیک",
    "turkish-super-league": "سوپرلیگ ترکیه",
    "scottish-premiership": "لیگ اسکاتلند",
    "saudi-professional-league": "لیگ عربستان",
    "united-states-major-league-soccer": "لیگ آمریکا",
    "brazilian-serie-a": "سری آ برزیل",
    "argentina-primera-division": "لیگ آرژانتین",
    "j1-league": "لیگ ژاپن",
    "k-league-1": "لیگ کوریای جنوبی",
    "swiss-super-league": "لیگ سویس",
    "austrian-bundesliga": "لیگ اتریش",
    "greek-super-league": "لیگ یونان",
    "danish-superliga": "لیگ دانمارک",
    "uefa-champions-league": "لیگ قهرمانان اروپا",
    "uefa-europa-league": "لیگ اروپا",
    "uefa-europa-conference-league": "لیگ کنفرانس اروپا",
    "afc-champions-league-elite": "لیگ قهرمانان آسیا نخبگان",
    "afc-champions-league-two": "لیگ قهرمانان آسیا ۲"
}


# ==========================================
# ابزارهای عمومی
# ==========================================

def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def text_value(value):
    if value is None:
        return ""

    if isinstance(value, dict):
        return str(
            value.get("name")
            or value.get("title")
            or value.get("short_name")
            or ""
        )

    return str(value)


def first_value(data, keys, default=""):
    if not isinstance(data, dict):
        return default

    for key in keys:
        value = data.get(key)

        if value is not None and value != "":
            return value

    return default


def find_list(data, possible_keys):
    if isinstance(data, list):
        return data

    if not isinstance(data, dict):
        return []

    for key in possible_keys:
        value = data.get(key)

        if isinstance(value, list):
            return value

    for value in data.values():
        if isinstance(value, dict):
            result = find_list(value, possible_keys)

            if result:
                return result

    return []


def api(endpoint, params):
    query = urllib.parse.urlencode(params)
    return f"{API}/{endpoint}/?{query}"


# ==========================================
# ارتباط با SportScore
# ==========================================

def get_json(url):
    headers = {
        "User-Agent": "FootballGolran-TablesBot/2.0",
        "Accept": "application/json"
    }

    for attempt in range(MAX_RETRIES):
        try:
            request = urllib.request.Request(
                url,
                headers=headers
            )

            with urllib.request.urlopen(
                request,
                timeout=40
            ) as response:
                raw = response.read().decode("utf-8")

            time.sleep(REQUEST_DELAY)

            return json.loads(raw)

        except urllib.error.HTTPError as error:
            print("خطای HTTP:", error.code, url)

            if error.code == 429:
                wait = min(30 * (attempt + 1), 120)
                print(f"محدودیت درخواست؛ انتظار {wait} ثانیه")
                time.sleep(wait)
                continue

            return None

        except Exception as error:
            print("خطای دریافت اطلاعات:", error)

            if attempt < MAX_RETRIES - 1:
                time.sleep(5)

    return None


# ==========================================
# خواندن مسابقات
# ==========================================

def get_matches(data):
    if not isinstance(data, dict):
        return []

    matches = data.get("matches")

    if isinstance(matches, list):
        return matches

    for key in ("fixtures", "data", "results", "مسابقات"):
        value = data.get(key)

        if isinstance(value, list):
            return value

        if isinstance(value, dict):
            result = get_matches(value)

            if result:
                return result

    return []


def team_name(match, home=True):
    if home:
        keys = (
            "home",
            "home_team",
            "home_name",
            "home_team_name",
            "local_team",
            "host",
            "خانه",
            "تیم_خانه",
            "میزبان"
        )
    else:
        keys = (
            "away",
            "mear",
            "away_team",
            "away_name",
            "away_team_name",
            "visitor",
            "guest",
            "مهمان",
            "میهمان",
            "خارج از خانه",
            "تیم_مهمان"
        )

    return text_value(
        first_value(match, keys, "نامشخص")
    )


def get_match_date(match):
    value = first_value(
        match,
        ("time", "date", "datetime", "زمان")
    )

    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed.astimezone(timezone.utc).date()

    except Exception:
        return None


def is_finished(match):
    status = str(
        first_value(
            match,
            ("status", "status_text", "وضعیت"),
            ""
        )
    ).lower()

    finished_values = (
        "finished",
        "ft",
        "aet",
        "pen",
        "after extra time",
        "after penalties",
        "full time",
        "پایان یافته",
        "پایان",
        "تمام شده"
    )

    return any(value in status for value in finished_values)


def get_round(match):
    return text_value(
        first_value(
            match,
            (
                "round",
                "round_name",
                "week",
                "matchday",
                "round_number",
                "هفته",
                "دور"
            ),
            ""
        )
    )


def get_fixtures(slug):
    today = date.today()
    all_matches = {}

    for offset in range(-14, 8):
        match_date = today + timedelta(days=offset)

        url = api(
            "fixtures",
            {
                "sport": "football",
                "date": match_date.isoformat(),
                "competition": slug
            }
        )

        data = get_json(url)

        if not data:
            continue

        matches = get_matches(data)

        for match in matches:
            if not isinstance(match, dict):
                continue

            home = team_name(match, True)
            away = team_name(match, False)

            match_day = get_match_date(match) or match_date

            identity = (
                str(match.get("url", "")),
                match_day.isoformat(),
                home,
                away
            )

            all_matches[identity] = match

    return list(all_matches.values())


# ==========================================
# گروه‌بندی مسابقات
# ==========================================

def week_key(match):
    match_day = get_match_date(match)

    if not match_day:
        return None

    official_round = get_round(match)

    if official_round:
        return "round:" + official_round

    year, week, _ = match_day.isocalendar()

    return f"week:{year}-{week:02d}"


def completed_weeks(matches):
    groups = {}

    for match in matches:
        key = week_key(match)

        if not key:
            continue

        groups.setdefault(key, []).append(match)

    today = date.today()
    ready = []

    for key, games in groups.items():
        dates = [
            get_match_date(game)
            for game in games
            if get_match_date(game)
        ]

        if not dates:
            continue

        if key.startswith("week:"):
            last_day = max(dates)

            if last_day >= today:
                continue

        if all(is_finished(game) for game in games):
            ready.append((key, games))

    return ready


# ==========================================
# جدول رده‌بندی
# ==========================================

def get_standings(slug):
    url = api(
        "standings",
        {
            "sport": "football",
            "slug": slug
        }
    )

    data = get_json(url)

    if not data:
        return []

    return find_list(
        data,
        (
            "rows",
            "standings",
            "table",
            "teams",
            "data"
        )
    )


# ==========================================
# گلزنان و پاس‌گل‌ها
# ==========================================

def get_players(slug, stat):
    url = api(
        "topscorers",
        {
            "sport": "football",
            "slug": slug,
            "stat": stat
        }
    )

    data = get_json(url)

    if not data:
        return []

    return find_list(
        data,
        (
            "players",
            "topscorers",
            "top_scorers",
            "rows",
            "results",
            "data"
        )
    )


# ==========================================
# نمایش فارسی
# ==========================================

def rtl(value):
    value = str(value)

    try:
        return get_display(
            arabic_reshaper.reshape(value)
        )

    except Exception:
        return value


def load_font(size):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    ]

    for path in paths:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass

    return ImageFont.load_default()


def draw_text(draw, xy, value, font, fill=TEXT_COLOR):
    draw.text(
        xy,
        rtl(value),
        font=font,
        fill=fill,
        direction="rtl"
    )


# ==========================================
# ساخت تصویر جدول
# ==========================================

def make_image(title, competition, headers, rows):
    row_height = 75
    header_height = 120
    title_height = 130

    if not rows:
        rows = [["اطلاعات موجود نیست"]]

    height = (
        title_height
        + header_height
        + row_height * len(rows)
        + 50
    )

    image = Image.new(
        "RGB",
        (IMAGE_WIDTH, height),
        BACKGROUND
    )

    draw = ImageDraw.Draw(image)

    title_font = load_font(42)
    header_font = load_font(27)
    row_font = load_font(25)

    draw_text(
        draw,
        (IMAGE_WIDTH - 40, 30),
        "⚽ فوتبال گلران",
        title_font
    )

    draw_text(
        draw,
        (IMAGE_WIDTH - 40, 85),
        f"{competition} | {title}",
        header_font
    )

    y = title_height

    draw.rectangle(
        (0, y, IMAGE_WIDTH, y + header_height),
        fill=HEADER_COLOR
    )

    columns = len(headers)
    column_width = IMAGE_WIDTH // columns

    for index, header in enumerate(headers):
        x = (
            IMAGE_WIDTH
            - (index + 1) * column_width
            + 20
        )

        draw_text(
            draw,
            (x, y + 40),
            header,
            header_font
        )

    y += header_height

    for row_index, row in enumerate(rows):
        color = (
            ALT_COLOR
            if row_index % 2 == 0
            else BACKGROUND
        )

        draw.rectangle(
            (0, y, IMAGE_WIDTH, y + row_height),
            fill=color
        )

        for index, value in enumerate(row):
            x = (
                IMAGE_WIDTH
                - (index + 1) * column_width
                + 20
            )

            draw_text(
                draw,
                (x, y + 20),
                value,
                row_font
            )

        y += row_height

    output = BytesIO()

    image.save(output, format="PNG")
    output.seek(0)

    return output


# ==========================================
# آماده‌سازی جدول رده‌بندی
# ==========================================

def standings_rows(items):
    rows = []

    for index, item in enumerate(items[:20], 1):
        if not isinstance(item, dict):
            continue

        position = first_value(
            item,
            ("position", "rank", "place", "رتبه"),
            index
        )

        name = text_value(
            first_value(
                item,
                ("team", "name", "team_name", "club", "تیم"),
                "نامشخص"
            )
        )

        played = first_value(
            item,
            ("played", "matches", "mp", "بازی"),
            "-"
        )

        won = first_value(
            item,
            ("won", "wins", "w", "برد"),
            "-"
        )

        draw = first_value(
            item,
            ("draw", "draws", "d", "مساوی"),
            "-"
        )

        lost = first_value(
            item,
            ("lost", "losses", "l", "باخت"),
            "-"
        )

        points = first_value(
            item,
            ("points", "pts", "امتیاز"),
            "-"
        )

        rows.append([
            str(position),
            name,
            str(played),
            str(won),
            str(draw),
            str(lost),
            str(points)
        ])

    return rows


# ==========================================
# آماده‌سازی گلزنان و پاس‌گل‌ها
# ==========================================

def player_rows(items, stat):
    rows = []

    for index, item in enumerate(items[:20], 1):
        if not isinstance(item, dict):
            continue

        name = text_value(
            first_value(
                item,
                ("player", "name", "player_name", "بازیکن"),
                "نامشخص"
            )
        )

        team = text_value(
            first_value(
                item,
                ("team", "team_name", "club", "تیم"),
                "-"
            )
        )

        if stat == "goals":
            amount = first_value(
                item,
                ("goals", "goal", "total", "value", "گل"),
                "-"
            )
        else:
            amount = first_value(
                item,
                ("assists", "assist", "total", "value", "پاس_گل"),
                "-"
            )

        rows.append([
            str(index),
            name,
            team,
            str(amount)
        ])

    return rows


# ==========================================
# ارسال تصویر به تلگرام
# ==========================================

def send_photo(photo, caption):
    url = (
        f"https://api.telegram.org/"
        f"bot{TOKEN}/sendPhoto"
    )

    boundary = "----FootballGolranBoundary"

    body = bytearray()

    def add_field(name, value):
        body.extend(
            f"--{boundary}\r\n".encode()
        )

        body.extend(
            (
                f'Content-Disposition: form-data; '
                f'name="{name}"\r\n\r\n'
            ).encode()
        )

        body.extend(
            str(value).encode("utf-8")
        )

        body.extend(b"\r\n")

    add_field("chat_id", CHANNEL)
    add_field("caption", caption)

    body.extend(
        f"--{boundary}\r\n".encode()
    )

    body.extend(
        b'Content-Disposition: form-data; '
        b'name="photo"; filename="table.png"\r\n'
    )

    body.extend(
        b"Content-Type: image/png\r\n\r\n"
    )

    body.extend(photo.read())
    body.extend(b"\r\n")

    body.extend(
        f"--{boundary}--\r\n".encode()
    )

    request = urllib.request.Request(
        url,
        data=bytes(body),
        headers={
            "Content-Type":
            f"multipart/form-data; boundary={boundary}"
        }
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=60
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

        if result.get("ok"):
            print("تصویر با موفقیت منتشر شد.")
            return True

        print("خطای تلگرام:", result)
        return False

    except Exception as error:
        print("خطا در ارسال تلگرام:", error)
        return False


# ==========================================
# انتشار سه جدول
# ==========================================

def publish_week(slug, competition, week, state):
    standings = get_standings(slug)

    scorers = get_players(slug, "goals")

    assists = get_players(slug, "assists")

    jobs = [
        {
            "id": "standings",
            "title": "جدول رده‌بندی",
            "headers": [
                "رتبه",
                "تیم",
                "بازی",
                "برد",
                "مساوی",
                "باخت",
                "امتیاز"
            ],
            "rows": standings_rows(standings)
        },
        {
            "id": "scorers",
            "title": "برترین گلزنان",
            "headers": [
                "رتبه",
                "بازیکن",
                "تیم",
                "گل"
            ],
            "rows": player_rows(scorers, "goals")
        },
        {
            "id": "assists",
            "title": "برترین پاس‌گل‌ها",
            "headers": [
                "رتبه",
                "بازیکن",
                "تیم",
                "پاس‌گل"
            ],
            "rows": player_rows(assists, "assists")
        }
    ]

    for job in jobs:
        key = f"{slug}|{week}|{job['id']}"

        if state.get(key):
            print("قبلاً منتشر شده:", key)
            continue

        if not job["rows"]:
            print(
                "اطلاعات این بخش موجود نیست:",
                key
            )
            continue

        photo = make_image(
            job["title"],
            competition,
            job["headers"],
            job["rows"]
        )

        caption = (
            f"⚽ {competition}\n"
            f"📊 {job['title']}\n"
            f"📢 فوتبال گلران\n"
            f"منبع: https://sportscore.com"
        )

        if send_photo(photo, caption):
            state[key] = True
            save_state(state)

        time.sleep(2)


# ==========================================
# اجرای اصلی
# ==========================================

def main():
    print(
        "ربات جدول‌های فوتبال گلران شروع شد."
    )

    state = load_state()

    for slug, competition in COMPETITIONS.items():
        print("--------------------------------")
        print("بررسی:", competition)

        try:
            matches = get_fixtures(slug)

            print(
                "تعداد مسابقات دریافت‌شده:",
                len(matches)
            )

            if not matches:
                print(
                    "مسابقه‌ای دریافت نشد:",
                    competition
                )
                continue

            weeks = completed_weeks(matches)

            if not weeks:
                print(
                    "هنوز هفته تکمیل‌شده‌ای پیدا نشد."
                )
                continue

            for week, games in weeks:
                print(
                    "هفته تکمیل‌شده:",
                    week,
                    "| تعداد مسابقات:",
                    len(games)
                )

                publish_week(
                    slug,
                    competition,
                    week,
                    state
                )

        except Exception as error:
            print(
                "خطا در لیگ:",
                competition,
                error
            )

    save_state(state)

    print("--------------------------------")
    print(
        "بررسی همه رقابت‌ها پایان یافت."
    )


if __name__ == "__main__":
    main()
