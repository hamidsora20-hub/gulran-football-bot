
import os
import json
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timedelta, timezone


# =========================================================
# تنظیمات اصلی
# =========================================================

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

BASE_URL = "https://sportscore.com/api/v1"
STATE_FILE = "tables_published.json"

COMPETITIONS = {
    "english-premier-league": "لیگ برتر انگلیس",
    "spanish-la-liga": "لالیگای اسپانیا",
    "italian-serie-a": "سری آ ایتالیا",
    "bundesliga": "بوندس‌لیگای آلمان",
    "french-ligue-1": "لیگ یک فرانسه",
    "uefa-champions-league": "لیگ قهرمانان اروپا",
    "uefa-europa-league": "لیگ اروپا",
}


# =========================================================
# ارتباط با API
# =========================================================

def api_get(endpoint, params):
    query = urllib.parse.urlencode(params)
    url = f"{BASE_URL}/{endpoint}/?{query}"

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "FootballGolranBot/1.0",
            "Accept": "application/json",
        }
    )

    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            return json.loads(response.read().decode("utf-8"))

    except Exception as error:
        print("خطای API:", endpoint, error)
        return None


# =========================================================
# ذخیره و خواندن تاریخچه
# =========================================================

def load_state():
    if not os.path.exists(STATE_FILE):
        return {}

    try:
        with open(STATE_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)

        return data if isinstance(data, dict) else {}

    except Exception as error:
        print("خطا در خواندن تاریخچه:", error)
        return {}


def save_state(state):
    temporary = STATE_FILE + ".tmp"

    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(
            state,
            file,
            ensure_ascii=False,
            indent=2
        )

    os.replace(temporary, STATE_FILE)


# =========================================================
# توابع کمکی
# =========================================================

def first_value(data, keys, default=""):
    if not isinstance(data, dict):
        return default

    for key in keys:
        value = data.get(key)

        if value is not None and value != "":
            return value

    return default


def clean_value(value):
    if isinstance(value, dict):
        return first_value(
            value,
            ("name", "title", "short_name", "display_name"),
            "نامشخص"
        )

    if isinstance(value, list):
        return ", ".join(str(x) for x in value)

    return str(value) if value is not None else "نامشخص"


def team_name(match, home=True):
    keys = (
        ("home", "home_team", "homeTeam", "local_team")
        if home else
        ("away", "away_team", "awayTeam", "visitor_team")
    )

    return clean_value(first_value(match, keys, "نامشخص"))


def score_value(match, home=True):
    keys = (
        ("home_score", "home_goals", "score_home",
         "homeScore", "local_score")
        if home else
        ("away_score", "away_goals", "score_away",
         "awayScore", "visitor_score")
    )

    value = first_value(match, keys, None)

    if value is None:
        score = match.get("score")

        if isinstance(score, dict):
            value = first_value(
                score,
                ("home", "home_score") if home else
                ("away", "away_score"),
                None
            )

    if isinstance(value, dict):
        value = first_value(
            value,
            ("current", "total", "goals", "score", "value"),
            None
        )

    return value


def find_list(data, possible_keys):
    """پیدا کردن فهرست اطلاعات در پاسخ‌های تو در توی API."""

    if isinstance(data, list):
        if data and all(isinstance(x, dict) for x in data):
            return data

        for item in data:
            result = find_list(item, possible_keys)
            if result:
                return result

        return data

    if not isinstance(data, dict):
        return []

    for key in possible_keys:
        value = data.get(key)

        if isinstance(value, list):
            return value

    for value in data.values():
        if isinstance(value, (dict, list)):
            result = find_list(value, possible_keys)
            if result:
                return result

    return []


def telegram_send(message):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    payload = urllib.parse.urlencode({
        "chat_id": CHANNEL,
        "text": message,
        "disable_web_page_preview": "true"
    }).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=payload,
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            result = json.loads(
                response.read().decode("utf-8")
            )

        if result.get("ok"):
            print("پیام با موفقیت منتشر شد.")
            return True

        print("خطای تلگرام:", result)
        return False

    except Exception as error:
        print("خطا در ارسال تلگرام:", error)
        return False


