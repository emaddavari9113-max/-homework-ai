
import os
import re
import time
import sqlite3
import threading
import requests

from datetime import datetime
from functools import wraps
from flask import (
    Flask, request, jsonify, session,
    render_template
)

# ---------------- CONFIG ----------------

app = Flask(__name__)

app.secret_key = os.getenv("FLASK_SECRET_KEY", "change-this-secret")

BOT_TOKEN = os.getenv("RUBIKA_BOT_TOKEN")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

API_URL = f"https://botapi.rubika.ir/v3/{BOT_TOKEN}" if BOT_TOKEN else None

DB_PATH = os.getenv("DB_PATH", "/var/data/irdatabase.db")

if not os.path.isdir(os.path.dirname(DB_PATH)):
    DB_PATH = "irdatabase.db"

# ---------------- DATABASE ----------------

def db():
    connection = sqlite3.connect(DB_PATH, timeout=20)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    con = db()

    con.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        chat_id TEXT PRIMARY KEY,
        full_name TEXT,
        phone TEXT,
        state TEXT DEFAULT 'name',
        status TEXT DEFAULT 'new',
        joined_at TEXT,
        last_activity TEXT,
        closed INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id TEXT NOT NULL,
        message_id TEXT,
        sender TEXT NOT NULL,
        text TEXT NOT NULL,
        created_at TEXT NOT NULL,
        is_read INTEGER DEFAULT 0,
        UNIQUE(chat_id, message_id)
    );

    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    );
    """)

    con.commit()
    con.close()


init_db()

# ---------------- RUBIKA API ----------------

def rubika(method, data=None):
    if not API_URL:
        return {"ok": False, "error": "BOT_TOKEN_MISSING"}

    try:
        response = requests.post(
            f"{API_URL}/{method}",
            json=data or {},
            timeout=20
        )
        return response.json()
    except Exception as error:
        return {"ok": False, "error": str(error)}


def send_message(chat_id, text):
    return rubika("sendMessage", {
        "chat_id": str(chat_id),
        "text": text
    })


def save_message(chat_id, message_id, sender, text):
    con = db()
    try:
        con.execute("""
            INSERT OR IGNORE INTO messages
            (chat_id, message_id, sender, text, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (
            str(chat_id),
            str(message_id),
            sender,
            text,
            datetime.now().isoformat(timespec="seconds")
        ))
        con.commit()
    finally:
        con.close()


# ---------------- PHONE VALIDATION ----------------

IRAN_PREFIXES = (
    "090", "091", "092", "093", "094",
    "099", "0901", "0902", "0903",
    "0905", "0910", "0911", "0912",
    "0913", "0914", "0915", "0916",
    "0917", "0918", "0919", "0920",
    "0921", "0922", "0923", "0930",
    "0933", "0935", "0936", "0937",
    "0938", "0939", "0941", "0990",
    "0991", "0992", "0993", "0994"
)


def validate_phone(value):
    phone = re.sub(r"[\s\-\(\)]", "", value)

    if phone.startswith("+98"):
        phone = "0" + phone[3:]
    elif phone.startswith("0098"):
        phone = "0" + phone[4:]
    elif phone.startswith("98") and len(phone) == 12:
        phone = "0" + phone[2:]

    if not re.fullmatch(r"09\d{9}", phone):
        return None

    if not phone.startswith(IRAN_PREFIXES):
        return None

    return phone


# ---------------- USER REGISTRATION ----------------

