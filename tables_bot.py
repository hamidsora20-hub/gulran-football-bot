import os
import json
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import date, timedelta, datetime, timezone
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont


# =========================================================
# تنظیمات اصلی
# =========================================================

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

API = "https://sportscore.com/api/v1"
STATE_FILE = "tables_published.json"

REQUEST_DELAY = 0.15
MAX_RETRIES = 3

IMAGE_WIDTH = 1600
BACKGROUND = (7, 19, 35)
ROW_DARK = (9, 25, 44)
ROW_LIGHT = (19, 42, 62)
HEADER_COLOR = (0, 105, 66)
GREEN = (0, 220, 125)
BLUE = (0, 145, 230)
TEXT_COLOR = (245, 248, 252)
MUTED_COLOR = (180, 198, 211)

# نام فایل فونت در runner اوبونتو
# Noto Naskh Arabic از فارسی و حروف ویژهٔ دری پشتیبانی بهتری دارد.
FONT_REGULAR = "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf"
FONT_FALLBACK_REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_FALLBACK_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


# =========================================================
# لیگ‌ها
# =========================================================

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


# =========================================================
# واژه‌نامه نام تیم‌ها
# نام‌های ناشناخته برای جلوگیری از ترجمه اشتباه، انگلیسی می‌مانند.
# =========================================================

TEAM_TRANSLATIONS = {
    "Manchester City": "منچستر سیتی",
    "Manchester United": "منچستر یونایتد",
    "Liverpool": "لیورپول",
    "Arsenal": "آرسنال",
    "Chelsea": "چلسی",
    "Tottenham Hotspur": "تاتنهام",
    "Newcastle United": "نیوکاسل",
    "Aston Villa": "استون ویلا",
    "Brighton Hove Albion": "برایتون",
    "Brighton & Hove Albion": "برایتون",
    "West Ham United": "وستهم",
    "Everton": "اورتون",
    "Brentford": "برنتفورد",
    "Fulham": "فولام",
    "Crystal Palace": "کریستال پالاس",
    "Nottingham Forest": "ناتینگهام فارست",
    "Bournemouth": "بورنموث",
    "Bournemouth AFC": "بورنموث",
    "Wolverhampton Wanderers": "ولورهمپتون",
    "Wolves": "ولورهمپتون",
    "Leeds United": "لیدز یونایتد",
    "Sunderland": "ساندرلند",
    "Burnley": "برنلی",
    "Coventry City": "کاونتری سیتی",
    "Hull City": "هال سیتی",
    "Ipswich Town": "ایپسویچ تاون",

    "Barcelona": "بارسلونا",
    "FC Barcelona": "بارسلونا",
    "Real Madrid": "رئال مادرید",
    "Atletico Madrid": "اتلتیکو مادرید",
    "Atlético Madrid": "اتلتیکو مادرید",
    "Real Betis": "رئال بتیس",
    "Sevilla": "سویا",
    "Villarreal": "ویارئال",
    "Real Sociedad": "رئال سوسیداد",
    "Athletic Bilbao": "اتلتیک بیلبائو",
    "Athletic Club": "اتلتیک بیلبائو",
    "Girona": "ژیرونا",
    "Valencia": "والنسیا",
    "Getafe": "ختافه",
    "Osasuna": "اوساسونا",
    "Celta Vigo": "سلتاویگو",
    "Mallorca": "مایورکا",
    "Espanyol": "اسپانیول",
    "Alaves": "آلاوس",
    "Deportivo Alaves": "آلاوس",
    "Rayo Vallecano": "رایو وایکانو",
    "Las Palmas": "لاس پالماس",
    "Leganes": "لگانس",

    "Bayern Munich": "بایرن مونیخ",
    "Borussia Dortmund": "بروسیا دورتموند",
    "Bayer Leverkusen": "بایر لورکوزن",
    "RB Leipzig": "لایپزیگ",
    "Eintracht Frankfurt": "آینتراخت فرانکفورت",
    "Stuttgart": "اشتوتگارت",
    "VfB Stuttgart": "اشتوتگارت",
    "Wolfsburg": "وولفسبورگ",
    "Freiburg": "فرایبورگ",
    "Mainz": "ماینتس",
    "Werder Bremen": "وردربرمن",
    "Hoffenheim": "هوفنهایم",
    "Borussia Monchengladbach": "مونشن‌گلادباخ",

    "Paris Saint-Germain": "پاری‌سن‌ژرمن",
    "PSG": "پاری‌سن‌ژرمن",
    "Marseille": "مارسی",
    "Monaco": "موناکو",
    "Lille": "لیل",
    "Lyon": "لیون",
    "Nice": "نیس",
    "Lens": "لانس",

    "Juventus": "یوونتوس",
    "Inter": "اینتر",
    "Inter Milan": "اینتر",
    "AC Milan": "آث میلان",
    "Milan": "آث میلان",
    "Napoli": "ناپولی",
    "Roma": "رم",
    "Lazio": "لاتزیو",
    "Atalanta": "آتالانتا",
    "Fiorentina": "فیورنتینا",

    "Ajax": "آژاکس",
    "PSV Eindhoven": "پی‌اس‌وی آیندهوون",
    "Feyenoord": "فاینورد",
    "Al Hilal": "الهلال",
    "Al Nassr": "النصر",
    "Al Ittihad": "الاتحاد",
    "Al Ahli": "الاهلی"
}