def send_long_message(message):
    """تقسیم پیام‌های طولانی به چند پیام تلگرام."""

    limit = 3800
    parts = []

    while len(message) > limit:
        cut = message.rfind("\n", 0, limit)

        if cut < 1:
            cut = limit

        parts.append(message[:cut])
        message = message[cut:].lstrip()

    if message:
        parts.append(message)

    for part in parts:
        if not telegram_send(part):
            return False
        time.sleep(2)

    return True


# =========================================================
# بررسی و انتشار نتایج مسابقات
# =========================================================

def is_finished(match):
    status = str(
        first_value(
            match,
            ("status", "match_status", "state"),
            ""
        )
    ).lower()

    finished_statuses = (
        "finished",
        "complete",
        "completed",
        "ft",
        "after extra time",
        "after penalties",
        "full time",
    )

    return any(item in status for item in finished_statuses)


def match_identity(match, slug):
    raw_id = first_value(
        match,
        ("id", "match_id", "fixture_id", "slug"),
        ""
    )

    if raw_id:
        return f"result|{slug}|{raw_id}"

    return (
        f"result|{slug}|"
        f"{first_value(match, ('time', 'date'), '')}|"
        f"{team_name(match, True)}|"
        f"{team_name(match, False)}"
    )


def publish_results(state, now):
    print("شروع بررسی نتایج مسابقات...")

    dates = [
        now.date(),
        (now - timedelta(days=1)).date()
    ]

    for slug, competition in COMPETITIONS.items():

        for match_date in dates:

            data = api_get(
                "fixtures",
                {
                    "sport": "football",
                    "date": match_date.isoformat(),
                    "competition": slug,
                }
            )

            if data is None:
                continue

            matches = find_list(
                data,
                ("matches", "fixtures", "results", "events")
            )

            for match in matches:

                if not isinstance(match, dict):
                    continue

                if not is_finished(match):
                    continue

                home_score = score_value(match, True)
                away_score = score_value(match, False)

                if home_score is None or away_score is None:
                    continue

                key = match_identity(match, slug)

                if state.get(key):
                    continue

                home = team_name(match, True)
                away = team_name(match, False)

                match_time = first_value(
                    match,
                    ("time", "date", "datetime"),
                    ""
                )

                message = (
                    "⚽ نتیجه نهایی مسابقه\n\n"
                    f"🏆 {competition}\n\n"
                    f"🔵 {home}\n"
                    f"⚽ {home_score} - {away_score}\n"
                    f"🔴 {away}\n\n"
                    f"📅 {match_time}\n\n"
                    "📢 فوتبال گلران\n"
                    "منبع: SportScore\n"
                    "https://sportscore.com"
                )

                if telegram_send(message):
                    state[key] = True
                    save_state(state)
                    time.sleep(2)


# =========================================================
# انتشار جدول رده‌بندی
# =========================================================

def publish_standings(slug, competition):
    data = api_get(
        "standings",
        {
            "sport": "football",
            "slug": slug
        }
    )

    if data is None:
        return False

    rows = find_list(
        data,
        ("standings", "table", "rows", "teams", "entries")
    )

    if not rows:
        print("جدول پیدا نشد:", competition)
        return False

    lines = [
        f"🏆 جدول رده‌بندی {competition}",
        "",
        "رتبه | تیم | بازی | امتیاز",
        "━━━━━━━━━━━━━━"
    ]

    for index, row in enumerate(rows[:25], 1):

        if not isinstance(row, dict):
            continue

        position = first_value(
            row,
            ("position", "rank", "place", "number"),
            index
        )

        team = clean_value(
            first_value(
                row,
                ("team", "name", "team_name", "participant"),
                "نامشخص"
            )
        )

        played = first_value(
            row,
            ("played", "matches", "games", "played_games"),
            "-"
        )

        points = first_value(
            row,
            ("points", "pts", "total_points"),
            "-"
        )

        lines.append(
            f"{position} | {team} | {played} | {points}"
        )

    lines.extend([
        "",
        "📢 فوتبال گلران",
        "منبع: SportScore",
        "https://sportscore.com"
    ])

    return send_long_message("\n".join(lines))


