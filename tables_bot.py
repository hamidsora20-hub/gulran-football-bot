import os
import json
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import date, timedelta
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

REQUEST_DELAY = 1.5
MAX_RETRIES = 3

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


# ==========================================
# درخواست امن از API
# ==========================================

def get_json(url):

    for attempt in range(MAX_RETRIES):

        try:
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "FootballGolran-TablesBot/1.0",
                    "Accept": "application/json"
                }
            )

            with urllib.request.urlopen(
                request,
                timeout=40
            ) as response:

                result = json.loads(
                    response.read().decode("utf-8")
                )

            time.sleep(REQUEST_DELAY)

            return result

        except urllib.error.HTTPError as e:

            if e.code == 429:

                retry_after = e.headers.get("Retry-After")

                try:
                    wait = int(retry_after)
                except (TypeError, ValueError):
                    wait = 60 * (attempt + 1)

                wait = min(max(wait, 30), 180)

                print(
                    f"محدودیت API؛ انتظار {wait} ثانیه"
                )

                if attempt < MAX_RETRIES - 1:
                    time.sleep(wait)
                    continue

                print("تلاش مجدد تمام شد.")
                return None

            print("خطای HTTP:", e.code)
            return None

        except Exception as e:

            print("خطای اتصال API:", e)

            if attempt < MAX_RETRIES - 1:
                time.sleep(10 * (attempt + 1))

    return None


def api(endpoint, params):

    url = (
        API
        + endpoint
        + "?"
        + urllib.parse.urlencode(params)
    )

    return get_json(url)


# ==========================================
# ابزارهای خواندن اطلاعات
# ==========================================

def get_value(row, names, default=""):

    if not isinstance(row, dict):
        return default

    for name in names:

        value = row.get(name)

        if value is not None and value != "":
            return value

    return default


def team_name(value):

    if isinstance(value, dict):

        return str(
            get_value(
                value,
                ["name", "title", "short_name"],
                "-"
            )
        )

    return str(value) if value else "-"


def get_matches(data):

    if isinstance(data, list):
        return data

    if not isinstance(data, dict):
        return []

    keys = [
        "fixtures",
        "matches",
        "data",
        "results",
        "مسابقات"
    ]

    for key in keys:

        value = data.get(key)

        if isinstance(value, list):
            return value

        if isinstance(value, dict):

            result = get_matches(value)

            if result:
                return result

    return []


def get_round(match):

    return str(
        get_value(
            match,
            [
                "round",
                "round_name",
                "week",
                "matchday",
                "round_number",
                "هفته",
                "دور"
            ],
            ""
        )
    ).strip()


def is_finished(match):

    status = str(
        get_value(
            match,
            ["status", "status_text", "state"],
            ""
        )
    ).lower().strip()

    finished_statuses = [
        "finished",
        "ft",
        "aet",
        "pen",
        "after extra time",
        "after penalties",
        "full time",
        "پایان یافته",
        "پایان"
    ]

    return (
        status in finished_statuses
        or status.startswith("finished")
    )


# ==========================================
# ذخیره وضعیت انتشار
# ==========================================

def load_state():

    try:

        with open(
            STATE_FILE,
            "r",
            encoding="utf-8"
        ) as file:

            return json.load(file)

    except Exception:
        return {}


def save_state(state):

    temporary = STATE_FILE + ".tmp"

    with open(
        temporary,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            state,
            file,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temporary, STATE_FILE)


# ==========================================
# دریافت مسابقات هر لیگ
# ==========================================

def get_fixtures(slug):

    matches = []

    today = date.today()

    # بررسی سه روز گذشته تا هفت روز آینده
    for offset in range(-3, 8):

        day = today + timedelta(days=offset)

        try:

            data = api(
                "/fixtures/",
                {
                    "sport": "football",
                    "date": day.isoformat(),
                    "competition": slug
                }
            )

            if data is None:
                continue

            matches.extend(get_matches(data))

        except Exception as e:

            print(
                "خطای دریافت مسابقات:",
                slug,
                day,
                e
            )

    unique = {}

    for match in matches:

        if not isinstance(match, dict):
            continue

        round_name = get_round(match)

        if not round_name:
            continue

        home = team_name(
            get_value(
                match,
                ["home", "home_team"],
                "-"
            )
        )

        away = team_name(
            get_value(
                match,
                ["away", "away_team"],
                "-"
            )
        )

        match_time = str(
            get_value(
                match,
                ["time", "date", "datetime"],
                ""
            )
        )

        key = (
            round_name,
            home,
            away,
            match_time
        )

        unique[key] = match

    return list(unique.values())


