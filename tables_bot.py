
import os
import json
import urllib.request
import urllib.parse
from datetime import date, timedelta
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
import arabic_reshaper
from bidi.algorithm import get_display

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"
API = "https://sportscore.com/api/v1"
STATE_FILE = "tables_published.json"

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
    "afc-champions-league-two": "لیگ قهرمانان آسیا ۲",
}

def get_json(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))

def api(endpoint, params):
    url = API + endpoint + "?" + urllib.parse.urlencode(params)
    return get_json(url)

def find_lists(obj):
    """پیدا کردن فهرست‌های داخل پاسخ API."""
    found = []
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj):
            found.append(obj)
        for item in obj:
            found.extend(find_lists(item))
    elif isinstance(obj, dict):
        for value in obj.values():
            found.extend(find_lists(value))
    return found

def get_value(row, names, default=""):
    for name in names:
        value = row.get(name)
        if value is not None and value != "":
            return value
    return default

def get_matches(data):
    keys = ("fixtures", "matches", "data", "results", "مسابقات")
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                result = get_matches(value)
                if result:
                    return result
    return []

def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def get_round(match):
    return str(get_value(
        match,
        ["round", "round_name", "week", "هفته", "دور"],
        ""
    )).strip()

def is_finished(match):
    status = str(get_value(
        match,
        ["status", "status_text", "state"],
        ""
    )).lower().strip()

    finished = [
        "finished", "ft", "aet", "pen",
        "after extra time", "after penalties",
        "پایان یافته", "پایان"
    ]
    return status in finished or status.startswith("finished")

def get_fixtures(slug):
    matches = []
    today = date.today()

    # بررسی ۱۰ روز گذشته تا ۱۰ روز آینده
    for offset in range(-10, 11):
        day = today + timedelta(days=offset)
        try:
            data = api("/fixtures/", {
                "sport": "football",
                "date": day.isoformat(),
                "competition": slug
            })
            matches.extend(get_matches(data))
        except Exception as e:
            print("خطای دریافت مسابقات:", slug, day, e)

    # حذف مسابقات تکراری
    unique = {}
    for match in matches:
        if not isinstance(match, dict):
            continue

        round_name = get_round(match)
        if not round_name:
            continue

        home = str(get_value(match, ["home", "home_team"], ""))
        away = str(get_value(match, ["away", "away_team"], ""))
        match_time = str(get_value(match, ["time", "date", "datetime"], ""))

        key = (round_name, home, away, match_time)
        unique[key] = match

    return list(unique.values())

def get_standings(slug):
    data = api("/standings/", {
        "sport": "football",
        "slug": slug
    })

    tables = data.get("tables", []) if isinstance(data, dict) else []
    rows = []

    for table in tables:
        if isinstance(table, dict):
            rows.extend(table.get("rows", []))

    return rows

def get_players(slug, stat):
    data = api("/topscorers/", {
        "sport": "football",
        "slug": slug,
        "stat": stat
    })

    candidates = find_lists(data)

    for rows in candidates:
        if any(
            get_value(r, ["player", "name", "بازیکن"])
            for r in rows
        ):
            return rows

    return []

def persian(text):
    text = str(text)
    try:
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text