# =========================================================
# انتشار گلزنان و پاس گل‌ها
# =========================================================

def publish_players(slug, competition, stat):
    data = api_get(
        "topscorers",
        {
            "sport": "football",
            "slug": slug,
            "limit": 20,
            "stat": stat
        }
    )

    if data is None:
        return False

    players = find_list(
        data,
        ("players", "topscorers", "scorers",
         "assists", "leaders", "entries", "rows")
    )

    if not players:
        print("اطلاعات بازیکنان پیدا نشد:", competition, stat)
        return False

    if stat == "goals":
        title = "🥇 بهترین گلزنان"
        value_keys = ("goals", "total_goals", "score", "value")
    else:
        title = "🎯 بهترین پاس‌گل‌دهندگان"
        value_keys = ("assists", "total_assists", "value")

    lines = [
        f"{title} {competition}",
        "",
        "رتبه | بازیکن | تیم | تعداد",
        "━━━━━━━━━━━━━━"
    ]

    for index, player in enumerate(players[:20], 1):

        if not isinstance(player, dict):
            continue

        name = clean_value(
            first_value(
                player,
                ("player", "name", "player_name"),
                "نامشخص"
            )
        )

        team = clean_value(
            first_value(
                player,
                ("team", "team_name", "club"),
                "نامشخص"
            )
        )

        value = first_value(
            player,
            value_keys,
            "-"
        )

        rank = first_value(
            player,
            ("position", "rank", "place"),
            index
        )

        lines.append(
            f"{rank} | {name} | {team} | {value}"
        )

    lines.extend([
        "",
        "📢 فوتبال گلران",
        "منبع: SportScore",
        "https://sportscore.com"
    ])

    return send_long_message("\n".join(lines))


# =========================================================
# انتشار هفتگی هر لیگ
# =========================================================

def publish_week(slug, competition, week_key, state):

    sections = (
        ("standings", lambda: publish_standings(
            slug, competition
        )),
        ("goals", lambda: publish_players(
            slug, competition, "goals"
        )),
        ("assists", lambda: publish_players(
            slug, competition, "assists"
        )),
    )

    for section, function in sections:

        key = f"weekly|{week_key}|{slug}|{section}"

        if state.get(key):
            print("قبلاً منتشر شده:", key)
            continue

        try:
            if function():
                state[key] = True
                save_state(state)
                time.sleep(3)

        except Exception as error:
            print(
                "خطا در انتشار:",
                competition,
                section,
                error
            )


# =========================================================
# اجرای اصلی ربات
# =========================================================

def main():
    print("ربات فوتبال گلران شروع شد.")

    state = load_state()

    now = datetime.now(timezone.utc)

    year, week_number, _ = now.isocalendar()
    current_week = f"{year}-W{week_number:02d}"

    print("تاریخ UTC:", now.isoformat())
    print("هفته فعلی:", current_week)

    # بخش اول: نتایج مسابقات
    publish_results(state, now)

    # بخش دوم: جدول‌ها و آمار بازیکنان
    # دوشنبه فقط نتایج بررسی می‌شود.
    if now.weekday() >= 1:

        for slug, competition in COMPETITIONS.items():

            print("بررسی لیگ:", competition)

            publish_week(
                slug,
                competition,
                current_week,
                state
            )

            time.sleep(2)

    else:
        print("امروز دوشنبه است؛ فقط نتایج بررسی می‌شود.")

    print("کار ربات پایان یافت.")


if __name__ == "__main__":
    main()