# ==========================================
# دریافت جدول رده‌بندی
# ==========================================

def get_standings(slug):

    data = api(
        "/standings/",
        {
            "sport": "football",
            "slug": slug
        }
    )

    if not isinstance(data, dict):
        return []

    tables = data.get("tables", [])

    rows = []

    for table in tables:

        if isinstance(table, dict):

            table_rows = table.get("rows", [])

            if isinstance(table_rows, list):
                rows.extend(table_rows)

    return rows


# ==========================================
# دریافت گلزنان و پاس گل
# ==========================================

def find_lists(obj):

    found = []

    if isinstance(obj, list):

        if obj and all(
            isinstance(x, dict) for x in obj
        ):
            found.append(obj)

        for item in obj:
            found.extend(find_lists(item))

    elif isinstance(obj, dict):

        for value in obj.values():
            found.extend(find_lists(value))

    return found


def get_players(slug, stat):

    data = api(
        "/topscorers/",
        {
            "sport": "football",
            "slug": slug,
            "stat": stat
        }
    )

    if data is None:
        return []

    candidates = find_lists(data)

    for rows in candidates:

        if any(
            get_value(
                row,
                ["player", "name", "player_name"]
            )
            for row in rows
        ):
            return rows

    return []


# ==========================================
# فارسی‌سازی متن
# ==========================================

def persian(text):

    text = str(text)

    try:

        return get_display(
            arabic_reshaper.reshape(text)
        )

    except Exception:

        return text


def load_font(size):

    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "DejaVuSans.ttf"
    ]

    for path in paths:

        if os.path.exists(path):

            return ImageFont.truetype(
                path,
                size
            )

    return ImageFont.load_default()


# ==========================================
# ساخت تصویر جدول
# ==========================================

def make_image(
    title,
    competition,
    headers,
    rows
):

    width = 1400

    row_height = 72
    header_height = 115
    title_height = 190

    height = (
        title_height
        + header_height
        + max(len(rows), 1) * row_height
        + 100
    )

    image = Image.new(
        "RGB",
        (width, height),
        "#101827"
    )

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
        persian("Football Golran"),
        font=small_font,
        fill="#D6A84B",
        anchor="mm"
    )

    output = BytesIO()

    image.save(
        output,
        format="PNG"
    )

    output.seek(0)

    return output


# ==========================================
# ارسال تصویر به تلگرام
# ==========================================

def send_photo(photo, caption):

    boundary = "----FootballGolranBoundary"

    body = BytesIO()

    def add(value):
        body.write(value.encode("utf-8"))

    add(f"--{boundary}\r\n")
    add(
        'Content-Disposition: form-data; '
        'name="chat_id"\r\n\r\n'
    )
    add(CHANNEL + "\r\n")

    add(f"--{boundary}\r\n")
    add(
        'Content-Disposition: form-data; '
        'name="caption"\r\n\r\n'
    )
    add(caption + "\r\n")

    add(f"--{boundary}\r\n")
    add(
        'Content-Disposition: form-data; '
        'name="photo"; filename="table.png"\r\n'
    )
    add("Content-Type: image/png\r\n\r\n")

    body.write(photo.getvalue())

    add("\r\n")
    add(f"--{boundary}--\r\n")

    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
        data=body.getvalue(),
        headers={
            "Content-Type": (
                f"multipart/form-data; boundary={boundary}"
            )
        }
    )

    with urllib.request.urlopen(
        request,
        timeout=60
    ) as response:

        result = json.loads(
            response.read().decode("utf-8")
        )

    if not result.get("ok"):

        raise RuntimeError(
            str(result)
        )


# ==========================================
# آماده‌سازی جدول‌ها
# ==========================================

def standings_rows(rows):

    result = []

    for r in rows:

        result.append([
            str(get_value(r, ["pos", "rank"], "-")),
            team_name(get_value(r, ["team", "name"], "-")),
            str(get_value(r, ["p", "played"], "-")),
            str(get_value(r, ["w", "wins"], "-")),
            str(get_value(r, ["d", "draws"], "-")),
            str(get_value(r, ["l", "losses"], "-")),
            str(get_value(r, ["gf", "goals_for"], "-")),
            str(get_value(r, ["ga", "goals_against"], "-")),
            str(get_value(r, ["gd", "goal_difference"], "-")),
            str(get_value(r, ["pts", "points"], "-"))
        ])

    return result