def load_font(size):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "DejaVuSans.ttf"
    ]
    for path in paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def make_image(title, competition, headers, rows):
    width = 1400
    row_height = 72
    header_height = 115
    title_height = 190
    height = title_height + header_height + max(len(rows), 1) * row_height + 100

    image = Image.new("RGB", (width, height), "#101827")
    draw = ImageDraw.Draw(image)

    title_font = load_font(48)
    header_font = load_font(27)
    row_font = load_font(25)
    small_font = load_font(22)

    draw.rounded_rectangle(
        (25, 25, width - 25, height - 25),
        radius=28,
        outline="#D6A84B",
        width=4
    )

    draw.text(
        (width // 2, 65),
        persian("فوتبال گلران"),
        font=title_font,
        fill="#F2C66D",
        anchor="mm"
    )

    draw.text(
        (width // 2, 130),
        persian(competition),
        font=header_font,
        fill="white",
        anchor="mm"
    )

    draw.text(
        (width // 2, 190),
        persian(title),
        font=header_font,
        fill="#F2C66D",
        anchor="mm"
    )

    top = title_height
    draw.rounded_rectangle(
        (45, top, width - 45, top + header_height),
        radius=15,
        fill="#26364D"
    )

    columns = len(headers)
    col_width = (width - 100) // columns

    for i, heading in enumerate(headers):
        x = width - 65 - i * col_width
        draw.text(
            (x, top + 55),
            persian(heading),
            font=header_font,
            fill="#F2C66D",
            anchor="rm"
        )

    y = top + header_height

    for index, row in enumerate(rows):
        if index % 2 == 0:
            draw.rectangle(
                (45, y, width - 45, y + row_height),
                fill="#1B293B"
            )

        for i, value in enumerate(row):
            x = width - 65 - i * col_width
            draw.text(
                (x, y + 36),
                persian(value),
                font=row_font,
                fill="white",
                anchor="rm"
            )

        y += row_height

    draw.text(
        (width // 2, height - 55),
        persian("Powered by SportScore"),
        font=small_font,
        fill="#D6A84B",
        anchor="mm"
    )

    output = BytesIO()
    image.save(output, format="PNG")
    output.seek(0)
    return output

def send_photo(photo, caption):
    boundary = "----FootballGolranBoundary"
    body = BytesIO()

    def add(value):
        body.write(value.encode("utf-8"))

    add(f"--{boundary}\r\n")
    add('Content-Disposition: form-data; name="chat_id"\r\n\r\n')
    add(CHANNEL + "\r\n")

    add(f"--{boundary}\r\n")
    add('Content-Disposition: form-data; name="caption"\r\n\r\n')
    add(caption + "\r\n")

    add(f"--{boundary}\r\n")
    add('Content-Disposition: form-data; name="photo"; filename="table.png"\r\n')
    add("Content-Type: image/png\r\n\r\n")
    body.write(photo.getvalue())
    add("\r\n")
    add(f"--{boundary}--\r\n")

    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
        data=body.getvalue(),
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}"
        }
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.loads(response.read().decode("utf-8"))

    if not result.get("ok"):
        raise RuntimeError(str(result))

def standings_rows(rows):
    result = []
    for r in rows:
        result.append([
            get_value(r, ["pos", "rank", "رتبه"], "-"),
            get_value(r, ["team", "name", "تیم"], "-"),
            get_value(r, ["p", "played", "بازی"], "-"),
            get_value(r, ["w", "wins", "برد"], "-"),
            get_value(r, ["d", "draws", "مساوی"], "-"),
            get_value(r, ["l", "losses", "باخت"], "-"),
            get_value(r, ["gf", "goals_for"], "-"),
            get_value(r, ["ga", "goals_against"], "-"),
            get_value(r, ["gd", "goal_difference"], "-"),
            get_value(r, ["pts", "points", "امتیاز"], "-")
        ])
    return result

def player_rows(rows, stat):
    result = []

    for r in rows:
        player = get_value(r, ["player", "name", "player_name", "بازیکن"])
        if not player:
            continue

        if stat == "goals":
            number = get_value(r, ["goals", "گل‌ها", "گل"], "-")
        else:
            number = get_value(
                r,
                ["assists", "پاس گل‌ها", "پاس‌گل‌ها", "پاس گل"],
                "-"
            )

        result.append([
            get_value(r, ["rank", "pos", "رتبه"], "-"),
            player,
            get_value(r, ["team", "team_name", "تیم"], "-"),
            number,
            get_value(r, ["matches", "games", "تعداد بازی‌ها"], "-")
        ])

    return result

def main():
    state = load_state()

    for slug, competition_name in COMPETITIONS.items():
        print("بررسی:", competition_name)

        try:
            fixtures = get_fixtures(slug)
            rounds = {}

            for match in fixtures:
                round_name = get_round(match)
                if round_name:
                    rounds.setdefault(round_name, []).append(match)

            for round_name, matches in rounds.items():
                # تنها وقتی تمام مسابقات برگشتی آن دور تمام شده باشند
                if not matches or not all(is_finished(m) for m in matches):
                    continue

                season = str(date.today().year)
                base_key = f"{season}|{slug}|{round_name}"

                try:
                    standings = get_standings(slug)
                    scorers = get_players(slug, "goals")
                    assists = get_players(slug, "assists")
                except Exception as e:
                    print("خطای دریافت آمار:", competition_name, e)
                    continue

                jobs = [
                    (
                        "standings",
                        "جدول رده‌بندی",
                        ["رتبه", "تیم", "بازی", "برد", "مساوی",
                         "باخت", "گل زده", "گل خورده", "تفاضل", "امتیاز"],
                        standings_rows(standings)
                    ),
                    (
                        "scorers",
                        "برترین گلزنان",
                        ["رتبه", "بازیکن", "تیم", "گل", "بازی"],
                        player_rows(scorers, "goals")
                    ),
                    (
                        "assists",
                        "برترین پاس‌گل‌ها",
                        ["رتبه", "بازیکن", "تیم", "پاس‌گل", "بازی"],
                        player_rows(assists, "assists")
                    )
                ]

                for job_id, title, headers, rows in jobs:
                    key = f"{base_key}|{job_id}"

                    if state.get(key) == "sent":
                        continue

                    if not rows:
                        print("آمار موجود نیست:", title, competition_name)
                        continue

                    image = make_image(
                        title + " - " + round_name,
                        competition_name,
                        headers,
                        rows
                    )

                    caption = (
                        f"⚽ {competition_name}\n"
                        f"📊 {title}\n"
                        f"🔢 دور: {round_name}\n"
                        f"کانال فوتبال گلران"
                    )

                    send_photo(image, caption)

                    state[key] = "sent"
                    save_state(state)
                    print("منتشر شد:", competition_name, title)

        except Exception as e:
            print("خطا در رقابت:", competition_name, e)

    save_state(state)
    print("بررسی همه رقابت‌ها پایان یافت.")

if __name__ == "__main__":
    main()
