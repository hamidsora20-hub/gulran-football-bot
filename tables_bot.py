
# =========================================================
# اجرای اصلی
# =========================================================

def score_value(match, home=True):
    """خواندن نتیجه از چند ساختار معمول پاسخ API."""
    keys = (
        ("home_score", "home_goals", "score_home", "local_score",
         "homeTeamScore", "نتیجه_میزبان")
        if home else
        ("away_score", "away_goals", "score_away", "visitor_score",
         "awayTeamScore", "نتیجه_مهمان")
    )

    value = first_value(match, keys, None)

    score = match.get("score") if isinstance(match, dict) else None

    if value is None and isinstance(score, dict):
        side_keys = (
            ("home", "home_score", "local")
            if home else
            ("away", "away_score", "visitor")
        )
        value = first_value(score, side_keys, None)

    if isinstance(value, dict):
        value = first_value(
            value,
            ("current", "total", "goals", "score", "value"),
            None
        )

    return value


def match_identity(match, slug):
    raw_id = first_value(
        match,
        ("id", "match_id", "fixture_id", "url"),
        ""
    )

    if raw_id:
        return f"{slug}|{raw_id}"

    day = str(
        first_value(match, ("time", "date", "datetime"), "")
    )

    return (
        f"{slug}|{day}|"
        f"{team_name(match, True)}|"
        f"{team_name(match, False)}"
    )


def send_result(match, competition):
    home = translate_team(team_name(match, True))
    away = translate_team(team_name(match, False))

    home_score = score_value(match, True)
    away_score = score_value(match, False)

    if home_score is None or away_score is None:
        print(
            "نتیجه مسابقه پیدا نشد:",
            home, "-", away
        )
        return False

    match_day = first_value(
        match,
        ("time", "date", "datetime", "match_date"),
        ""
    )

    message = (
        f"⚽ نتیجه نهایی مسابقه\n\n"
        f"🏆 {competition}\n\n"
        f"🔵 {home}  {home_score} - "
        f"{away_score}  {away}\n\n"
        f"📅 {match_day}\n"
        f"📢 فوتبال گلران\n"
        f"منبع: https://sportscore.com"
    )

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    payload = urllib.parse.urlencode({
        "chat_id": CHANNEL,
        "text": message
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
            print(
                "نتیجه منتشر شد:",
                home, home_score, "-", away_score, away
            )
            return True

        print("خطای تلگرام:", result)

    except Exception as error:
        print("خطا در ارسال نتیجه:", error)

    return False


# =========================================================
# اجرای اصلی ربات
# =========================================================

def main():
    print("ربات فوتبال گلران شروع شد.")

    state = load_state()

    published_count = 0

    # زمان فعلی بر اساس UTC
    now = datetime.now(timezone.utc)

    # کلید هفته جاری؛ مثلاً 2026-W53
    year, week_number, _ = now.isocalendar()
    current_week = f"{year}-W{week_number:02d}"

    print("هفته فعلی:", current_week)

    # -----------------------------------------------------
    # بخش اول: بررسی و انتشار نتایج مسابقات
    # -----------------------------------------------------

    print("شروع بررسی نتایج مسابقات...")

    for slug, competition in COMPETITIONS.items():

        print("بررسی لیگ:", competition)

        try:
            matches = get_fixtures(slug)

            for match in matches:

                if not isinstance(match, dict):
                    continue

                if not is_finished(match):
                    continue

                key = match_identity(match, slug)

                # جلوگیری از انتشار تکراری
                if state.get(key):
                    continue

                if send_result(match, competition):

                    state[key] = True
                    save_state(state)

                    published_count += 1

                    time.sleep(2)

        except Exception as error:
            print(
                "خطا در بررسی لیگ:",
                competition,
                error
            )

    print(
        "تعداد نتایج تازه منتشرشده:",
        published_count
    )

    # -----------------------------------------------------
    # بخش دوم: انتشار هفتگی جدول‌ها
    # -----------------------------------------------------

    # سه‌شنبه به بعد جدول‌ها بررسی و منتشر می‌شوند.
    # دوشنبه فقط نتایج مسابقات بررسی می‌شود.

    if now.weekday() >= 1:

        print("زمان بررسی جدول‌های هفتگی رسیده است.")

        for slug, competition in COMPETITIONS.items():

            print("بررسی جدول هفتگی:", competition)

            try:
                publish_week(
                    slug,
                    competition,
                    current_week,
                    state
                )

            except Exception as error:
                print(
                    "خطا در انتشار جدول:",
                    competition,
                    error
                )

        print("بررسی جدول‌های هفتگی پایان یافت.")

    else:
        print(
            "امروز دوشنبه است؛ "
            "انتشار جدول‌ها در سه‌شنبه انجام می‌شود."
        )

    print("کار ربات پایان یافت.")


if __name__ == "__main__":
    main()