def player_rows(rows, stat):

    result = []

    for r in rows:

        player = get_value(
            r,
            ["player", "name", "player_name"],
            ""
        )

        if isinstance(player, dict):
            player = get_value(
                player,
                ["name"],
                "-"
            )

        if not player:
            continue

        if stat == "goals":

            number = get_value(
                r,
                ["goals", "گل‌ها", "گل"],
                "-"
            )

        else:

            number = get_value(
                r,
                [
                    "assists",
                    "پاس گل‌ها",
                    "پاس‌گل‌ها",
                    "پاس گل"
                ],
                "-"
            )

        result.append([
            str(get_value(r, ["rank", "pos"], "-")),
            str(player),
            team_name(
                get_value(
                    r,
                    ["team", "team_name"],
                    "-"
                )
            ),
            str(number),
            str(
                get_value(
                    r,
                    ["matches", "games"],
                    "-"
                )
            )
        ])

    return result


# ==========================================
# اجرای اصلی ربات
# ==========================================

def main():

    print("ربات جدول‌های فوتبال گلران شروع شد.")

    state = load_state()

    for slug, competition_name in COMPETITIONS.items():

        print("بررسی:", competition_name)

        try:

            fixtures = get_fixtures(slug)

            if not fixtures:

                print(
                    "مسابقه‌ای دریافت نشد:",
                    competition_name
                )

                continue

            rounds = {}

            for match in fixtures:

                round_name = get_round(match)

                if round_name:

                    rounds.setdefault(
                        round_name,
                        []
                    ).append(match)

            for round_name, matches in rounds.items():

                # تمام مسابقات برگشتی این دور باید تمام شده باشند
                if not matches:
                    continue

                if not all(
                    is_finished(match)
                    for match in matches
                ):

                    print(
                        "این دور هنوز تمام نشده:",
                        competition_name,
                        round_name
                    )

                    continue

                base_key = (
                    f"{date.today().year}|"
                    f"{slug}|{round_name}"
                )

                # دریافت آمار لیگ
                standings = get_standings(slug)

                scorers = get_players(
                    slug,
                    "goals"
                )

                assists = get_players(
                    slug,
                    "assists"
                )

                jobs = [

                    (
                        "standings",
                        "جدول رده‌بندی",
                        [
                            "رتبه",
                            "تیم",
                            "بازی",
                            "برد",
                            "مساوی",
                            "باخت",
                            "گل زده",
                            "گل خورده",
                            "تفاضل",
                            "امتیاز"
                        ],
                        standings_rows(standings)
                    ),

                    (
                        "scorers",
                        "برترین گلزنان",
                        [
                            "رتبه",
                            "بازیکن",
                            "تیم",
                            "گل",
                            "بازی"
                        ],
                        player_rows(scorers, "goals")
                    ),

                    (
                        "assists",
                        "برترین پاس‌گل‌ها",
                        [
                            "رتبه",
                            "بازیکن",
                            "تیم",
                            "پاس‌گل",
                            "بازی"
                        ],
                        player_rows(assists, "assists")
                    )

                ]

                for job_id, title, headers, rows in jobs:

                    key = f"{base_key}|{job_id}"

                    if state.get(key) == "sent":

                        print(
                            "قبلاً منتشر شده:",
                            competition_name,
                            title
                        )

                        continue

                    if not rows:

                        print(
                            "اطلاعات موجود نیست:",
                            competition_name,
                            title
                        )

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
                        f"🔢 دور: {round_name}\n\n"
                        f"📢 فوتبال گلران\n"
                        f"@FootballGolran"
                    )

                    send_photo(
                        image,
                        caption
                    )

                    state[key] = "sent"

                    save_state(state)

                    print(
                        "منتشر شد:",
                        competition_name,
                        title,
                        round_name
                    )

        except Exception as e:

            print(
                "خطا در رقابت:",
                competition_name,
                e
            )

            continue

    save_state(state)

    print("بررسی همه رقابت‌ها پایان یافت.")


if __name__ == "__main__":
    main()