# =========================================================
# واژه‌نامه بازیکنان شناخته‌شده
# =========================================================

PLAYER_TRANSLATIONS = {
    "Erling Haaland": "ارلینگ هالند",
    "Dominic Calvert-Lewin": "دومینیک کالورت لوین",
    "Nicolas Jackson": "نیکلاس جکسون",
    "Alysson Edward Franco da Rocha": "آلیسون ادوارد فرانکو دا روشا",
    "Harvey Barnes": "هاروی بارنز",
    "João Pedro": "ژوائو پدرو",
    "Joao Pedro": "ژوائو پدرو",
    "Kai Havertz": "کای هاورتز",
    "Bruno Fernandes": "برونو فرناندز",
    "Oliver McBurnie": "الیور مک‌برنی",
    "Thierno Barry": "تیرنو بری",
    "Alexander Isak": "الکساندر ایساک",
    "Pascal Groß": "پاسکال گروس",
    "Pascal Gross": "پاسکال گروس",
    "Charalampos Kostoulas": "چارالامپوس کوستولاس",
    "Francisco Evanilson": "فرانسیسکو اوانیلسون",
    "Evanilson": "اوانیلسون",
    "Marcus Tavernier": "مارکوس تاورنیه",
    "Morgan Rogers": "مورگان راجرز",
    "Martin Odegaard": "مارتین اودگارد",
    "Martin Ødegaard": "مارتین اودگارد",
    "Bryan Mbeumo": "برایان امبومو",
    "Jean-Philippe Mateta": "ژان فیلیپ متتا",
    "James Maddison": "جیمز مدیسون",
    "Johan Manzambi": "یوهان مانزامبی",
    "Florian Wirtz": "فلوریان ویرتز",
    "Maxim De Cuyper": "ماکسیم د کویپر",
    "Josko Gvardiol": "یوشکو گواردیول",
    "Joško Gvardiol": "یوشکو گواردیول",
    "Declan Rice": "دکلان رایس",
    "Pedro Neto": "پدرو نتو",
    "John McGinn": "جان مک‌گین",
    "Bradley Barcola": "بردلی بارکولا",
    "Ben White": "بن وایت",
    "Diego Gomez": "دیگو گومز",
    "Cole Palmer": "کول پالمر",
    "Morgan Gibbs-White": "مورگان گیبس وایت",
    "Jaidon Anthony": "جیدون آنتونی",
    "Jacob Murphy": "جیکوب مورفی",
    "Daichi Kamada": "دایچی کامادا",
    "Trai Hume": "ترای هیوم",
    "Mohammed Kudus": "محمد قدوس",
    "Robert Lewandowski": "روبرت لواندوفسکی",
    "Kylian Mbappe": "کیلیان امباپه",
    "Kylian Mbappé": "کیلیان امباپه",
    "Vinicius Junior": "وینیسیوس جونیور",
    "Vinícius Júnior": "وینیسیوس جونیور",
    "Jude Bellingham": "جود بلینگام",
    "Lamine Yamal": "لامین یامال",
    "Raphinha": "رافینیا",
    "Mohamed Salah": "محمد صلاح",
    "Bukayo Saka": "بوکایو ساکا",
    "Harry Kane": "هری کین",
    "Lautaro Martinez": "لائوتارو مارتینز",
    "Lautaro Martínez": "لائوتارو مارتینز",
    "Cristiano Ronaldo": "کریستیانو رونالدو",
    "Lionel Messi": "لیونل مسی"
}


