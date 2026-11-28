import os
import sqlite3
import secrets
import time
import random
import threading
import telebot
from telebot.types import InlineKeyboardMarkup
from flask import Flask, render_template, request, jsonify

BOT_TOKEN = os.environ.get("BOT_TOKEN", "8925665338:AAE2rAkAOcsuztiF44wWJtHjROW6uLirk0c")
SITE_URL = os.environ.get("RENDER_EXTERNAL_URL", "http://127.0.0.1:5000")
SUPPORT_USERNAME = "@raouf100K"

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

DB_PATH = "game_data.db"
COOLDOWN_SECONDS = 24 * 3600

GAME_SHOP = {
    "skin_crimson": {"slot": "skin", "name": "سكن الفأر القرمزي", "price": 80},
    "skin_cyber": {"slot": "skin", "name": "سكن الفأر السايبري", "price": 140},
    "glove_flame": {"slot": "glove", "name": "قفازات اللهب", "price": 70},
    "glove_titan": {"slot": "glove", "name": "قفازات التيتان", "price": 130},
    "shirt_pro": {"slot": "shirt", "name": "تريكو الأبطال", "price": 50},
    "pants_pro": {"slot": "pants", "name": "سروال الحلبة", "price": 50},
    "shoes_pro": {"slot": "shoes", "name": "حذاء الوثب", "price": 60},
    "head_crown": {"slot": "head", "name": "تاج الحلبة", "price": 90},
    "face_visor": {"slot": "face", "name": "قناع القتال", "price": 75},
    "dance_hiphop": {"slot": "dance", "name": "رقصة الهيب هوب", "price": 65},
    "dance_victory": {"slot": "dance", "name": "رقصة النصر", "price": 95}
}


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
            email TEXT UNIQUE,
            password TEXT,
            username TEXT,
            free_name_used INTEGER DEFAULT 0,
            points INTEGER DEFAULT 0,
            gems INTEGER DEFAULT 100,
            level INTEGER DEFAULT 1,
            xp INTEGER DEFAULT 0,
            rank_points INTEGER DEFAULT 0,
            last_seen INTEGER DEFAULT 0,
            last_btn1_at INTEGER DEFAULT 0,
            last_btn2_at INTEGER DEFAULT 0,
            equipped_skin TEXT DEFAULT 'skin_classic',
            equipped_glove TEXT DEFAULT 'glove_basic',
            equipped_shirt TEXT DEFAULT 'shirt_basic',
            equipped_pants TEXT DEFAULT 'pants_basic',
            equipped_shoes TEXT DEFAULT 'shoes_basic',
            equipped_head TEXT DEFAULT 'head_none',
            equipped_face TEXT DEFAULT 'face_none',
            equipped_dance TEXT DEFAULT 'dance_wave',
            owned_items TEXT DEFAULT 'skin_classic,glove_basic,shirt_basic,pants_basic,shoes_basic,head_none,face_none,dance_wave'
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS friend_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_game_id TEXT,
            to_game_id TEXT,
            status TEXT DEFAULT 'pending',
            created_at INTEGER
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS friendships (
            user_game_id TEXT,
            friend_game_id TEXT,
            PRIMARY KEY (user_game_id, friend_game_id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS team_invites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_game_id TEXT,
            to_game_id TEXT,
            mode TEXT,
            status TEXT DEFAULT 'pending',
            created_at INTEGER
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS matchmaking_queue (
            game_id TEXT PRIMARY KEY,
            username TEXT,
            mode TEXT,
            joined_at INTEGER,
            room_id TEXT DEFAULT ''
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS live_rooms (
            room_id TEXT PRIMARY KEY,
            mode TEXT,
            created_at INTEGER,
            player1_id TEXT,
            player1_name TEXT,
            player1_x REAL DEFAULT 180,
            player1_y REAL DEFAULT 0,
            player1_hp INTEGER DEFAULT 100,
            player1_dir INTEGER DEFAULT 1,
            player1_punch INTEGER DEFAULT 0,
            player1_dance INTEGER DEFAULT 0,
            player2_id TEXT,
            player2_name TEXT,
            player2_x REAL DEFAULT 520,
            player2_y REAL DEFAULT 0,
            player2_hp INTEGER DEFAULT 100,
            player2_dir INTEGER DEFAULT -1,
            player2_punch INTEGER DEFAULT 0,
            player2_dance INTEGER DEFAULT 0,
            winner_id TEXT DEFAULT ''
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


def generate_unique_game_id(cursor):
    while True:
        gid = str(random.randint(10000000, 99999999))
        cursor.execute("SELECT 1 FROM users WHERE game_id = ?", (gid,))
        if not cursor.fetchone():
            return gid


def ensure_tg_user(tg_id, first_name=""):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
    row = c.fetchone()
    now = int(time.time())
    if not row:
        gid = generate_unique_game_id(c)
        uname = first_name.strip() if first_name and first_name.strip() else f"ملاكم_{gid[-4:]}"
        c.execute(
            "INSERT INTO users (tg_id, game_id, username, last_seen) VALUES (?, ?, ?, ?)",
            (tg_id, gid, uname, now)
        )
        conn.commit()
        c.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        row = c.fetchone()
    conn.close()
    return dict(row)


def set_session(tg_id, state, meta=""):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "INSERT OR REPLACE INTO bot_sessions (tg_id, state, meta) VALUES (?, ?, ?)",
        (tg_id, state, meta)
    )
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


def main_menu_markup():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton("🎁 الحصول على نقاط (كل 24 ساعة)", callback_data="menu_earn"),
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
        f"النقاط: *{user['points']}* | الجواهر: *{user['gems']}* | المستوى: *{user['level']}* | التصنيف: *{get_rank_name(user['rank_points'])}*\n\n"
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
            InlineKeyboardButton("🔗 زر النقاط الأول (20 - 35 نقطة)", callback_data="earn_slot_1"),
            InlineKeyboardButton("⚡ زر النقاط الثاني (20 - 35 نقطة)", callback_data="earn_slot_2"),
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
            bot.answer_callback_query(
                call.id,
                f"هذا الزر متاح بعد {hours} ساعة و {minutes} دقيقة ⏳",
                show_alert=True
            )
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
            "2️⃣ اطلب الكود من البوت، انسخه، ضعه في الصفحة ثم أرسله هنا في البوت.\n"
            f"3️⃣ ستحصل على *{reward_pts} نقطة* فوراً داخل البوت 🎯",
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
            f"رصيدك الحالي: *{user['points']} نقطة* | *{user['gems']} جوهرة* 💎\n\n"
            "اختر باقة الاستبدال:",
            chat_id, msg_id, parse_mode="Markdown", reply_markup=kb
        )
        bot.answer_callback_query(call.id)
        return

    if data.startswith("exch_"):
        _, pts_str, gems_str = data.split("_")
        req_pts = int(pts_str)
        give_gems = int(gems_str)

        if user["points"] < req_pts:
            bot.answer_callback_query(
                call.id,
                f"نقاطك غير كافية ({user['points']}/{req_pts} نقطة) ❌",
                show_alert=True
            )
            return

        set_session(tg_id, "awaiting_game_id_exchange", f"{req_pts}:{give_gems}")
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(InlineKeyboardButton("🔙 رجوع", callback_data="menu_exchange"))
        bot.edit_message_text(
            f"استبدال *{req_pts} نقطة* مقابل *{give_gems} جوهرة* 💎\n\n"
            "أرسل الآن **ID حسابك داخل اللعبة** (وليس ID البوت):",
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
        bot.edit_message_text(
            "الإبلاغ بمشاكل 🛠️\nاضغط على الزر بالأسفل للتوجه مباشرة للدردشة معي:",
            chat_id, msg_id, reply_markup=kb
        )
        bot.answer_callback_query(call.id)
        return

    if data == "menu_game_entry":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("🕹️ اللعب", url=SITE_URL),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text(
            "الدخول للعبة 🎮\nاضغط على زر اللعب لفتح صفحة اللعبة:",
            chat_id, msg_id, reply_markup=kb
        )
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
        parts = meta.split(":")
        slot = int(parts[0])
        expected_code = parts[1]
        reward_pts = int(parts[2])
        now = int(time.time())

        conn = get_conn()
        c = conn.cursor()
        c.execute("SELECT * FROM reward_codes WHERE code = ? AND tg_id = ?", (text.upper(), tg_id))
        row = c.fetchone()

        if not row or text.upper() != expected_code:
            conn.close()
            bot.reply_to(message, "الكود غير صحيح ❌ أعد إرسال الكود الصحيح.")
            return
        if row["used"] == 1:
            conn.close()
            bot.reply_to(message, "تم استخدام هذا الكود مسبقاً ⚠️")
            return
        if now > row["expires_at"]:
            conn.close()
            bot.reply_to(message, "انتهت صلاحية الكود ⏳ اطلب رابطاً جديداً.")
            return

        col = "last_btn1_at" if slot == 1 else "last_btn2_at"
        c.execute("UPDATE reward_codes SET used = 1 WHERE code = ?", (expected_code,))
        c.execute(f"UPDATE users SET points = points + ?, {col} = ? WHERE tg_id = ?", (reward_pts, now, tg_id))
        conn.commit()
        conn.close()

        clear_session(tg_id)
        bot.reply_to(message, f"تم التحقق بنجاح 🎉 حصلت على *{reward_pts} نقطة* وأصبح الزر مقفلاً لمدة 24 ساعة.", parse_mode="Markdown")
        send_main_menu(message.chat.id, tg_id, message.from_user.first_name or "")
        return

    if state == "awaiting_game_id_exchange":
        req_pts, give_gems = map(int, meta.split(":"))
        entered_game_id = text

        if not entered_game_id.isdigit() or len(entered_game_id) < 4:
            bot.reply_to(message, "أدخل ID صحيح لحسابك في اللعبة (أرقام فقط) ❌")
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

        c.execute("SELECT id, game_id FROM users WHERE game_id = ?", (entered_game_id,))
        target = c.fetchone()

        if target:
            c.execute("UPDATE users SET points = points - ? WHERE tg_id = ?", (req_pts, tg_id))
            c.execute("UPDATE users SET gems = gems + ? WHERE game_id = ?", (give_gems, entered_game_id))
        else:
            c.execute("UPDATE users SET points = points - ?, gems = gems + ? WHERE tg_id = ?", (req_pts, give_gems, tg_id))

        conn.commit()
        conn.close()
        clear_session(tg_id)

        bot.reply_to(
            message,
            f"تم الاستبدال بنجاح 100% ✅\n"
            f"خصم *{req_pts} نقطة* وإضافة *{give_gems} جوهرة* 💎 لحساب اللعبة (`{entered_game_id}`).",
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
      <title>تأكيد النقاط - ملاكمة الفئران</title>
      <style>
        body {{ background:#0b1020; color:#fff; font-family:sans-serif; text-align:center; padding:30px 16px; }}
        .box {{ max-width:420px; margin:auto; background:#141c33; padding:24px; border-radius:16px; border:1px solid #29365c; }}
        input {{ width:100%; padding:12px; margin:12px 0; border-radius:10px; border:1px solid #38497a; background:#0b1020; color:#fff; font-size:16px; }}
        button {{ width:100%; padding:12px; border-radius:10px; border:none; background:#f59e0b; color:#000; font-weight:bold; font-size:16px; cursor:pointer; }}
        .code-box {{ margin-top:16px; padding:14px; border:2px dashed #22c55e; border-radius:12px; color:#4ade80; font-size:22px; display:none; }}
      </style>
    </head>
    <body>
      <div class="box">
        <h2>🎁 اختصار رابط للحصول على جواهر فري فاير</h2>
        <p>الزر رقم: <b>{slot}</b></p>
        <input type="text" id="tgIdInput" placeholder="أدخل ID حسابك في تيليغرام" />
        <button onclick="requestCode()">إرسال وطلب الكود من البوت</button>
        <div id="codeResult" class="code-box"></div>
      </div>
      <script>
        async function requestCode() {{
          const tg_id = document.getElementById("tgIdInput").value.trim();
          if (!tg_id) return alert("أدخل ID حسابك في تيليغرام");
          const res = await fetch("/api/request_reward_code", {{
            method: "POST",
            headers: {{ "Content-Type": "application/json" }},
            body: JSON.stringify({{ tg_id, slot: {slot} }})
          }});
          const data = await res.json();
          if (!res.ok) return alert(data.error || "تعذر جلب الكود");
          const box = document.getElementById("codeResult");
          box.style.display = "block";
          box.innerHTML = "الكود: <b>" + data.code + "</b><br><small>انسخه وضعه في البوت للحصول على " + data.points_reward + " نقطة</small>";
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
        return jsonify({"error": "ID تيليغرام يجب أن يكون أرقاماً"}), 400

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
        return jsonify({"error": "اطلب الرابط أولاً من داخل البوت ثم أدخل الـ ID هنا"}), 404

    try:
        bot.send_message(
            tg_id,
            f"تم طلب الكود من الصفحة ✅\nانسخ هذا الكود وضعه هنا في البوت:\n`{row['code']}`\nستحصل على *{row['points_reward']} نقطة*.",
            parse_mode="Markdown"
        )
    except Exception:
        pass

    return jsonify({"code": row["code"], "points_reward": row["points_reward"]})


def build_user_payload(c, row):
    gid = row["game_id"]
    now = int(time.time())

    c.execute("""
        SELECT fr.id, fr.from_game_id, u.username, u.level, u.rank_points
        FROM friend_requests fr
        JOIN users u ON u.game_id = fr.from_game_id
        WHERE fr.to_game_id = ? AND fr.status = 'pending'
    """, (gid,))
    reqs = [
        {
            "id": r["id"],
            "game_id": r["from_game_id"],
            "username": r["username"],
            "level": r["level"],
            "rank_name": get_rank_name(r["rank_points"])
        }
        for r in c.fetchall()
    ]

    c.execute("""
        SELECT u.game_id, u.username, u.level, u.rank_points, u.last_seen, u.equipped_skin, u.equipped_glove
        FROM friendships fs
        JOIN users u ON u.game_id = fs.friend_game_id
        WHERE fs.user_game_id = ?
    """, (gid,))
    friends = [
        {
            "game_id": f["game_id"],
            "username": f["username"],
            "level": f["level"],
            "rank_name": get_rank_name(f["rank_points"]),
            "online": (now - int(f["last_seen"] or 0)) <= 45,
            "skin": f["equipped_skin"],
            "glove": f["equipped_glove"]
        }
        for f in c.fetchall()
    ]

    c.execute("""
        SELECT ti.id, ti.from_game_id, ti.mode, u.username
        FROM team_invites ti
        JOIN users u ON u.game_id = ti.from_game_id
        WHERE ti.to_game_id = ? AND ti.status = 'pending'
    """, (gid,))
    invites = [
        {
            "id": inv["id"],
            "from_game_id": inv["from_game_id"],
            "username": inv["username"],
            "mode": inv["mode"]
        }
        for inv in c.fetchall()
    ]

    return {
        "game_id": row["game_id"],
        "email": row["email"],
        "username": row["username"],
        "free_name_used": bool(row["free_name_used"]),
        "points": row["points"],
        "gems": row["gems"],
        "level": row["level"],
        "xp": row["xp"],
        "rank_points": row["rank_points"],
        "rank_name": get_rank_name(row["rank_points"]),
        "skin": row["equipped_skin"],
        "glove": row["equipped_glove"],
        "shirt": row["equipped_shirt"],
        "pants": row["equipped_pants"],
        "shoes": row["equipped_shoes"],
        "head": row["equipped_head"],
        "face": row["equipped_face"],
        "dance": row["equipped_dance"],
        "owned": row["owned_items"].split(",") if row["owned_items"] else [],
        "friend_requests": reqs,
        "friends": friends,
        "team_invites": invites
    }


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.json or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", "")).strip()
    username = str(data.get("username", "")).strip()

    if not email or "@" not in email:
        return jsonify({"error": "أدخل الإيميل بشكل صحيح"}), 400
    if len(password) < 3:
        return jsonify({"error": "أدخل كلمة المرور"}), 400

    now = int(time.time())
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email = ?", (email,))
    row = c.fetchone()

    if row:
        if row["password"] and row["password"] != password:
            conn.close()
            return jsonify({"error": "كلمة المرور خطأ"}), 401
        final_name = username if username else row["username"]
        c.execute("UPDATE users SET username = ?, last_seen = ? WHERE id = ?", (final_name, now, row["id"]))
        conn.commit()
        c.execute("SELECT * FROM users WHERE id = ?", (row["id"],))
        row = c.fetchone()
    else:
        gid = generate_unique_game_id(c)
        final_name = username if username else f"فأر_{gid[-4:]}"
        c.execute("""
            INSERT INTO users (game_id, email, password, username, free_name_used, gems, last_seen)
            VALUES (?, ?, ?, ?, 0, 120, ?)
        """, (gid, email, password, final_name, now))
        conn.commit()
        c.execute("SELECT * FROM users WHERE game_id = ?", (gid,))
        row = c.fetchone()

    payload = build_user_payload(c, row)
    conn.close()
    return jsonify({"user": payload, "shop": GAME_SHOP})


@app.route("/api/heartbeat", methods=["POST"])
def api_heartbeat():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    now = int(time.time())
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET last_seen = ? WHERE game_id = ?", (now, game_id))
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "الحساب غير موجود"}), 404
    payload = build_user_payload(c, row)
    conn.commit()
    conn.close()
    return jsonify({"user": payload})


@app.route("/api/shop/buy", methods=["POST"])
def api_shop_buy():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    item_id = str(data.get("item_id", "")).strip()
    item = GAME_SHOP.get(item_id)
    if not item:
        return jsonify({"error": "الغرض غير موجود"}), 404

    slot_cols = {
        "skin": "equipped_skin",
        "glove": "equipped_glove",
        "shirt": "equipped_shirt",
        "pants": "equipped_pants",
        "shoes": "equipped_shoes",
        "head": "equipped_head",
        "face": "equipped_face",
        "dance": "equipped_dance"
    }
    col = slot_cols[item["slot"]]

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "الحساب غير موجود"}), 404

    owned = row["owned_items"].split(",") if row["owned_items"] else []
    if item_id in owned:
        c.execute(f"UPDATE users SET {col} = ? WHERE game_id = ?", (item_id, game_id))
    else:
        if row["gems"] < item["price"]:
            conn.close()
            return jsonify({"error": "جواهرك غير كافية للشراء من داخل اللعبة"}), 400
        owned.append(item_id)
        c.execute(
            f"UPDATE users SET gems = gems - ?, owned_items = ?, {col} = ? WHERE game_id = ?",
            (item["price"], ",".join(owned), item_id, game_id)
        )

    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = c.fetchone()
    payload = build_user_payload(c, updated)
    conn.close()
    return jsonify({"user": payload})


@app.route("/api/user/equip", methods=["POST"])
def api_user_equip():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    slot = str(data.get("slot", "")).strip()
    item_id = str(data.get("item_id", "")).strip()

    slot_cols = {
        "skin": "equipped_skin",
        "glove": "equipped_glove",
        "shirt": "equipped_shirt",
        "pants": "equipped_pants",
        "shoes": "equipped_shoes",
        "head": "equipped_head",
        "face": "equipped_face",
        "dance": "equipped_dance"
    }
    if slot not in slot_cols:
        return jsonify({"error": "قسم غير صالح"}), 400

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "الحساب غير موجود"}), 404

    owned = row["owned_items"].split(",") if row["owned_items"] else []
    if item_id not in owned:
        conn.close()
        return jsonify({"error": "يجب شراء هذا الغرض أولاً من داخل اللعبة"}), 400

    col = slot_cols[slot]
    c.execute(f"UPDATE users SET {col} = ? WHERE game_id = ?", (item_id, game_id))
    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = c.fetchone()
    payload = build_user_payload(c, updated)
    conn.close()
    return jsonify({"user": payload})


@app.route("/api/user/rename", methods=["POST"])
def api_user_rename():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    new_name = str(data.get("username", "")).strip()

    if len(new_name) < 2 or len(new_name) > 18:
        return jsonify({"error": "الاسم يجب أن يكون بين 2 و 18 حرفاً"}), 400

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
            return jsonify({"error": "تغيير الاسم يتطلب 120 جوهرة"}), 400
        c.execute("UPDATE users SET username = ?, gems = gems - 120 WHERE game_id = ?", (new_name, game_id))

    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = c.fetchone()
    payload = build_user_payload(c, updated)
    conn.close()
    return jsonify({"user": payload})


@app.route("/api/friends/search", methods=["POST"])
def api_friends_search():
    data = request.json or {}
    target_id = str(data.get("target_game_id", "")).strip()
    now = int(time.time())
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT game_id, username, level, rank_points, last_seen, equipped_skin, equipped_glove FROM users WHERE game_id = ?",
        (target_id,)
    )
    row = c.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "لا يوجد لاعب حقيقي بهذا الـ ID"}), 404

    return jsonify({
        "player": {
            "game_id": row["game_id"],
            "username": row["username"],
            "level": row["level"],
            "rank_name": get_rank_name(row["rank_points"]),
            "online": (now - int(row["last_seen"] or 0)) <= 45,
            "skin": row["equipped_skin"],
            "glove": row["equipped_glove"]
        }
    })


@app.route("/api/friends/request", methods=["POST"])
def api_friends_request():
    data = request.json or {}
    from_id = str(data.get("from_game_id", "")).strip()
    to_id = str(data.get("to_game_id", "")).strip()
    if from_id == to_id:
        return jsonify({"error": "لا يمكنك إرسال طلب صداقة لنفسك"}), 400

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT game_id FROM users WHERE game_id = ?", (to_id,))
    if not c.fetchone():
        conn.close()
        return jsonify({"error": "الحساب الهدف غير موجود"}), 404

    c.execute(
        "INSERT INTO friend_requests (from_game_id, to_game_id, status, created_at) VALUES (?, ?, 'pending', ?)",
        (from_id, to_id, int(time.time()))
    )
    conn.commit()
    conn.close()
    return jsonify({"status": "sent"})


@app.route("/api/friends/respond", methods=["POST"])
def api_friends_respond():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    req_id = int(data.get("req_id", 0))
    accept = bool(data.get("accept", False))

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM friend_requests WHERE id = ? AND to_game_id = ?", (req_id, game_id))
    req = c.fetchone()
    if req:
        c.execute("UPDATE friend_requests SET status = ? WHERE id = ?", ("accepted" if accept else "rejected", req_id))
        if accept:
            other = req["from_game_id"]
            c.execute("INSERT OR IGNORE INTO friendships (user_game_id, friend_game_id) VALUES (?, ?)", (game_id, other))
            c.execute("INSERT OR IGNORE INTO friendships (user_game_id, friend_game_id) VALUES (?, ?)", (other, game_id))
    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    user_row = c.fetchone()
    payload = build_user_payload(c, user_row)
    conn.close()
    return jsonify({"user": payload})


@app.route("/api/team/invite", methods=["POST"])
def api_team_invite():
    data = request.json or {}
    from_id = str(data.get("from_game_id", "")).strip()
    to_id = str(data.get("to_game_id", "")).strip()
    mode = str(data.get("mode", "1v1")).strip()
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "INSERT INTO team_invites (from_game_id, to_game_id, mode, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
        (from_id, to_id, mode, int(time.time()))
    )
    conn.commit()
    conn.close()
    return jsonify({"status": "invited"})


@app.route("/api/match/queue", methods=["POST"])
def api_match_queue():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    mode = str(data.get("mode", "1v1")).strip()
    now = int(time.time())

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT game_id, username FROM users WHERE game_id = ?", (game_id,))
    u = c.fetchone()
    if not u:
        conn.close()
        return jsonify({"error": "الحساب غير موجود"}), 404

    # تنظيف الطوابير القديمة (أكثر من 90 ثانية)
    c.execute("DELETE FROM matchmaking_queue WHERE ? - joined_at > 90 AND room_id = ''", (now,))

    c.execute("SELECT * FROM matchmaking_queue WHERE game_id = ?", (game_id,))
    existing = c.fetchone()
    if existing and existing["room_id"]:
        room_id = existing["room_id"]
        conn.commit()
        conn.close()
        return jsonify({"matched": True, "room_id": room_id})

    c.execute(
        "INSERT OR REPLACE INTO matchmaking_queue (game_id, username, mode, joined_at, room_id) VALUES (?, ?, ?, ?, '')",
        (game_id, u["username"], mode, now)
    )

    c.execute(
        "SELECT * FROM matchmaking_queue WHERE mode = ? AND game_id != ? AND room_id = '' ORDER BY joined_at ASC LIMIT 1",
        (mode, game_id)
    )
    opponent = c.fetchone()

    if opponent:
        room_id = "ROOM-" + secrets.token_hex(4).upper()
        c.execute("""
            INSERT INTO live_rooms (room_id, mode, created_at, player1_id, player1_name, player2_id, player2_name)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (room_id, mode, now, u["game_id"], u["username"], opponent["game_id"], opponent["username"]))
        c.execute("UPDATE matchmaking_queue SET room_id = ? WHERE game_id IN (?, ?)", (room_id, u["game_id"], opponent["game_id"]))
        conn.commit()
        conn.close()
        return jsonify({"matched": True, "room_id": room_id})

    conn.commit()
    conn.close()
    return jsonify({"matched": False, "waiting_seconds": 0})


@app.route("/api/match/state", methods=["POST"])
def api_match_state():
    data = request.json or {}
    room_id = str(data.get("room_id", "")).strip()
    game_id = str(data.get("game_id", "")).strip()
    x = float(data.get("x", 180))
    y = float(data.get("y", 0))
    hp = int(data.get("hp", 100))
    direction = int(data.get("dir", 1))
    punch = int(data.get("punch", 0))
    dance = int(data.get("dance", 0))

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM live_rooms WHERE room_id = ?", (room_id,))
    room = c.fetchone()
    if not room:
        conn.close()
        return jsonify({"error": "الغرفة غير موجودة"}), 404

    if room["player1_id"] == game_id:
        c.execute("""
            UPDATE live_rooms
            SET player1_x=?, player1_y=?, player1_hp=?, player1_dir=?, player1_punch=?, player1_dance=?
            WHERE room_id=?
        """, (x, y, hp, direction, punch, dance, room_id))
    elif room["player2_id"] == game_id:
        c.execute("""
            UPDATE live_rooms
            SET player2_x=?, player2_y=?, player2_hp=?, player2_dir=?, player2_punch=?, player2_dance=?
            WHERE room_id=?
        """, (x, y, hp, direction, punch, dance, room_id))

    conn.commit()
    c.execute("SELECT * FROM live_rooms WHERE room_id = ?", (room_id,))
    updated = dict(c.fetchone())
    conn.close()
    return jsonify({"room": updated})


@app.route("/api/match/finish", methods=["POST"])
def api_match_finish():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    mode = str(data.get("mode", "1v1")).strip()
    won = bool(data.get("won", False))

    xp_gain = 50 if won else 15
    rank_delta = 0
    if mode in ["ffa_20", "cs_4v4"]:
        rank_delta = 25 if won else -15

    conn = get_conn()
    c = conn.cursor()
    c.execute("DELETE FROM matchmaking_queue WHERE game_id = ?", (game_id,))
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
    c.execute(
        "UPDATE users SET xp = ?, level = ?, rank_points = ? WHERE game_id = ?",
        (new_xp, new_level, new_rank, game_id)
    )
    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = c.fetchone()
    payload = build_user_payload(c, updated)
    conn.close()
    return jsonify({"user": payload, "rank_delta": rank_delta})


def run_bot():
    if BOT_TOKEN:
        bot.infinity_polling(skip_pending=True, timeout=20)


threading.Thread(target=run_bot, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
    
