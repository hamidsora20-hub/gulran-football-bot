
import os
import json
import urllib.request

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHANNEL = "@FootballGolran"

def send_message(message):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    data = json.dumps({
        "chat_id": CHANNEL,
        "text": message
    }).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(request) as response:
        return json.loads(response.read())

if __name__ == "__main__":
    result = send_message(
        "⚽ ربات فوتبال گلران با موفقیت متصل شد!"
    )
    print(result)