def process_user_message(chat_id, text, message_id):
    con = db()
    user = con.execute(
        "SELECT * FROM users WHERE chat_id=?",
        (str(chat_id),)
    ).fetchone()

    now = datetime.now().isoformat(timespec="seconds")

    if text.strip() == "/start":
        con.execute("""
            INSERT INTO users
            (chat_id, state, joined_at, last_activity, closed)
            VALUES (?, 'name', ?, ?, 0)
            ON CONFLICT(chat_id) DO UPDATE SET
            state='name', closed=0, last_activity=excluded.last_activity
        """, (str(chat_id), now, now))

        con.commit()
        con.close()

        send_message(
            chat_id,
            "سلام ، به بات ایران دیتابیس خوش امدید🥷🏻\n"
            "برای ثبت نام . نام و نام خانوادگی خود را وارد کنید:"
        )
        return

    if not user:
        con.close()
        send_message(chat_id, "برای شروع ثبت نام دستور /start را ارسال کنید.")
        return

    if user["closed"]:
        con.close()
        return

    state = user["state"]

    if state == "name":
        if len(text.strip()) < 3:
            con.close()
            send_message(chat_id, "لطفا نام و نام خانوادگی معتبر وارد کنید.")
            return

        con.execute("""
            UPDATE users SET full_name=?, state='phone',
            last_activity=? WHERE chat_id=?
        """, (text.strip(), now, str(chat_id)))

        con.commit()
        con.close()

        send_message(
            chat_id,
            "متشکرم قربان🦹🏻‍♀️\n"
            "برای امنیت کاربران و داده های شما لطفا شماره موبایل خودتون رو وارد کنید:"
        )
        return

    if state == "phone":
        phone = validate_phone(text)

        if not phone:
            con.close()
            send_message(
                chat_id,
                "اوه، مثل اینکه شماره ای که وارد کردین اعتبار قانونی نداره "
                "لطفا دوباره تلاش کنید🫯!!"
            )
            return

        con.execute("""
            UPDATE users SET phone=?, state='support',
            last_activity=? WHERE chat_id=?
        """, (phone, now, str(chat_id)))

        con.commit()
        con.close()

        send_message(
            chat_id,
            "مغسی جناب🥷🏻\n"
            "حال وقت ارسال درخواست خودتون به پشتیبانیه👨🏻‍💻\n"
            "پیام بعدی شما مستقیما برای پشتیبانی ارسال میشه و "
            "در اسرع وقت جواب داده خواهد شد🥷🏻"
        )
        return

    con.execute(
        "UPDATE users SET last_activity=? WHERE chat_id=?",
        (now, str(chat_id))
    )
    con.commit()
    con.close()

    save_message(chat_id, message_id, "user", text)

    # اگر مکالمه قبلا بسته شده باشد، پیام جدید نیاز به تایید مدیر دارد.
    con = db()
    con.execute("""
        UPDATE users SET status='new'
        WHERE chat_id=?
    """, (str(chat_id),))
    con.commit()
    con.close()


# ---------------- UPDATE PARSER ----------------

def extract_updates(data):
    """
    ساختارهای احتمالی پاسخ API را بررسی می‌کند.
    قبل از استفاده عمومی باید با خروجی واقعی getUpdates تطبیق داده شود.
    """
    if not isinstance(data, dict):
        return []

    result = data.get("data", data.get("result", data))

    if isinstance(result, list):
        return result

    if isinstance(result, dict):
        for key in ("updates", "messages", "items"):
            if isinstance(result.get(key), list):
                return result[key]

    return []


def handle_update(update):
    if not isinstance(update, dict):
        return

    message = (
        update.get("new_message")
        or update.get("message")
        or update.get("data", {}).get("new_message")
    )

    if not isinstance(message, dict):
        return

    chat = message.get("chat", {})
    chat_id = chat.get("chat_id") or message.get("chat_id")
    text = message.get("text")

    message_id = (
        message.get("message_id")
        or update.get("update_id")
        or ""
    )

    if not chat_id or not isinstance(text, str):
        return

    process_user_message(chat_id, text, message_id)


# ---------------- POLLING ----------------

poll_lock = threading.Lock()
polling_started = False


def poll_updates():
    offset = ""

    while True:
        try:
            if not poll_lock.acquire(blocking=False):
                time.sleep(2)
                continue

            try:
                payload = {}
                if offset:
                    payload["offset_id"] = offset

                response = rubika("getUpdates", payload)

                if not isinstance(response, dict):
                    time.sleep(3)
                    continue

                updates = extract_updates(response)

                for update in updates:
                    handle_update(update)

                result = response.get("data", response.get("result", {}))

                if isinstance(result, dict):
                    new_offset = result.get("next_offset_id")
                    if new_offset:
                        offset = new_offset

            finally:
                poll_lock.release()

        except Exception as error:
            print("Polling error:", error)

        time.sleep(2)


def start_polling():
    global polling_started

    if polling_started or not BOT_TOKEN:
        return

    polling_started = True

    thread = threading.Thread(
        target=poll_updates,
        daemon=True
    )
    thread.start()


# ---------------- AUTHENTICATION ----------------

def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("admin"):
            return jsonify({"ok": False, "error": "Unauthorized"}), 401
        return function(*args, **kwargs)
    return wrapper


@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = request.get_json(silent=True) or {}

    if not ADMIN_PASSWORD:
        return jsonify({"ok": False, "error": "ADMIN_PASSWORD_MISSING"}), 500

    if data.get("password") != ADMIN_PASSWORD:
        return jsonify({"ok": False, "error": "رمز عبور اشتباه است"}), 401

    session["admin"] = True
    return jsonify({"ok": True})


@app.route("/api/admin/logout", methods=["POST"])
@admin_required
def admin_logout():
    session.clear()
    return jsonify({"ok": True})


