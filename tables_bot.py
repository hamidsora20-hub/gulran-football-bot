
def find_list(data, keys):
    """پیداکردن فهرست اطلاعات در پاسخ تو در توی API"""
    if isinstance(data, list):
        return data

    if not isinstance(data, dict):
        return []

    for key in keys:
        value = data.get(key)
        if isinstance(value, list):
            return value

    for value in data.values():
        if isinstance(value, (dict, list)):
            result = find_list(value, keys)
            if result:
                return result

    return []


def get_value(item, *keys, default=0):
    """خواندن فیلد با پشتیبانی از نام فارسی و انگلیسی"""
    for key in keys:
        if key in item and item[key] not in (None, ""):
            return item[key]
    return default


def to_number(value, default=0):
    """تبدیل اعداد فارسی و عربی به عدد"""
    if isinstance(value, (int, float)):
        return value

    text = str(value).translate(str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
        "01234567890123456789"
    ))

    try:
        return float(text) if "." in text else int(text)
    except (ValueError, TypeError):
        return default


def standings_rows(data):
    """تبدیل پاسخ جدول رده‌بندی SportScore"""
    tables = data.get("tables", []) if isinstance(data, dict) else []

    if not tables:
        return []

    rows = tables[0].get("rows", [])

    result = []

    for team in rows:
        result.append({
            "position": to_number(get_value(team, "pos", "rank")),
            "name": str(get_value(team, "team", "name", default="")),
            "played": to_number(get_value(team, "p", "played")),
            "won": to_number(get_value(team, "w", "won")),
            "draw": to_number(get_value(team, "d", "draw")),
            "lost": to_number(get_value(team, "l", "lost")),
            "gf": to_number(get_value(team, "gf", "goals_for")),
            "ga": to_number(get_value(team, "ga", "goals_against")),
            "gd": to_number(get_value(team, "gd", "goal_difference")),
            "points": to_number(get_value(team, "pts", "points"))
        })

    return result


def player_rows(data, stat="goals"):
    """تبدیل جدول گلزنان و پاس‌گل‌ها"""

    players = find_list(data, [
        "گلزنان",
        "players",
        "topscorers",
        "top_scorers",
        "rows",
        "results"
    ])

    result = []

    for player in players:
        goals = to_number(get_value(
            player, "goals", "گل‌ها", "گل"
        ))

        assists = to_number(get_value(
            player, "assists", "asssets", "پاس گل‌ها", "پاس گل"
        ))

        matches = to_number(get_value(
            player, "matches", "تعداد مسابقات",
            "تعداد بازی‌ها", "تعداد بازی"
        ))

        name = get_value(player, "player", "بازیکن", default="")

        if not name:
            continue

        result.append({
            "position": to_number(get_value(
                player, "rank", "رتبه", default=len(result) + 1
            )),
            "name": str(name),
            "team": str(get_value(player, "team", "تیم", default="")),
            "goals": goals,
            "assists": assists,
            "played": matches,
            "minutes": to_number(get_value(
                player, "minutes", "دقایق", "دقایق بازی"
            )),
            "rating": get_value(player, "rating", "امتیاز", default=0)
        })

    if stat == "assists":
        result.sort(key=lambda x: x["assists"], reverse=True)
    else:
        result.sort(key=lambda x: x["goals"], reverse=True)

    return result
