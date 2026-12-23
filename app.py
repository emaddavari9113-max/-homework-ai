
import os
import requests

from flask import Flask, jsonify, render_template

app = Flask(__name__)

RUBIKA_TOKEN = os.environ.get("RUBIKA_BOT_TOKEN", "").strip()
RUBIKA_API = "https://botapi.rubika.ir/v3"


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/api/bot/status")
def bot_status():
    if not RUBIKA_TOKEN:
        return jsonify({
            "connected": False,
            "message": "توکن ربات در سرور تنظیم نشده است."
        }), 503

    try:
        response = requests.post(
            f"{RUBIKA_API}/{RUBIKA_TOKEN}/getMe",
            json={},
            timeout=10
        )

        response.raise_for_status()
        data = response.json()

        if data.get("status") == "OK":
            return jsonify({
                "connected": True,
                "bot": data.get("data", {})
            })

        return jsonify({
            "connected": False,
            "message": "روبیکا درخواست را تأیید نکرد."
        }), 502

    except requests.RequestException:
        return jsonify({
            "connected": False,
            "message": "ارتباط با API روبیکا برقرار نشد."
        }), 502


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