def translate_team(name):
    name = str(name or "").strip()
    return TEAM_TRANSLATIONS.get(name, name)


def translate_player(name):
    name = str(name or "").strip()
    return PLAYER_TRANSLATIONS.get(name, name)


# =========================================================
# ابزارهای عمومی
# =========================================================

def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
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
    """جست‌وجوی فهرست در پاسخ‌های تو در توی API."""
    if isinstance(data, list):
        if data and all(isinstance(x, dict) for x in data):
            return data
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


def api(endpoint, params):
    query = urllib.parse.urlencode(params)
    return f"{API}/{endpoint}/?{query}"


def number_text(value):
    if value is None or value == "":
        return "-"
    return str(value)


# =========================================================
# ارتباط با SportScore
# =========================================================

def get_json(url):
    headers = {
        "User-Agent": "FootballGolran-TablesBot/3.0",
        "Accept": "application/json"
    }

    for attempt in range(MAX_RETRIES):
        try:
            request = urllib.request.Request(url, headers=headers)

            with urllib.request.urlopen(request, timeout=40) as response:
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


# =========================================================
# خواندن مسابقات
# =========================================================

def get_matches(data):
    if isinstance(data, list):
        return data

    if not isinstance(data, dict):
        return []

    for key in ("matches", "fixtures", "data", "results", "مسابقات"):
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
            "home", "home_team", "home_name", "home_team_name",
            "local_team", "host", "خانه", "تیم_خانه", "میزبان"
        )
    else:
        keys = (
            "away", "mear", "away_team", "away_name", "away_team_name",
            "visitor", "guest", "مهمان", "میهمان",
            "خارج از خانه", "تیم_مهمان"
        )

    return text_value(first_value(match, keys, "نامشخص"))


def get_match_date(match):
    value = first_value(
        match, ("time", "date", "datetime", "زمان"), ""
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
        first_value(match, ("status", "status_text", "وضعیت"), "")
    ).lower()

    finished_values = (
        "finished", "ft", "aet", "pen", "after extra time",
        "after penalties", "full time", "پایان یافته",
        "پایان", "تمام شده"
    )

    return any(value in status for value in finished_values)


def get_round(match):
    return text_value(
        first_value(
            match,
            ("round", "round_name", "week", "matchday",
             "round_number", "هفته", "دور"),
            ""
        )
    )


def get_fixtures(slug):
    """فقط مسابقات دیروز و امروز را می‌گیرد تا نتیجه‌ها زود منتشر شوند."""
    today = datetime.now(timezone.utc).date()
    all_matches = {}

    for offset in (-1, 0):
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

        for match in get_matches(data):
            if not isinstance(match, dict):
                continue
            identity = str(first_value(
                match, ("id", "match_id", "fixture_id", "url"),
                f"{match_date}-{team_name(match, True)}-{team_name(match, False)}"
            ))
            all_matches[identity] = match

    return list(all_matches.values())


