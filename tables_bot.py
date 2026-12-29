
import os
import json
import urllib.request
import urllib.parse
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from io import BytesIO

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont

API = "https://sportscore.com/api/v1"
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"
STATE_FILE = "tables_published.json"

COMPETITIONS = [
    "english-premier-league",
    "spanish-la-liga",
    "italian-serie-a",
    "bundesliga",
    "french-ligue-1",
    "netherlands-eredivisie",
    "portugal-primeira-liga",
    "belgian-pro-league",
    "turkish-super-league",
    "scottish-premiership",
    "saudi-professional-league",
    "united-states-major-league-soccer",
    "brazilian-serie-a",
    "argentine-primera-division",
    "japanese-j1-league",
    "korean-k-league-1",
    "swiss-super-league",
    "austrian-bundesliga",
    "greek-super-league",
    "danish-superliga",
    "uefa-champions-league",
    "uefa-europa-league",
    "uefa-europa-conference-league",
    "afc-champions-league-elite",
    "afc-champions-league-two",
]

def get_json(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "FootballGolranBot/1.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))

def api(path, params):
    return get_json(API + path + "?" + urllib.parse.urlencode(params))

def telegram_photo(image, caption):
    data = image.getvalue()
    boundary = "----FootballGolranBoundary"
    fields = {
        "chat_id": CHANNEL,
        "caption": caption
    }
    body = b""
    for key, value in fields.items():
        body += (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
            f"{value}\r\n"
        ).encode()

    body += (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="photo"; filename="table.png"\r\n'
        "Content-Type: image/png\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()

    req = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    with urllib.request.urlopen(req, timeout=40) as r:
        result = json.loads(r.read().decode())
        if not result.get("ok"):
            raise RuntimeError(result)

def persian(text):
    return get_display(arabic_reshaper.reshape(str(text)))

def make_image(title, subtitle, headers, rows):
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    font = ImageFont.truetype(font_path, 23)
    small = ImageFont.truetype(font_path, 17)

    width = 1100
    row_height = 52
    height = 190 + (len(rows) + 1) * row_height + 70

    img = Image.new("RGB", (width, height), "#101827")
    draw = ImageDraw.Draw(img)

    draw.text((width // 2, 25), persian(title),
              font=font, fill="white", anchor="mt")
    draw.text((width // 2, 70), persian(subtitle),
              font=small, fill="#9cc7ff", anchor="mt")

    y = 125
    draw.rectangle((25, y, width - 25, y + row_height),
                   fill="#263b59")

    columns = len(headers)
    cell = (width - 60) // columns

    for i, h in enumerate(headers):
        x = width - 35 - i * cell
        draw.text((x, y + 15), persian(h),
                  font=small, fill="white", anchor="ra")

    y += row_height

    for row in rows:
        draw.line((25, y, width - 25, y), fill="#34445b")
        for i, value in enumerate(row):
            x = width - 35 - i * cell
            draw.text((x, y + 15), persian(value),
                      font=small, fill="#f1f5f9", anchor="ra")
        y += row_height

    draw.text((width // 2, height - 35),
              "Football Golran | Powered by SportScore",
              font=small, fill="#9cc7ff", anchor="mm")

    output = BytesIO()
    img.save(output, format="PNG")
    output.seek(0)
    return output

def extract_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("players", "rows", "data", "results", "standings"):
            value = data.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                found = extract_list(value)
                if found:
                    return found
    return []

def get_fixtures(slug, date):
    data = api("/fixtures/", {
        "sport": "football",
        "date": date,
        "competition": slug
    })
    return data.get("fixtures", data.get("matches", []))

def get_standings(slug):
    return api("/standings/", {
        "sport": "football",
        "slug": slug
    })

def get_stats(slug, stat):
    return api("/topscorers/", {
        "sport": "football",
        "slug": slug,
        "stat": stat
    })

def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def rows_standings(data):
    tables = data.get("tables", [])
    if not tables:
        return []

    result = []
    for table in tables:
        for r in table.get("rows", []):
            result.append([
                str(r.get("pos", "")),
                str(r.get("team", "")),
                str(r.get("p", "")),
                str(r.get("w", "")),
                str(r.get("d", "")),
                str(r.get("l", "")),
                str(r.get("gd", "")),
                str(r.get("pts", ""))
            ])
    return result

def rows_players(data, stat):
    players = extract_list(data)
    result = []

    for p in players:
        name = p.get("name") or p.get("player") or p.get("player_name")
        if not name:
            continue

        team = p.get("team") or p.get("team_name") or ""
        value = p.get(stat)

        if value is None:
            value = p.get("goals" if stat == "goals" else "assists")

        if value is None:
            continue

        result.append([str(name), str(team), str(value)])

    return result[:20]

def main():
    state = load_state()
    today = datetime.now(timezone.utc).date()

    for slug in COMPETITIONS:
        rounds = defaultdict(list)

        for offset in range(14):
            date = (today - timedelta(days=offset)).isoformat()
            try:
                fixtures = get_fixtures(slug, date)
            except Exception as e:
                print("Fixture error:", slug, date, e)
                continue

            for match in fixtures:
                match_slug = match.get("competition_slug", slug)
                if match_slug != slug:
                    continue

                round_name = match.get("round")
                if not round_name:
                    continue

                rounds[str(round_name)].append(match)

        for round_name, matches in rounds.items():
            key = f"{slug}|{round_name}"

            if key in state:
                continue

            if not matches:
                continue

            finished = all(
                str(m.get("status", "")).lower() in
                ("finished", "ft", "aet", "after extra time",
                 "after penalties", "pen")
                for m in matches
            )

            if not finished:
                continue

            try:
                standings = get_standings(slug)
                scorers = get_stats(slug, "goals")
                assists = get_stats(slug, "assists")

                table_rows = rows_standings(standings)
                scorer_rows = rows_players(scorers, "goals")
                assist_rows = rows_players(assists, "assists")

                # بدون هر سه آمار واقعی، چیزی منتشر نمی‌شود.
                if not table_rows or not scorer_rows or not assist_rows:
                    print("Missing real statistics:", slug, round_name)
                    continue

                title = standings.get("competition", slug)

                images = [
                    (
                        make_image(
                            "جدول رده‌بندی",
                            f"{title} | {round_name}",
                            ["رتبه", "تیم", "بازی", "برد", "مساوی",
                             "باخت", "تفاضل", "امتیاز"],
                            table_rows
                        ),
                        f"جدول رده‌بندی {title} - {round_name}"
                    ),
                    (
                        make_image(
                            "برترین گلزنان",
                            f"{title} | {round_name}",
                            ["بازیکن", "تیم", "گل"],
                            scorer_rows
                        ),
                        f"برترین گلزنان {title} - {round_name}"
                    ),
                    (
                        make_image(
                            "برترین پاسورها",
                            f"{title} | {round_name}",
                            ["بازیکن", "تیم", "پاس گل"],
                            assist_rows
                        ),
                        f"برترین پاسورها {title} - {round_name}"
                    )
                ]

                for image, caption in images:
                    telegram_photo(image, caption)

                state[key] = datetime.now(timezone.utc).isoformat()
                save_state(state)
                print("Published:", key)

            except Exception as e:
                print("Publish error:", slug, round_name, e)

if __name__ == "__main__":
    main()

