import os
import json
import sqlite3
import secrets
import time
import random
import threading
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit, join_room, leave_room

BOT_TOKEN = os.environ.get("BOT_TOKEN", "8925665338:AAE2rAkAOcsuztiF44wWJtHjROW6uLirk0c")
SITE_URL = os.environ.get("RENDER_EXTERNAL_URL", "http://127.0.0.1:5000")

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)
app.config["SECRET_KEY"] = "mice_boxing_online_secret_2026"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

DB_PATH = "game_data.db"
COOLDOWN_SECONDS = 24 * 3600

# حالات الاتصال والمطابقة الحية في الذاكرة
ONLINE_USERS = {}       # game_id -> {"sid": sid, "username": ..., "rank_name": ...}
SID_TO_GAME_ID = {}     # sid -> game_id
MATCH_QUEUES = {
    "1v1": [],
    "ffa_20": [],
    "duo_20": [],
    "cs_4v4": []
}
ACTIVE_ROOMS = {}       # room_id -> {"mode": ..., "players": {game_id: state}}


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tg_id INTEGER UNIQUE,
            game_id TEXT UNIQUE,
            gmail TEXT UNIQUE,
            password TEXT,
            username TEXT,
            free_name_used INTEGER DEFAULT 0,
            points INTEGER DEFAULT 0,
            gems INTEGER DEFAULT 150,
            level INTEGER DEFAULT 1,
            xp INTEGER DEFAULT 0,
            rank_points INTEGER DEFAULT 0,
            last_btn1_at INTEGER DEFAULT 0,
            last_btn2_at INTEGER DEFAULT 0,
            equipped_glove TEXT DEFAULT 'glove_basic',
            equipped_skin TEXT DEFAULT 'skin_classic',
            equipped_banner TEXT DEFAULT 'banner_default',
            equipped_avatar TEXT DEFAULT 'avatar_default',
            equipped_shirt TEXT DEFAULT 'shirt_basic',
            equipped_pants TEXT DEFAULT 'pants_basic',
            equipped_shoes TEXT DEFAULT 'shoes_basic',
            equipped_head TEXT DEFAULT 'head_none',
            equipped_face TEXT DEFAULT 'face_none',
            owned_items TEXT DEFAULT 'glove_basic,skin_classic,banner_default,avatar_default,shirt_basic,pants_basic,shoes_basic,head_none,face_none,emote_wave',
            friends_json TEXT DEFAULT '[]',
            pending_requests_json TEXT DEFAULT '[]'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS reward_codes (
            code TEXT PRIMARY KEY,
            tg_id INTEGER,
            slot INTEGER,
            points_reward INTEGER,
            used INTEGER DEFAULT 0,
            created_at INTEGER,
            expires_at INTEGER
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS bot_sessions (
            tg_id INTEGER PRIMARY KEY,
            state TEXT,
            meta TEXT
        )
    """)
    conn.commit()
    conn.close()


init_db()

SHOP_CATALOG = {
    "skin_snow": {"name": "سكن الفأر القطبي", "slot": "skin", "price": 80},
    "skin_shadow": {"name": "سكن فأر الظل", "slot": "skin", "price": 100},
    "skin_gold": {"name": "سكن الفأر الذهبي", "slot": "skin", "price": 180},
    "glove_red": {"name": "قفازات اللهب", "slot": "glove", "price": 70},
    "glove_gold": {"name": "قفازات البطولة الذهبية", "slot": "glove", "price": 150},
    "shirt_red": {"name": "تريكو الملاكم الأحمر", "slot": "shirt", "price": 50},
    "shirt_blue": {"name": "تريكو البرق الأزرق", "slot": "shirt", "price": 50},
    "pants_dark": {"name": "سروال الحلبة الأسود", "slot": "pants", "price": 45},
    "pants_gold": {"name": "سروال الأبطال الذهبي", "slot": "pants", "price": 90},
    "shoes_speed": {"name": "حذاء السرعة", "slot": "shoes", "price": 60},
    "head_crown": {"name": "تاج الملك", "slot": "head", "price": 120},
    "head_band": {"name": "عصابة المقاتل", "slot": "head", "price": 40},
    "face_glasses": {"name": "نظارة القتال", "slot": "face", "price": 65},
    "emote_dance": {"name": "رقصة النصر", "slot": "emote", "price": 60},
    "emote_flex": {"name": "رقصة استعراض العضلات", "slot": "emote", "price": 80},
    "emote_spin": {"name": "رقصة الدوران السريع", "slot": "emote", "price": 100}
}


def generate_unique_game_id(cursor):
    while True:
        gid = str(random.randint(10000000, 99999999))
        cursor.execute("SELECT 1 FROM users WHERE game_id = ?", (gid,))
        if not cursor.fetchone():
            return gid


def get_rank_name(points):
    if points < 200:
        return "برونز III"
    elif points < 400:
        return "برونز II"
    elif points < 600:
        return "برونز I"
    elif points < 850:
        return "فضي"
    elif points < 1200:
        return "ذهبي"
    return "بطل الحلبة"


def ensure_tg_user(tg_id, first_name=""):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
    row = c.fetchone()
    if not row:
        gid = generate_unique_game_id(c)
        uname = first_name.strip() if first_name and first_name.strip() else f"ملاكم_{gid[-4:]}"
        c.execute("INSERT INTO users (tg_id, game_id, username) VALUES (?, ?, ?)", (tg_id, gid, uname))
        conn.commit()
        c.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        row = c.fetchone()
    conn.close()
    return dict(row)


def set_session(tg_id, state, meta=""):
    conn = get_conn()
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO bot_sessions (tg_id, state, meta) VALUES (?, ?, ?)", (tg_id, state, meta))
    conn.commit()
    conn.close()


def clear_session(tg_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM bot_sessions WHERE tg_id = ?", (tg_id,))
    conn.commit()
    conn.close()


def get_session(tg_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT state, meta FROM bot_sessions WHERE tg_id = ?", (tg_id,))
    row = c.fetchone()
    conn.close()
    return dict(row) if row else None


def main_menu_markup():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton("🎁 الحصول على نقاط (24 ساعة)", callback_data="menu_earn"),
        InlineKeyboardButton("💎 استبدال نقاطي", callback_data="menu_exchange"),
        InlineKeyboardButton("🛠️ الإبلاغ بمشاكل", callback_data="menu_report"),
        InlineKeyboardButton("🎮 الدخول للعبة", callback_data="menu_game_entry")
    )
    return kb


def send_main_menu(chat_id, tg_id, first_name="", edit_message_id=None):
    user = ensure_tg_user(tg_id, first_name)
    text = (
        f"أهلاً بك عزيزي في لعبة ملاكمة الفئران 🐭🥊\n"
        f"هذا ID حسابك داخل البوت: `{user['game_id']}`\n"
        f"نقاطك: *{user['points']}* | جواهرك: *{user['gems']}* 💎\n\n"
        f"اختر الزر الذي يناسبك في الأسفل 👇"
    )
    kb = main_menu_markup()
    if edit_message_id:
        try:
            bot.edit_message_text(text, chat_id, edit_message_id, parse_mode="Markdown", reply_markup=kb)
            return
        except Exception:
            pass
    bot.send_message(chat_id, text, parse_mode="Markdown", reply_markup=kb)


@bot.message_handler(commands=["start"])
def handle_start(message):
    clear_session(message.from_user.id)
    send_main_menu(message.chat.id, message.from_user.id, message.from_user.first_name or "")


@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    tg_id = call.from_user.id
    chat_id = call.message.chat.id
    msg_id = call.message.message_id
    data = call.data
    user = ensure_tg_user(tg_id, call.from_user.first_name or "")

    if data == "back_main":
        clear_session(tg_id)
        send_main_menu(chat_id, tg_id, call.from_user.first_name or "", edit_message_id=msg_id)
        bot.answer_callback_query(call.id)
        return

    if data == "menu_earn":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("🔗 رابط النقاط الأول (20 - 35 نقطة)", callback_data="earn_slot_1"),
            InlineKeyboardButton("⚡ رابط النقاط الثاني (20 - 35 نقطة)", callback_data="earn_slot_2"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text(
            "اختر أحد الزرين للحصول على نقاط متغيرة (من 20 إلى 35 نقطة) 🎁\n"
            "كل زر متاح مرة واحدة فقط كل 24 ساعة ⏳",
            chat_id, msg_id, reply_markup=kb
        )
        bot.answer_callback_query(call.id)
        return

    if data in ["earn_slot_1", "earn_slot_2"]:
        slot = 1 if data == "earn_slot_1" else 2
        last_ts = user["last_btn1_at"] if slot == 1 else user["last_btn2_at"]
        now = int(time.time())
        remaining = (last_ts + COOLDOWN_SECONDS) - now

        if last_ts > 0 and remaining > 0:
            hours = remaining // 3600
            minutes = (remaining % 3600) // 60
            bot.answer_callback_query(call.id, f"هذا الزر متاح بعد {hours} ساعة و {minutes} دقيقة ⏳", show_alert=True)
            return

        reward_pts = random.randint(20, 35)
        code = f"PT-{secrets.token_hex(3).upper()}"
        expires_at = now + 900

        conn = get_conn()
        c = conn.cursor()
        c.execute("""
            INSERT OR REPLACE INTO reward_codes (code, tg_id, slot, points_reward, used, created_at, expires_at)
            VALUES (?, ?, ?, ?, 0, ?, ?)
        """, (code, tg_id, slot, reward_pts, now, expires_at))
        conn.commit()
        conn.close()

        set_session(tg_id, "awaiting_reward_code", f"{slot}:{code}:{reward_pts}")
        page_url = f"{SITE_URL}/claim?slot={slot}"

        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("🌐 فتح صفحة اختصار الرابط", url=page_url),
            InlineKeyboardButton("🔙 رجوع", callback_data="menu_earn")
        )
        bot.edit_message_text(
            "اختصر رابط للحصول على جواهر فري فاير 💎🔥\n\n"
            "1️⃣ ادخل إلى الصفحة وأدخل **ID حسابك في تيليغرام** واضغط إرسال.\n"
            "2️⃣ الصفحة تطلب الكود من البوت، والبوت يرسل لك الكود هنا لتنسخه وتضعه في البوت.\n"
            f"3️⃣ ستحصل على *{reward_pts} نقطة* فوراً 🎯",
            chat_id, msg_id, parse_mode="Markdown", reply_markup=kb
        )
        bot.answer_callback_query(call.id)
        return

    if data == "menu_exchange":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("💎 40 نقطة = 20 جوهرة", callback_data="exch_40_20"),
            InlineKeyboardButton("💎 70 نقطة = 45 جوهرة", callback_data="exch_70_45"),
            InlineKeyboardButton("💎 100 نقطة = 120 جوهرة", callback_data="exch_100_120"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text(
            f"رصيدك الحالي: *{user['points']} نقطة* 🎁\n"
            "اختر باقة الاستبدال لتحويل النقاط إلى جواهر داخل اللعبة:",
            chat_id, msg_id, parse_mode="Markdown", reply_markup=kb
        )
        bot.answer_callback_query(call.id)
        return

    if data.startswith("exch_"):
        _, pts_str, gems_str = data.split("_")
        req_pts = int(pts_str)
        give_gems = int(gems_str)

        if user["points"] < req_pts:
            bot.answer_callback_query(call.id, f"نقاطك غير كافية ({user['points']}/{req_pts}) ❌", show_alert=True)
            return

        set_session(tg_id, "awaiting_game_id_exchange", f"{req_pts}:{give_gems}")
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(InlineKeyboardButton("🔙 رجوع", callback_data="menu_exchange"))
        bot.edit_message_text(
            f"استبدال *{req_pts} نقطة* مقابل *{give_gems} جوهرة* 💎\n"
            "أرسل الآن **ID حسابك داخل اللعبة**:",
            chat_id, msg_id, parse_mode="Markdown", reply_markup=kb
        )
        bot.answer_callback_query(call.id)
        return

    if data == "menu_report":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("📩 مراسلة الدعم (@raouf100K)", url="https://t.me/raouf100K"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text("الإبلاغ بمشاكل 🛠️\nتواصل مع المطور مباشرة:", chat_id, msg_id, reply_markup=kb)
        bot.answer_callback_query(call.id)
        return

    if data == "menu_game_entry":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("🕹️ اللعب", url=SITE_URL),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text("الدخول للعبة 🎮\nاضغط على زر اللعب:", chat_id, msg_id, reply_markup=kb)
        bot.answer_callback_query(call.id)
        return
@bot.message_handler(func=lambda m: True)
def handle_text_inputs(message):
    tg_id = message.from_user.id
    text = (message.text or "").strip()
    session = get_session(tg_id)
    if not session:
        return

    state = session["state"]
    meta = session["meta"]

    if state == "awaiting_reward_code":
        slot, expected_code, reward_pts = meta.split(":")
        slot = int(slot)
        reward_pts = int(reward_pts)
        now = int(time.time())

        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT * FROM reward_codes WHERE code = ? AND tg_id = ?", (text.upper(), tg_id))
        row = c.fetchone()

        if not row or text.upper() != expected_code:
            conn.close()
            bot.reply_to(message, "الكود غير صحيح ❌")
            return
        if row["used"] == 1 or now > row["expires_at"]:
            conn.close()
            bot.reply_to(message, "الكود مستخدم أو منتهي الصلاحية ⚠️")
            return

        col = "last_btn1_at" if slot == 1 else "last_btn2_at"
        c.execute("UPDATE reward_codes SET used = 1 WHERE code = ?", (expected_code,))
        c.execute(f"UPDATE users SET points = points + ?, {col} = ? WHERE tg_id = ?", (reward_pts, now, tg_id))
        conn.commit()
        conn.close()

        clear_session(tg_id)
        bot.reply_to(message, f"حصلت على *{reward_pts} نقطة* بنجاح 🎉", parse_mode="Markdown")
        send_main_menu(message.chat.id, tg_id, message.from_user.first_name or "")
        return

    if state == "awaiting_game_id_exchange":
        req_pts, give_gems = map(int, meta.split(":"))
        entered_game_id = text
        if not entered_game_id.isdigit():
            bot.reply_to(message, "أدخل ID حسابك في اللعبة بالأرقام فقط ❌")
            return

        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        u = c.fetchone()
        if not u or u["points"] < req_pts:
            conn.close()
            clear_session(tg_id)
            bot.reply_to(message, "نقاطك غير كافية ❌")
            return

        c.execute("SELECT * FROM users WHERE game_id = ?", (entered_game_id,))
        target = c.fetchone()
        if not target:
            conn.close()
            bot.reply_to(message, "لا يوجد حساب في اللعبة بهذا الـ ID ❌ تأكد من الـ ID داخل اللعبة.")
            return

        c.execute("UPDATE users SET points = points - ? WHERE tg_id = ?", (req_pts, tg_id))
        c.execute("UPDATE users SET gems = gems + ? WHERE game_id = ?", (give_gems, entered_game_id))
        conn.commit()
        conn.close()
        clear_session(tg_id)

        bot.reply_to(
            message,
            f"تم الاستبدال بنجاح 100% ✅\nأُضيفت *{give_gems} جوهرة* 💎 إلى حساب اللعبة `{entered_game_id}`.",
            parse_mode="Markdown"
        )
        send_main_menu(message.chat.id, tg_id, message.from_user.first_name or "")
        return


@app.route("/")
def game_home():
    return render_template("index.html")


@app.route("/claim")
def claim_page():
    slot = request.args.get("slot", "1")
    return f"""
    <!DOCTYPE html>
    <html lang="ar" dir="rtl">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>تأكيد النقاط</title>
      <style>
        body {{ background:#0b1020; color:#fff; font-family:sans-serif; text-align:center; padding:30px 16px; }}
        .box {{ max-width:420px; margin:auto; background:#141c33; padding:24px; border-radius:16px; }}
        input {{ width:100%; padding:12px; margin:12px 0; border-radius:10px; border:1px solid #38497a; background:#0b1020; color:#fff; }}
        button {{ width:100%; padding:12px; border-radius:10px; border:none; background:#f59e0b; color:#000; font-weight:bold; }}
        .code-box {{ margin-top:16px; padding:14px; border:2px dashed #22c55e; border-radius:12px; color:#4ade80; font-size:22px; display:none; }}
      </style>
    </head>
    <body>
      <div class="box">
        <h2>🎁 اختصار رابط للحصول على جواهر فري فاير</h2>
        <input type="text" id="tgIdInput" placeholder="أدخل ID حسابك في تيليغرام" />
        <button onclick="requestCode()">إرسال وطلب الكود من البوت</button>
        <div id="codeResult" class="code-box"></div>
      </div>
      <script>
        async function requestCode() {{
          const tg_id = document.getElementById("tgIdInput").value.trim();
          const res = await fetch("/api/request_reward_code", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ tg_id, slot: {slot} }})
          }});
          const data = await res.json();
          if (!res.ok) return alert(data.error || "خطأ");
          const box = document.getElementById("codeResult");
          box.style.display = "block";
          box.innerHTML = "الكود: <b>" + data.code + "</b>";
        }}
      </script>
    </body>
    </html>
    """


@app.route("/api/request_reward_code", methods=["POST"])
def api_request_reward_code():
    data = request.json or {}
    tg_id_str = str(data.get("tg_id", "")).strip()
    if not tg_id_str.isdigit():
        return jsonify({"error": "ID تيليغرام غير صحيح"}), 400
    tg_id = int(tg_id_str)
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT code, points_reward FROM reward_codes WHERE tg_id = ? AND used = 0 AND expires_at > ? ORDER BY created_at DESC LIMIT 1",
        (tg_id, int(time.time()))
    )
    row = c.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "اطلب الرابط أولاً من البوت"}), 404
    try:
        bot.send_message(tg_id, f"كودك هو: `{row['code']}`\nانسخه وأرسله هنا في البوت.", parse_mode="Markdown")
    except Exception:
        pass
    return jsonify({"code": row["code"], "points_reward": row["points_reward"]})


def serialize_user(row):
    friends_ids = json.loads(row["friends_json"] or "[]")
    req_ids = json.loads(row["pending_requests_json"] or "[]")

    conn = get_conn()
    c = conn.cursor()
    friends_data = []
    for fid in friends_ids:
        c.execute("SELECT game_id, username, level, rank_points FROM users WHERE game_id = ?", (fid,))
        fr = c.fetchone()
        if fr:
            friends_data.append({
                "game_id": fr["game_id"],
                "username": fr["username"],
                "level": fr["level"],
                "rank_name": get_rank_name(fr["rank_points"]),
                "online": fr["game_id"] in ONLINE_USERS
            })

    reqs_data = []
    for rid in req_ids:
        c.execute("SELECT game_id, username, level, rank_points FROM users WHERE game_id = ?", (rid,))
        rr = c.fetchone()
        if rr:
            reqs_data.append({
                "game_id": rr["game_id"],
                "username": rr["username"],
                "level": rr["level"],
                "rank_name": get_rank_name(rr["rank_points"])
            })
    conn.close()

    return {
        "game_id": row["game_id"],
        "gmail": row["gmail"],
        "username": row["username"],
        "free_name_used": bool(row["free_name_used"]),
        "points": row["points"],
        "gems": row["gems"],
        "level": row["level"],
        "xp": row["xp"],
        "rank_points": row["rank_points"],
        "rank_name": get_rank_name(row["rank_points"]),
        "glove": row["equipped_glove"],
        "skin": row["equipped_skin"],
        "banner": row["equipped_banner"],
        "avatar": row["equipped_avatar"],
        "shirt": row["equipped_shirt"],
        "pants": row["equipped_pants"],
        "shoes": row["equipped_shoes"],
        "head": row["equipped_head"],
        "face": row["equipped_face"],
        "owned": row["owned_items"].split(",") if row["owned_items"] else [],
        "friends": friends_data,
        "requests": reqs_data
    }


@app.route("/api/auth/enter", methods=["POST"])
def auth_enter():
    data = request.json or {}
    gmail = str(data.get("gmail", "")).strip().lower()
    password = str(data.get("password", "")).strip()
    username = str(data.get("username", "")).strip()

    if "@gmail.com" not in gmail:
        return jsonify({"error": "أدخل بريد Gmail صحيح"}), 400
    if len(password) < 4:
        return jsonify({"error": "كلمة المرور قصيرة (4 أحرف على الأقل)"}), 400

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE gmail = ?", (gmail,))
    row = c.fetchone()

    if row:
        if row["password"] != password:
            conn.close()
            return jsonify({"error": "كلمة المرور خطأ"}), 401
        if username:
            c.execute("UPDATE users SET username = ? WHERE gmail = ?", (username, gmail))
            conn.commit()
            c.execute("SELECT * FROM users WHERE gmail = ?", (gmail,))
            row = c.fetchone()
        user_dict = serialize_user(dict(row))
        conn.close()
        return jsonify({"user": user_dict, "catalog": SHOP_CATALOG})

    if not username:
        conn.close()
        return jsonify({"error": "اكتب اسمك داخل اللعبة لإنشاء الحساب"}), 400

    gid = generate_unique_game_id(c)
    c.execute(
        "INSERT INTO users (game_id, gmail, password, username, gems) VALUES (?, ?, ?, ?, 150)",
        (gid, gmail, password, username)
    )
    conn.commit()
    c.execute("SELECT * FROM users WHERE gmail = ?", (gmail,))
    user_dict = serialize_user(dict(c.fetchone()))
    conn.close()
    return jsonify({"user": user_dict, "catalog": SHOP_CATALOG})


@app.route("/api/shop/buy_or_equip", methods=["POST"])
def buy_or_equip():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    slot = str(data.get("slot", "")).strip()
    item_id = str(data.get("item_id", "")).strip()

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "الحساب غير موجود"}), 404

    owned = row["owned_items"].split(",") if row["owned_items"] else []
    gems = int(row["gems"])

    if item_id not in owned:
        item_info = SHOP_CATALOG.get(item_id)
        if not item_info:
            conn.close()
            return jsonify({"error": "العنصر غير متوفر"}), 400
        if gems < item_info["price"]:
            conn.close()
            return jsonify({"error": f"جواهرك غير كافية ({gems}/{item_info['price']} 💎)"}), 400
        gems -= item_info["price"]
        owned.append(item_id)
        c.execute("UPDATE users SET gems = ?, owned_items = ? WHERE game_id = ?", (gems, ",".join(owned), game_id))

    slot_cols = {
        "glove": "equipped_glove",
        "skin": "equipped_skin",
        "banner": "equipped_banner",
        "avatar": "equipped_avatar",
        "shirt": "equipped_shirt",
        "pants": "equipped_pants",
        "shoes": "equipped_shoes",
        "head": "equipped_head",
        "face": "equipped_face"
    }
    if slot in slot_cols:
        c.execute(f"UPDATE users SET {slot_cols[slot]} = ? WHERE game_id = ?", (item_id, game_id))

    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = serialize_user(dict(c.fetchone()))
    conn.close()
    return jsonify({"user": updated})


@app.route("/api/user/rename", methods=["POST"])
def rename_user():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    new_name = str(data.get("username", "")).strip()
    if len(new_name) < 2 or len(new_name) > 18:
        return jsonify({"error": "الاسم بين 2 و 18 حرفاً"}), 400

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "الحساب غير موجود"}), 404

    if int(row["free_name_used"]) == 0:
        c.execute("UPDATE users SET username = ?, free_name_used = 1 WHERE game_id = ?", (new_name, game_id))
    else:
        if int(row["gems"]) < 120:
            conn.close()
            return jsonify({"error": "تغيير الاسم يكلف 120 جوهرة 💎"}), 400
        c.execute("UPDATE users SET username = ?, gems = gems - 120 WHERE game_id = ?", (new_name, game_id))

    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = serialize_user(dict(c.fetchone()))
    conn.close()
    return jsonify({"user": updated})


@app.route("/api/friends/action", methods=["POST"])
def friends_action():
    data = request.json or {}
    my_id = str(data.get("game_id", "")).strip()
    target_id = str(data.get("target_id", "")).strip()
    action = str(data.get("action", "")).strip()

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE game_id = ?", (my_id,))
    me = c.fetchone()
    c.execute("SELECT * FROM users WHERE game_id = ?", (target_id,))
    target = c.fetchone()

    if not me or not target or my_id == target_id:
        conn.close()
        return jsonify({"error": "ID اللاعب غير موجود"}), 404

    if action == "search":
        conn.close()
        return jsonify({
            "player": {
                "game_id": target["game_id"],
                "username": target["username"],
                "level": target["level"],
                "rank_name": get_rank_name(target["rank_points"]),
                "online": target["game_id"] in ONLINE_USERS
            }
        })

    if action == "send_request":
        t_reqs = json.loads(target["pending_requests_json"] or "[]")
        t_friends = json.loads(target["friends_json"] or "[]")
        if my_id not in t_reqs and my_id not in t_friends:
            t_reqs.append(my_id)
            c.execute("UPDATE users SET pending_requests_json = ? WHERE game_id = ?", (json.dumps(t_reqs), target_id))
            conn.commit()
        conn.close()
        return jsonify({"status": "sent"})

    if action in ["accept", "reject"]:
        my_reqs = json.loads(me["pending_requests_json"] or "[]")
        my_friends = json.loads(me["friends_json"] or "[]")
        t_friends = json.loads(target["friends_json"] or "[]")
        if target_id in my_reqs:
            my_reqs.remove(target_id)
        if action == "accept":
            if target_id not in my_friends:
                my_friends.append(target_id)
            if my_id not in t_friends:
                t_friends.append(my_id)
            c.execute("UPDATE users SET friends_json = ? WHERE game_id = ?", (json.dumps(t_friends), target_id))
        c.execute(
            "UPDATE users SET pending_requests_json = ?, friends_json = ? WHERE game_id = ?",
            (json.dumps(my_reqs), json.dumps(my_friends), my_id)
        )
        conn.commit()
        c.execute("SELECT * FROM users WHERE game_id = ?", (my_id,))
        updated = serialize_user(dict(c.fetchone()))
        conn.close()
        return jsonify({"user": updated})

    conn.close()
    return jsonify({"error": "عملية غير معروفة"}), 400


@app.route("/api/match/result", methods=["POST"])
def match_result():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    mode = str(data.get("mode", "")).strip()
    won = bool(data.get("won", False))

    xp_gain = 50 if won else 15
    rank_delta = 25 if (mode in ["ffa_20", "cs_4v4"] and won) else (-15 if mode in ["ffa_20", "cs_4v4"] else 0)

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "الحساب غير موجود"}), 404

    new_xp = row["xp"] + xp_gain
    new_level = row["level"]
    while new_xp >= new_level * 100:
        new_xp -= new_level * 100
        new_level += 1
    new_rank = max(0, row["rank_points"] + rank_delta)
    c.execute("UPDATE users SET xp = ?, level = ?, rank_points = ? WHERE game_id = ?", (new_xp, new_level, new_rank, game_id))
    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = serialize_user(dict(c.fetchone()))
    conn.close()
    return jsonify({"user": updated})


# ================= أحداث SocketIO للعب الأونلاين الحقيقي =================

@socketio.on("register_online")
def on_register_online(data):
    gid = str(data.get("game_id", "")).strip()
    if not gid:
        return
    ONLINE_USERS[gid] = {
        "sid": request.sid,
        "username": data.get("username", "ملاكم"),
        "appearance": data.get("appearance", {})
    }
    SID_TO_GAME_ID[request.sid] = gid
    emit("online_count", {"count": len(ONLINE_USERS)}, broadcast=True)


@socketio.on("join_matchmaking")
def on_join_matchmaking(data):
    gid = str(data.get("game_id", "")).strip()
    mode = str(data.get("mode", "1v1")).strip()
    if mode not in MATCH_QUEUES:
        mode = "1v1"

    for q in MATCH_QUEUES.values():
        if gid in q:
            q.remove(gid)

    queue = MATCH_QUEUES[mode]
    queue.append(gid)

    # عندما يتوفر لاعبان حقيقيان في الطابور تبدأ المباراة الأونلاين فوراً
    if len(queue) >= 2:
        p1_id = queue.pop(0)
        p2_id = queue.pop(0)
        p1_info = ONLINE_USERS.get(p1_id)
        p2_info = ONLINE_USERS.get(p2_id)
        if p1_info and p2_info:
            room_id = f"room_{secrets.token_hex(4)}"
            ACTIVE_ROOMS[room_id] = {"mode": mode, "players": [p1_id, p2_id]}
            join_room(room_id, sid=p1_info["sid"])
            join_room(room_id, sid=p2_info["sid"])

            payload = {
                "room_id": room_id,
                "mode": mode,
                "players": [
                    {"game_id": p1_id, "username": p1_info["username"], "x": 180, "appearance": p1_info["appearance"]},
                    {"game_id": p2_id, "username": p2_info["username"], "x": 520, "appearance": p2_info["appearance"]}
                ]
            }
            socketio.emit("match_found", payload, room=room_id)


@socketio.on("cancel_matchmaking")
def on_cancel_matchmaking(data):
    gid = str(data.get("game_id", "")).strip()
    for q in MATCH_QUEUES.values():
        if gid in q:
            q.remove(gid)


@socketio.on("player_sync")
def on_player_sync(data):
    room_id = data.get("room_id")
    if room_id:
        emit("opponent_sync", data, room=room_id, include_self=False)


@socketio.on("player_hit")
def on_player_hit(data):
    room_id = data.get("room_id")
    if room_id:
        emit("opponent_hit", data, room=room_id, include_self=False)


@socketio.on("invite_friend")
def on_invite_friend(data):
    target_id = str(data.get("target_id", "")).strip()
    from_user = data.get("from_username", "صديقك")
    from_id = data.get("from_id", "")
    target = ONLINE_USERS.get(target_id)
    if target:
        socketio.emit("team_invite", {"from_username": from_user, "from_id": from_id}, room=target["sid"])


@socketio.on("disconnect")
def on_disconnect():
    gid = SID_TO_GAME_ID.pop(request.sid, None)
    if gid:
        ONLINE_USERS.pop(gid, None)
        for q in MATCH_QUEUES.values():
            if gid in q:
                q.remove(gid)
        emit("online_count", {"count": len(ONLINE_USERS)}, broadcast=True)


def run_bot():
    if BOT_TOKEN:
        bot.infinity_polling(skip_pending=True, timeout=20)


threading.Thread(target=run_bot, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    socketio.run(app, host="0.0.0.0", port=port, allow_unsafe_werkzeug=True)
  