# =========================================================
# گروه‌بندی مسابقات
# توجه: اگر API شماره دور رسمی ندهد، از هفته تقویمی استفاده می‌شود.
# =========================================================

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
        if key:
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

        if key.startswith("week:") and max(dates) >= today:
            continue

        if all(is_finished(game) for game in games):
            ready.append((key, games))

    return ready


# =========================================================
# دریافت جدول رده‌بندی
# =========================================================

def get_standings(slug):
    url = api(
        "standings",
        {"sport": "football", "slug": slug}
    )

    data = get_json(url)
    if not data:
        print("پاسخ جدول رده‌بندی خالی است:", slug)
        return []

    items = find_list(
        data,
        ("rows", "standings", "table", "teams", "data", "results")
    )

    print("تعداد ردیف‌های جدول:", slug, len(items))
    return items


# =========================================================
# دریافت گلزنان و پاس‌گل‌ها
# =========================================================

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
        print("پاسخ بازیکنان خالی است:", slug, stat)
        return []

    items = find_list(
        data,
        (
            "players", "topscorers", "top_scorers",
            "rows", "results", "data"
        )
    )

    print("تعداد بازیکنان:", slug, stat, len(items))
    return items


# =========================================================
# فارسی‌سازی و نوشتار راست‌به‌چپ
# =========================================================

def has_arabic(value):
    return any("\u0600" <= char <= "\u06ff" for char in str(value))


def rtl(value):
    """برگرداندن متن خام؛ شکل‌دهی و ترتیب فارسی را خود Pillow/RAQM انجام می‌دهد."""
    return str(value)


def load_font(size, bold=False, latin=False):
    """فونت فارسی و لاتین جدا؛ هر دو با موتور شکل‌دهی RAQM."""
    if latin:
        paths = [FONT_FALLBACK_BOLD if bold else FONT_FALLBACK_REGULAR,
                 FONT_BOLD if bold else FONT_REGULAR]
    else:
        paths = [FONT_BOLD if bold else FONT_REGULAR,
                 FONT_FALLBACK_BOLD if bold else FONT_FALLBACK_REGULAR]
    for path in paths:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
            except Exception:
                pass
    return ImageFont.load_default()

def draw_center(draw, center, value, font, fill=TEXT_COLOR):
    """رسم متن با موتور RAQM؛ بدون reshape و bidi دوباره."""
    value = str(value)
    kwargs = {"font": font if has_arabic(value) else load_font(font.size, latin=True), "fill": fill, "anchor": "mm"}
    if has_arabic(value):
        kwargs["direction"] = "rtl"
        kwargs["language"] = "fa"
    draw.text(center, value, **kwargs)


def draw_right(draw, xy, value, font, fill=TEXT_COLOR):
    value = str(value)
    kwargs = {"font": font if has_arabic(value) else load_font(font.size, latin=True), "fill": fill, "anchor": "ra"}
    if has_arabic(value):
        kwargs["direction"] = "rtl"
        kwargs["language"] = "fa"
    draw.text(xy, value, **kwargs)


# =========================================================
# آماده‌سازی جدول رده‌بندی
# =========================================================

def standings_rows(items):
    rows = []

    for index, item in enumerate(items[:20], 1):
        if not isinstance(item, dict):
            continue

        position = first_value(
            item, ("position", "rank", "place", "رتبه"), index
        )

        team_raw = text_value(
            first_value(
                item,
                ("team", "name", "team_name", "club", "تیم"),
                "نامشخص"
            )
        )

        team = translate_team(team_raw)

        played = first_value(
            item, ("played", "matches", "mp", "تعداد مسابقات", "بازی"), "-"
        )
        won = first_value(
            item, ("won", "wins", "w", "برد"), "-"
        )
        drawn = first_value(
            item, ("draw", "draws", "d", "مساوی"), "-"
        )
        lost = first_value(
            item, ("lost", "losses", "l", "باخت"), "-"
        )

        goals_for = first_value(
            item,
            ("goals_for", "goals_scored", "gf", "گل زده", "زده"),
            None
        )
        goals_against = first_value(
            item,
            ("goals_against", "goals_conceded", "ga", "گل خورده", "خورده"),
            None
        )

        goals_text = "-"
        if goals_for is not None and goals_against is not None:
            goals_text = f"{goals_for}-{goals_against}"

        goal_difference = first_value(
            item,
            ("goal_difference", "goal_diff", "gd", "تفاضل گل"),
            "-"
        )
        points = first_value(
            item, ("points", "pts", "امتیاز"), "-"
        )

        rows.append([
            str(position),
            team,
            number_text(played),
            number_text(won),
            number_text(drawn),
            number_text(lost),
            goals_text,
            number_text(goal_difference),
            number_text(points)
        ])

    return rows


