import os
import sqlite3
import secrets
import time
import random
import smtplib
from email.mime.text import MIMEText
import threading
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from flask import Flask, render_template, request, jsonify

BOT_TOKEN = os.environ.get("BOT_TOKEN", "8925665338:AAE2rAkAOcsuztiF44wWJtHjROW6uLirk0c")
SITE_URL = os.environ.get("RENDER_EXTERNAL_URL", "http://127.0.0.1:5000")
SUPPORT_USERNAME = "@raouf100K"

SMTP_EMAIL = os.environ.get("SMTP_EMAIL", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

DB_PATH = "game_data.db"
COOLDOWN_SECONDS = 24 * 3600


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
            gems INTEGER DEFAULT 0,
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
            owned_items TEXT DEFAULT 'glove_basic,skin_classic,banner_default,avatar_default,shirt_basic,pants_basic,shoes_basic,head_none,face_none',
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
        CREATE TABLE IF NOT EXISTS pending_registrations (
            gmail TEXT PRIMARY KEY,
            password TEXT,
            username TEXT,
            verify_code TEXT,
            created_at INTEGER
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
    if not row:
        gid = generate_unique_game_id(c)
        uname = first_name.strip() if first_name and first_name.strip() else f"ملاكم_{gid[-4:]}"
        c.execute(
            "INSERT INTO users (tg_id, game_id, username) VALUES (?, ?, ?)",
            (tg_id, gid, uname)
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


def send_email_verification(to_email, code):
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        return False
    try:
        msg = MIMEText(f"رمز التحقق الخاص بحسابك في لعبة ملاكمة الفئران هو: {code}", "plain", "utf-8")
        msg["Subject"] = "رمز التحقق - ملاكمة الفئران"
        msg["From"] = SMTP_EMAIL
        msg["To"] = to_email
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as server:
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.sendmail(SMTP_EMAIL, [to_email], msg.as_string())
        return True
    except Exception:
        return False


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
            InlineKeyboardButton("🔗 رابط النقاط الأول (20 - 35 نقطة)", callback_data="earn_slot_1"),
            InlineKeyboardButton("⚡ رابط النقاط الثاني (20 - 35 نقطة)", callback_data="earn_slot_2"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text(
            "اختر أحد الزرين للحصول على نقاط متغيرة (من 20 إلى 35 نقطة) 🎁\n"
            "ملاحظة: كل زر متاح مرة واحدة فقط كل 24 ساعة ⏳",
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
            "1️⃣ ادخل إلى الصفحة من الزر بالأسفل وأدخل **ID حسابك في تيليغرام** واضغط إرسال.\n"
            "2️⃣ الصفحة تطلب الكود من البوت، والبوت يرسل لك الكود هنا لتنسخه وتلصقه في الصفحة وتضعه في البوت.\n"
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
            "اختر باقة الاستبدال المناسبة:",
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
            f"لقد اخترت استبدال *{req_pts} نقطة* مقابل *{give_gems} جوهرة* 💎\n\n"
            "أرسل الآن **ID حسابك داخل اللعبة** (وليس ID البوت) ثم اضغط إرسال:",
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
            "الإبلاغ بمشاكل 🛠️\nاضغط على الزر بالأسفل للتوجه مباشرة إلى الدردشة مع الدعم:",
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
            bot.reply_to(message, "الكود غير صحيح ❌ تأكد من نسخ الكود الصحيح وأرسله مجدداً.")
            return
        if row["used"] == 1:
            conn.close()
            bot.reply_to(message, "تم استخدام هذا الكود مسبقاً ⚠️")
            return
        if now > row["expires_at"]:
            conn.close()
            bot.reply_to(message, "انتهت صلاحية الكود ⏳ اطلب رابطاً جديداً من القائمة.")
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
            bot.reply_to(message, "نقاطك غير كافية لإتمام الاستبدال ❌")
            return

        c.execute("SELECT id, game_id, gems FROM users WHERE game_id = ?", (entered_game_id,))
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
            f"خصم *{req_pts} نقطة* وإضافة *{give_gems} جوهرة* 💎 إلى حساب اللعبة (`{entered_game_id}`).",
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


def serialize_user(row):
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
        "owned": row["owned_items"].split(",") if row["owned_items"] else []
    }


@app.route("/api/auth/register_start", methods=["POST"])
def register_start():
    data = request.json or {}
    gmail = str(data.get("gmail", "")).strip().lower()
    password = str(data.get("password", "")).strip()
    username = str(data.get("username", "")).strip() or "ملاكم_فأر"

    if "@gmail.com" not in gmail:
        return jsonify({"error": "أدخل بريد Gmail صحيح"}), 400
    if len(password) < 4:
        return jsonify({"error": "كلمة المرور يجب أن تكون 4 أحرف أو أكثر"}), 400

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT id FROM users WHERE gmail = ?", (gmail,))
    if c.fetchone():
        conn.close()
        return jsonify({"error": "هذا الحساب موجود مسبقاً، استخدم استرداد حساب"}), 409

    vcode = str(random.randint(100000, 999999))
    c.execute("""
        INSERT OR REPLACE INTO pending_registrations (gmail, password, username, verify_code, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (gmail, password, username, vcode, int(time.time())))
    conn.commit()
    conn.close()

    sent = send_email_verification(gmail, vcode)
    return jsonify({
        "status": "code_sent",
        "message": "تم إرسال الرمز إلى بريدك الإلكتروني",
        "email_delivered": sent
    })


@app.route("/api/auth/register_verify", methods=["POST"])
def register_verify():
    data = request.json or {}
    gmail = str(data.get("gmail", "")).strip().lower()
    code = str(data.get("code", "")).strip()

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM pending_registrations WHERE gmail = ?", (gmail,))
    reg = c.fetchone()
    if not reg or reg["verify_code"] != code:
        conn.close()
        return jsonify({"error": "رمز التحقق غير صحيح"}), 400

    gid = generate_unique_game_id(c)
    c.execute("""
        INSERT INTO users (game_id, gmail, password, username, free_name_used, gems)
        VALUES (?, ?, ?, ?, 1, 50)
    """, (gid, reg["gmail"], reg["password"], reg["username"]))
    c.execute("DELETE FROM pending_registrations WHERE gmail = ?", (gmail,))
    conn.commit()

    c.execute("SELECT * FROM users WHERE gmail = ?", (gmail,))
    user_row = dict(c.fetchone())
    conn.close()

    return jsonify({"user": serialize_user(user_row)})


@app.route("/api/auth/recover", methods=["POST"])
def auth_recover():
    data = request.json or {}
    gmail = str(data.get("gmail", "")).strip().lower()
    password = str(data.get("password", "")).strip()

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE gmail = ?", (gmail,))
    row = c.fetchone()
    conn.close()

    if not row:
        return jsonify({"error": "هذا الحساب غير موجود فيه حساب في اللعبة"}), 404
    if row["password"] != password:
        return jsonify({"error": "كلمة المرور خطأ"}), 401

    return jsonify({"user": serialize_user(dict(row))})


@app.route("/api/user/equip", methods=["POST"])
def equip_item():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    slot = str(data.get("slot", "")).strip()
    item_id = str(data.get("item_id", "")).strip()

    allowed_slots = {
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
    if slot not in allowed_slots:
        return jsonify({"error": "نوع غرض غير صالح"}), 400

    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "الحساب غير موجود"}), 404

    owned = row["owned_items"].split(",")
    if item_id not in owned:
        owned.append(item_id)
        c.execute("UPDATE users SET owned_items = ? WHERE game_id = ?", (",".join(owned), game_id))

    col = allowed_slots[slot]
    c.execute(f"UPDATE users SET {col} = ? WHERE game_id = ?", (item_id, game_id))
    conn.commit()

    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = dict(c.fetchone())
    conn.close()
    return jsonify({"user": serialize_user(updated)})


@app.route("/api/user/rename", methods=["POST"])
def rename_user():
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

    free_used = int(row["free_name_used"])
    gems = int(row["gems"])

    if free_used == 0:
        c.execute("UPDATE users SET username = ?, free_name_used = 1 WHERE game_id = ?", (new_name, game_id))
    else:
        if gems < 120:
            conn.close()
            return jsonify({"error": "تغيير الاسم يتطلب 120 جوهرة"}), 400
        c.execute("UPDATE users SET username = ?, gems = gems - 120 WHERE game_id = ?", (new_name, game_id))

    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = dict(c.fetchone())
    conn.close()
    return jsonify({"user": serialize_user(updated)})


@app.route("/api/friends/search", methods=["POST"])
def search_friend():
    data = request.json or {}
    target_id = str(data.get("target_game_id", "")).strip()
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT game_id, username, level, rank_points, equipped_skin, equipped_glove FROM users WHERE game_id = ?", (target_id,))
    row = c.fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "لا يوجد لاعب بهذا الـ ID"}), 404
    return jsonify({
        "friend": {
            "game_id": row["game_id"],
            "username": row["username"],
            "level": row["level"],
            "rank_name": get_rank_name(row["rank_points"]),
            "skin": row["equipped_skin"],
            "glove": row["equipped_glove"]
        }
    })


@app.route("/api/match/result", methods=["POST"])
def match_result():
    data = request.json or {}
    game_id = str(data.get("game_id", "")).strip()
    mode = str(data.get("mode", "")).strip()
    won = bool(data.get("won", False))

    xp_gain = 45 if won else 15
    rank_delta = 0
    if mode in ["ffa_20", "cs_4v4"]:
        rank_delta = 25 if won else -15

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
    c.execute(
        "UPDATE users SET xp = ?, level = ?, rank_points = ? WHERE game_id = ?",
        (new_xp, new_level, new_rank, game_id)
    )
    conn.commit()
    c.execute("SELECT * FROM users WHERE game_id = ?", (game_id,))
    updated = dict(c.fetchone())
    conn.close()
    return jsonify({"user": serialize_user(updated), "rank_delta": rank_delta})


def run_bot():
    if BOT_TOKEN:
        bot.infinity_polling(skip_pending=True, timeout=20)


threading.Thread(target=run_bot, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
      