# ---------------- DASHBOARD API ----------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    return jsonify({"ok": True})


@app.route("/api/bot/status")
@admin_required
def bot_status():
    result = rubika("getMe")

    return jsonify({
        "configured": bool(BOT_TOKEN),
        "api": result
    })


@app.route("/api/users")
@admin_required
def users():
    con = db()
    rows = con.execute("""
        SELECT chat_id, full_name, phone, status,
        joined_at, last_activity, closed
        FROM users ORDER BY joined_at DESC
    """).fetchall()
    con.close()

    return jsonify([dict(row) for row in rows])


@app.route("/api/chats")
@admin_required
def chats():
    con = db()

    rows = con.execute("""
        SELECT
            u.chat_id,
            u.full_name,
            u.phone,
            u.status,
            u.joined_at,
            u.last_activity,
            COUNT(m.id) AS message_count,
            SUM(CASE WHEN m.is_read=0 AND m.sender='user'
                THEN 1 ELSE 0 END) AS unread
        FROM users u
        LEFT JOIN messages m ON m.chat_id=u.chat_id
        GROUP BY u.chat_id
        ORDER BY u.last_activity DESC
    """).fetchall()

    con.close()
    return jsonify([dict(row) for row in rows])


@app.route("/api/messages/<chat_id>")
@admin_required
def get_messages(chat_id):
    con = db()

    rows = con.execute("""
        SELECT * FROM messages
        WHERE chat_id=?
        ORDER BY id ASC
    """, (chat_id,)).fetchall()

    con.execute("""
        UPDATE messages SET is_read=1
        WHERE chat_id=? AND sender='user'
    """, (chat_id,))

    con.commit()
    con.close()

    return jsonify([dict(row) for row in rows])


@app.route("/api/reply", methods=["POST"])
@admin_required
def reply():
    data = request.get_json(silent=True) or {}

    chat_id = str(data.get("chat_id", ""))
    message = str(data.get("text", "")).strip()

    if not chat_id or not message:
        return jsonify({"ok": False, "error": "اطلاعات ناقص است"}), 400

    con = db()
    user = con.execute(
        "SELECT * FROM users WHERE chat_id=?",
        (chat_id,)
    ).fetchone()
    con.close()

    if not user:
        return jsonify({"ok": False, "error": "کاربر پیدا نشد"}), 404

    result = send_message(
        chat_id,
        "سلام دوباره جناب🫆\n"
        "پشتیبانی ما جواب شمارو داد!!!\n"
        "________________\n"
        f"{message}\n"
        "________________\n"
        "جواب خودتونو این پیام بنویسید🥶"
    )

    if result.get("ok") is False:
        return jsonify({"ok": False, "error": result}), 502

    save_message(
        chat_id,
        f"admin-{time.time_ns()}",
        "admin",
        message
    )

    con = db()
    con.execute("""
        UPDATE users SET status='answered',
        last_activity=? WHERE chat_id=?
    """, (datetime.now().isoformat(timespec="seconds"), chat_id))
    con.commit()
    con.close()

    return jsonify({"ok": True, "result": result})


@app.route("/api/chat/close", methods=["POST"])
@admin_required
def close_chat():
    data = request.get_json(silent=True) or {}
    chat_id = str(data.get("chat_id", ""))

    con = db()
    con.execute("""
        UPDATE users SET closed=1, status='closed'
        WHERE chat_id=?
    """, (chat_id,))
    con.commit()
    con.close()

    return jsonify({"ok": True})


@app.route("/api/chat/delete", methods=["POST"])
@admin_required
def delete_chat():
    data = request.get_json(silent=True) or {}

    if data.get("confirm") != "DELETE":
        return jsonify({"ok": False, "error": "تایید حذف لازم است"}), 400

    chat_id = str(data.get("chat_id", ""))

    con = db()
    con.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
    con.execute("DELETE FROM users WHERE chat_id=?", (chat_id,))
    con.commit()
    con.close()

    return jsonify({"ok": True})


@app.route("/api/stats")
@admin_required
def stats():
    con = db()

    total = con.execute(
        "SELECT COUNT(*) FROM users"
    ).fetchone()[0]

    opened = con.execute(
        "SELECT COUNT(*) FROM users WHERE closed=0"
    ).fetchone()[0]

    closed = con.execute(
        "SELECT COUNT(*) FROM users WHERE closed=1"
    ).fetchone()[0]

    con.close()

    return jsonify({
        "users": total,
        "open": opened,
        "closed": closed
    })


# ---------------- START ----------------

if __name__ == "__main__":
    start_polling()
    app.run(host="0.0.0.0", port=5000)