# =========================================================
# آماده‌سازی جدول گلزنان و پاس‌گل‌ها
# =========================================================

def player_rows(items, stat):
    rows = []

    for index, item in enumerate(items[:20], 1):
        if not isinstance(item, dict):
            continue

        name_raw = text_value(
            first_value(
                item,
                ("player", "name", "player_name", "بازیکن"),
                "نامشخص"
            )
        )

        team_raw = text_value(
            first_value(
                item,
                ("team", "team_name", "club", "تیم"),
                "-"
            )
        )

        name = translate_player(name_raw)
        team = translate_team(team_raw)

        if stat == "goals":
            amount = first_value(
                item,
                ("goals", "goal", "total", "value", "گل", "گل‌ها"),
                "-"
            )
        else:
            amount = first_value(
                item,
                (
                    "assists", "assist", "total", "value",
                    "پاس_گل", "پاس گل", "پاس گل‌ها", "پاس‌گل‌ها"
                ),
                "-"
            )

        rank = first_value(item, ("rank", "position", "رتبه"), index)

        rows.append([
            str(rank),
            name,
            team,
            number_text(amount)
        ])

    return rows


# =========================================================
# طراحی تصویر حرفه‌ای جدول
# =========================================================

def make_image(title, competition, headers, rows):
    if not rows:
        return None

    # اندازه و عرض ستون‌ها برای جدول رده‌بندی و بازیکنان
    if len(headers) == 9:
        column_widths = [85, 330, 105, 95, 110, 95, 150, 120, 110]
        row_height = 88
        header_height = 100
        title_height = 205
        header_font = load_font(27, True)
        row_font = load_font(27, True)
    else:
        column_widths = [100, 500, 430, 170]
        row_height = 88
        header_height = 100
        title_height = 205
        header_font = load_font(30, True)
        row_font = load_font(28, True)

    # ستون‌ها از چپ به راست؛ ترتیب مطابق نمونه ارسالی
    total_width = sum(column_widths)
    left_margin = max(20, (IMAGE_WIDTH - total_width) // 2)

    height = title_height + header_height + row_height * len(rows) + 65

    image = Image.new("RGB", (IMAGE_WIDTH, height), BACKGROUND)
    draw = ImageDraw.Draw(image)

    # قاب دور تصویر
    draw.rounded_rectangle(
        (14, 14, IMAGE_WIDTH - 14, height - 14),
        radius=35,
        outline=(0, 120, 100),
        width=4
    )

    # سربرگ بالا
    draw.rounded_rectangle(
        (20, 20, IMAGE_WIDTH - 20, title_height + 20),
        radius=28,
        fill=(3, 27, 39),
        outline=(0, 125, 90),
        width=3
    )

    title_font = load_font(54, True)
    subtitle_font = load_font(34, True)
    small_font = load_font(23, True)

    draw_center(
        draw,
        (IMAGE_WIDTH // 2, 83),
        "فوتبال گلران",
        title_font
    )

    draw_center(
        draw,
        (IMAGE_WIDTH // 2, 151),
        competition,
        subtitle_font,
        (255, 255, 255)
    )

    draw_center(
        draw,
        (IMAGE_WIDTH // 2, 190),
        title,
        small_font,
        (110, 235, 185)
    )

    # نوار عنوان ستون‌ها
    table_top = title_height + 25
    draw.rounded_rectangle(
        (
            left_margin,
            table_top,
            left_margin + total_width,
            table_top + header_height
        ),
        radius=18,
        fill=HEADER_COLOR
    )

    x = left_margin
    for index, header in enumerate(headers):
        width = column_widths[index]
        center_x = x + width // 2

        draw_center(
            draw,
            (center_x, table_top + header_height // 2),
            header,
            header_font
        )

        x += width

    # ردیف‌ها
    y = table_top + header_height

    for row_index, row in enumerate(rows):
        row_color = ROW_LIGHT if row_index % 2 == 0 else ROW_DARK

        draw.rectangle(
            (left_margin, y, left_margin + total_width, y + row_height),
            fill=row_color
        )

        # نوار رنگی کنار رتبه‌های بالا
        accent = GREEN if row_index < 4 else BLUE
        draw.rounded_rectangle(
            (left_margin, y + 5, left_margin + 10, y + row_height - 5),
            radius=5,
            fill=accent
        )

        x = left_margin
        for col_index, value in enumerate(row):
            width = column_widths[col_index]
            center_x = x + width // 2

            # نام تیم و بازیکن کمی کوچک‌تر تا در ستون جا شود
            font = row_font
            if col_index in (1, 2) and len(str(value)) > 17:
                font = load_font(22, True)

            draw_center(
                draw,
                (center_x, y + row_height // 2),
                value,
                font
            )

            x += width

        # خط جداکننده
        draw.line(
            (left_margin, y + row_height, left_margin + total_width, y + row_height),
            fill=(35, 65, 85),
            width=2
        )

        y += row_height

    # منبع
    footer_y = height - 42
    draw_center(
        draw,
        (IMAGE_WIDTH // 2, footer_y),
        "منبع: اسپورت‌اسکور - فوتبال گلران",
        load_font(22),
        MUTED_COLOR
    )

    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    output.seek(0)
    return output


# =========================================================
# ارسال تصویر به تلگرام
# =========================================================

def send_photo(photo, caption):
    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
    boundary = "----FootballGolranBoundary"

    body = bytearray()

    def add_field(name, value):
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            (
                f'Content-Disposition: form-data; '
                f'name="{name}"\r\n\r\n'
            ).encode()
        )
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")

    add_field("chat_id", CHANNEL)
    add_field("caption", caption)

    body.extend(f"--{boundary}\r\n".encode())
    body.extend(
        b'Content-Disposition: form-data; '
        b'name="photo"; filename="football-golran-table.png"\r\n'
    )
    body.extend(b"Content-Type: image/png\r\n\r\n")
    body.extend(photo.read())
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())

    request = urllib.request.Request(
        url,
        data=bytes(body),
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}"
        }
    )

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))

        if result.get("ok"):
            print("تصویر با موفقیت منتشر شد.")
            return True

        print("خطای تلگرام:", result)
        return False

    except Exception as error:
        print("خطا در ارسال تلگرام:", error)
        return False


# =========================================================
# انتشار سه جدول
# =========================================================

def publish_week(slug, competition, week, state):
    standings = get_standings(slug)
    scorers = get_players(slug, "goals")
    assists = get_players(slug, "assists")

    jobs = [
        {
            "id": "standings",
            "title": "جدول رده‌بندی",
            "headers": [
                "رتبه", "تیم", "بازی", "برد", "مساوی",
                "باخت", "گل زده-خورده", "تفاضل", "امتیاز"
            ],
            "rows": standings_rows(standings)
        },
        {
            "id": "scorers",
            "title": "برترین گلزنان",
            "headers": ["رتبه", "بازیکن", "تیم", "گل"],
            "rows": player_rows(scorers, "goals")
        },
        {
            "id": "assists",
            "title": "برترین پاس‌گل‌ها",
            "headers": ["رتبه", "بازیکن", "تیم", "پاس‌گل"],
            "rows": player_rows(assists, "assists")
        }
    ]

    for job in jobs:
        key = f"{slug}|{week}|{job['id']}"

        if state.get(key):
            print("قبلاً منتشر شده:", key)
            continue

        if not job["rows"]:
            print("اطلاعات این بخش موجود نیست:", key)
            continue

        photo = make_image(
            job["title"],
            competition,
            job["headers"],
            job["rows"]
        )

        if photo is None:
            print("تصویر ساخته نشد:", key)
            continue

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


# =========================================================
# اجرای اصلی
# =========================================================

def score_value(match, home=True):
    """خواندن نتیجه از چند ساختار معمول پاسخ API."""
    keys = (
        ("home_score", "home_goals", "score_home", "local_score", "homeTeamScore", "نتیجه_میزبان")
        if home else
        ("away_score", "away_goals", "score_away", "visitor_score", "awayTeamScore", "نتیجه_مهمان")
    )
    value = first_value(match, keys, None)

    score = match.get("score") if isinstance(match, dict) else None
    if value is None and isinstance(score, dict):
        side_keys = ("home", "home_score", "local") if home else ("away", "away_score", "visitor")
        value = first_value(score, side_keys, None)

    if isinstance(value, dict):
        value = first_value(value, ("current", "total", "goals", "score", "value"), None)

    return value


def match_identity(match, slug):
    raw_id = first_value(match, ("id", "match_id", "fixture_id", "url"), "")
    if raw_id:
        return f"{slug}|{raw_id}"
    day = str(first_value(match, ("time", "date", "datetime"), ""))
    return f"{slug}|{day}|{team_name(match, True)}|{team_name(match, False)}"


def send_result(match, competition):
    home = translate_team(team_name(match, True))
    away = translate_team(team_name(match, False))
    home_score = score_value(match, True)
    away_score = score_value(match, False)

    if home_score is None or away_score is None:
        print("نتیجه مسابقه در پاسخ API پیدا نشد:", home, "-", away)
        return False

    match_day = first_value(match, ("time", "date", "datetime", "match_date"), "")
    text = (
        f"⚽ نتیجه نهایی مسابقه\n\n"
        f"🏆 {competition}\n\n"
        f"🔵 {home}  {home_score} - {away_score}  {away}\n\n"
        f"📅 {match_day}\n"
        f"📢 فوتبال گلران\n"
        f"منبع: https://sportscore.com"
    )

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = urllib.parse.urlencode({"chat_id": CHANNEL, "text": text}).encode("utf-8")
    request = urllib.request.Request(url, data=payload, method="POST")

    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            result = json.loads(response.read().decode("utf-8"))
        if result.get("ok"):
            print("نتیجه منتشر شد:", home, home_score, "-", away_score, away)
            return True
        print("خطای تلگرام:", result)
    except Exception as error:
        print("خطا در ارسال نتیجه:", error)
    return False


def main():
    print("ربات نتایج فوتبال گلران شروع شد.")
    state = load_state()
    published_count = 0

    # هر ساعت تمام ۲۵ لیگ بررسی می‌شوند؛ فقط بازی‌های تمام‌شده و منتشرنشده.
    for slug, competition in COMPETITIONS.items():
        print("بررسی لیگ:", competition)
        try:
            matches = get_fixtures(slug)
            for match in matches:
                if not isinstance(match, dict) or not is_finished(match):
                    continue

                key = match_identity(match, slug)
                if state.get(key):
                    continue

                if send_result(match, competition):
                    state[key] = True
                    save_state(state)
                    published_count += 1
                    time.sleep(2)

        except Exception as error:
            print("خطا در بررسی لیگ:", competition, error)

    print("تعداد نتایج تازه منتشرشده:", published_count)
    print("بررسی نتایج پایان یافت.")


if __name__ == "__main__":
    main()
