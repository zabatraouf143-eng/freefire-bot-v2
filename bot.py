import os
import sqlite3
import secrets
import random
import time
import smtplib
import threading
from email.mime.text import MIMEText
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from flask import Flask, render_template, request, jsonify

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
SITE_URL = os.environ.get("RENDER_EXTERNAL_URL", "http://127.0.0.1:5000")

# إعدادات إرسال رمز التحقق عبر Gmail SMTP (اختياري - أضفها في Render Environment Variables)
SMTP_EMAIL = os.environ.get("SMTP_EMAIL", "")
SMTP_PASS = os.environ.get("SMTP_PASS", "")  # App Password من إعدادات أمان جوجل

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

DB_PATH = "mice_boxing_v2.db"
user_states = {}  # لحفظ خطوات المحادثة في البوت

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS bot_users (
            tg_id INTEGER PRIMARY KEY,
            points INTEGER DEFAULT 0,
            last_link1 INTEGER DEFAULT 0,
            last_link2 INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS link_codes (
            code TEXT PRIMARY KEY,
            tg_id INTEGER,
            link_num INTEGER,
            used INTEGER DEFAULT 0,
            expires_at INTEGER
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS pending_verifications (
            gmail TEXT PRIMARY KEY,
            password TEXT,
            code TEXT,
            expires_at INTEGER
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS game_users (
            game_id INTEGER PRIMARY KEY AUTOINCREMENT,
            gmail TEXT UNIQUE,
            password TEXT,
            username TEXT,
            name_changed INTEGER DEFAULT 0,
            gems INTEGER DEFAULT 150,
            level INTEGER DEFAULT 1,
            xp INTEGER DEFAULT 0,
            rank_points INTEGER DEFAULT 0,
            last_active INTEGER DEFAULT 0,
            head TEXT DEFAULT 'head_none',
            face TEXT DEFAULT 'face_none',
            shirt TEXT DEFAULT 'shirt_white',
            pants TEXT DEFAULT 'pants_blue',
            shoes TEXT DEFAULT 'shoes_basic',
            gloves TEXT DEFAULT 'gloves_red',
            banner TEXT DEFAULT 'banner_default',
            avatar TEXT DEFAULT 'avatar_default',
            owned_items TEXT DEFAULT 'head_none,face_none,shirt_white,pants_blue,shoes_basic,gloves_red,banner_default,avatar_default',
            controls_cfg TEXT DEFAULT '{"jumpSize":68,"punchSize":78,"moveSize":64}'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS friendships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id INTEGER,
            receiver_id INTEGER,
            status TEXT DEFAULT 'pending'
        )
    """)
    # بدء الـ ID في اللعبة من 100001 ليكون احترافياً
    c.execute("INSERT OR IGNORE INTO sqlite_sequence (name, seq) VALUES ('game_users', 100000)")
    conn.commit()
    conn.close()

init_db()

def get_rank_name(pts):
    if pts < 200: return "برونز III"
    if pts < 400: return "برونز II"
    if pts < 600: return "برونز I"
    if pts < 900: return "فضي"
    if pts < 1300: return "ذهبي"
    return "بطل الحلبة"

def send_verification_email(to_email, code):
    if not SMTP_EMAIL or not SMTP_PASS:
        return False
    try:
        msg = MIMEText(f"رمز التحقق الخاص بك في لعبة ملاكمة الفئران هو: {code}\nصالح لمدة 10 دقائق.")
        msg["Subject"] = "رمز التحقق - لعبة ملاكمة الفئران"
        msg["From"] = SMTP_EMAIL
        msg["To"] = to_email
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(SMTP_EMAIL, SMTP_PASS)
            server.sendmail(SMTP_EMAIL, [to_email], msg.as_string())
        return True
    except Exception:
        return False

# ================= لوحات وأوامر البوت =================

def main_menu_kb():
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(
        InlineKeyboardButton("💎 جمع النقاط (اختصار الروابط)", callback_data="menu_links"),
        InlineKeyboardButton("🔄 استبدال نقاطي", callback_data="menu_exchange"),
        InlineKeyboardButton("🛠️ الإبلاغ بمشاكل", callback_data="menu_report"),
        InlineKeyboardButton("🎮 الدخول للعبة", callback_data="menu_enter_game")
    )
    return kb

@bot.message_handler(commands=["start"])
def cmd_start(message):
    tg_id = message.from_user.id
    user_states.pop(tg_id, None)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO bot_users (tg_id) VALUES (?)", (tg_id,))
    c.execute("SELECT points FROM bot_users WHERE tg_id = ?", (tg_id,))
    pts = c.fetchone()[0]
    conn.commit()
    conn.close()

    text = (
        f"أهلاً بك عزيزي في لعبة ملاكمة الفئران 🐭🥊\n"
        f"هذا آي دي حسابك داخل البوت: `{tg_id}`\n"
        f"💰 رصيدك الحالي: *{pts} نقطة*\n\n"
        f"اختر الزر الذي يناسبك في الأسفل 👇"
    )
    bot.send_message(message.chat.id, text, parse_mode="Markdown", reply_markup=main_menu_kb())

@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    tg_id = call.from_user.id
    data = call.data

    if data == "back_main":
        user_states.pop(tg_id, None)
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT points FROM bot_users WHERE tg_id = ?", (tg_id,))
        row = c.fetchone()
        pts = row[0] if row else 0
        conn.close()
        text = (
            f"أهلاً بك عزيزي في لعبة ملاكمة الفئران 🐭🥊\n"
            f"هذا آي دي حسابك داخل البوت: `{tg_id}`\n"
            f"💰 رصيدك الحالي: *{pts} نقطة*\n\n"
            f"اختر الزر الذي يناسبك في الأسفل 👇"
        )
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=main_menu_kb())

    elif data == "menu_links":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("🔗 الرابط الأول (20 إلى 35 نقطة)", callback_data="link_1"),
            InlineKeyboardButton("🔗 الرابط الثاني (20 إلى 35 نقطة)", callback_data="link_2"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text(
            "اختر أحد الروابط التالية للحصول على النقاط (كل رابط متاح مرة واحدة كل 24 ساعة):",
            call.message.chat.id, call.message.message_id, reply_markup=kb
        )

    elif data in ["link_1", "link_2"]:
        link_num = 1 if data == "link_1" else 2
        col = "last_link1" if link_num == 1 else "last_link2"
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute(f"SELECT {col} FROM bot_users WHERE tg_id = ?", (tg_id,))
        row = c.fetchone()
        last_ts = row[0] if row else 0
        conn.close()

        now = int(time.time())
        if now - last_ts < 86400:
            rem_h = (86400 - (now - last_ts)) // 3600
            rem_m = ((86400 - (now - last_ts)) % 3600) // 60
            bot.answer_callback_query(call.id, f"⏳ لا يمكنك استخدام هذا الزر إلا بعد {rem_h} ساعة و {rem_m} دقيقة!", show_alert=True)
            return

        # رابط صفحة التحقق (يمكنك وضع رابطها داخل موقع اختصار الروابط الخاص بك)
        verify_url = f"{SITE_URL}/verify-link?num={link_num}"
        user_states[tg_id] = {"step": "awaiting_link_code", "link_num": link_num}

        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("🌐 الدخول لصفحة الكود", url=verify_url),
            InlineKeyboardButton("🔙 رجوع", callback_data="menu_links")
        )
        bot.edit_message_text(
            "اختصر رابط للحصول على جواهر فري فاير 💎\n\n"
            f"1️⃣ ادخل إلى الصفحة من الزر أدناه:\n{verify_url}\n"
            f"2️⃣ أدخل آي دي حسابك في تيليغرام: `{tg_id}` واضغط إرسال.\n"
            "3️⃣ انسخ الكود الذي يظهر لك وأرسله هنا في البوت مباشرة ✍️",
            call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=kb
        )

    elif data == "menu_exchange":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("💎 40 نقطة = 20 جوهرة", callback_data="ex_40_20"),
            InlineKeyboardButton("💎 70 نقطة = 45 جوهرة", callback_data="ex_70_45"),
            InlineKeyboardButton("💎 100 نقطة = 120 جوهرة", callback_data="ex_100_120"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text(
            "🔄 اختر باقة استبدال النقاط بجواهر داخل اللعبة:",
            call.message.chat.id, call.message.message_id, reply_markup=kb
        )

    elif data.startswith("ex_"):
        _, pts_cost, gems_gain = data.split("_")
        pts_cost, gems_gain = int(pts_cost), int(gems_gain)

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT points FROM bot_users WHERE tg_id = ?", (tg_id,))
        row = c.fetchone()
        conn.close()

        if not row or row[0] < pts_cost:
            bot.answer_callback_query(call.id, "❌ نقاطك غير كافية لهذا الاستبدال!", show_alert=True)
            return

        user_states[tg_id] = {"step": "awaiting_game_id", "pts": pts_cost, "gems": gems_gain}
        kb = InlineKeyboardMarkup()
        kb.add(InlineKeyboardButton("🔙 إلغاء", callback_data="menu_exchange"))
        bot.edit_message_text(
            f"✅ اخترت استبدال *{pts_cost} نقطة* مقابل *{gems_gain} جوهرة*.\n\n"
            "🆔 أرسل الآن *آي دي حسابك داخل اللعبة* (تجده في ملفك الشخصي باللعبة):",
            call.message.chat.id, call.message.message_id, parse_mode="Markdown", reply_markup=kb
        )

    elif data == "menu_report":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("💬 مراسلة المطور مباشرة", url="https://t.me/raouf100K"),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text(
            "🛠️ إذا واجهت أي مشكلة في البوت أو اللعبة، تواصل مع المطور مباشرة عبر الزر بالأسفل:",
            call.message.chat.id, call.message.message_id, reply_markup=kb
        )

    elif data == "menu_enter_game":
        kb = InlineKeyboardMarkup(row_width=1)
        kb.add(
            InlineKeyboardButton("🕹️ اللعب", url=SITE_URL),
            InlineKeyboardButton("🔙 رجوع", callback_data="back_main")
        )
        bot.edit_message_text(
            "🥊 حلبة ملاكمة الفئران جاهزة! اضغط على زر اللعب للدخول إلى الموقع:",
            call.message.chat.id, call.message.message_id, reply_markup=kb
        )

@bot.message_handler(func=lambda m: True)
def handle_text_steps(message):
    tg_id = message.from_user.id
    state = user_states.get(tg_id)
    if not state:
        return

    txt = message.text.strip()

    # 1. التحقق من كود الرابط المختصر
    if state["step"] == "awaiting_link_code":
        code = txt.upper()
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT tg_id, link_num, used, expires_at FROM link_codes WHERE code = ?", (code,))
        row = c.fetchone()

        if not row:
            bot.reply_to(message, "❌ الكود غير صحيح، تأكد من نسخه بشكل كامل.")
        elif row[0] != tg_id:
            bot.reply_to(message, "❌ هذا الكود مخصص لحساب تيليغرام آخر.")
        elif row[2] == 1:
            bot.reply_to(message, "❌ تم استخدام هذا الكود مسبقاً.")
        elif int(time.time()) > row[3]:
            bot.reply_to(message, "❌ انتهت صلاحية الكود.")
        else:
            reward_pts = random.randint(20, 35)
            col = "last_link1" if row[1] == 1 else "last_link2"
            now = int(time.time())
            c.execute("UPDATE link_codes SET used = 1 WHERE code = ?", (code,))
            c.execute(f"UPDATE bot_users SET points = points + ?, {col} = ? WHERE tg_id = ?", (reward_pts, now, tg_id))
            conn.commit()
            user_states.pop(tg_id, None)
            bot.reply_to(message, f"🎉 مبروك! تم التحقق وحصلت على *{reward_pts} نقطة* في حسابك!", parse_mode="Markdown", reply_markup=main_menu_kb())
        conn.close()

    # 2. استبدال النقاط وإرسال الجواهر لحساب اللعبة
    elif state["step"] == "awaiting_game_id":
        if not txt.isdigit():
            bot.reply_to(message, "❌ يرجى إرسال أرقام ID حساب اللعبة فقط.")
            return
        game_id = int(txt)
        pts_cost = state["pts"]
        gems_gain = state["gems"]

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT username FROM game_users WHERE game_id = ?", (game_id,))
        g_user = c.fetchone()
        c.execute("SELECT points FROM bot_users WHERE tg_id = ?", (tg_id,))
        b_user = c.fetchone()

        if not g_user:
            bot.reply_to(message, "❌ آي دي حساب اللعبة غير موجود! تأكد من الرقم في ملفك الشخصي داخل اللعبة.")
        elif not b_user or b_user[0] < pts_cost:
            bot.reply_to(message, "❌ نقاطك غير كافية لإتمام العملية.")
            user_states.pop(tg_id, None)
        else:
            c.execute("UPDATE bot_users SET points = points - ? WHERE tg_id = ?", (pts_cost, tg_id))
            c.execute("UPDATE game_users SET gems = gems + ? WHERE game_id = ?", (gems_gain, game_id))
            conn.commit()
            user_states.pop(tg_id, None)
            bot.reply_to(
                message,
                f"✅ تم الاستبدال بنجاح 100%!\n"
                f"👤 اللاعب: *{g_user[0]}* (`{game_id}`)\n"
                f"💎 تم إرسال: *{gems_gain} جوهرة* إلى حسابك في اللعبة!",
                parse_mode="Markdown", reply_markup=main_menu_kb()
            )
        conn.close()

# ================= مسارات الصفحة والموقع (Flask) =================

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/verify-link")
def verify_link_page():
    link_num = request.args.get("num", "1")
    return f"""
    <!DOCTYPE html>
    <html lang="ar" dir="rtl">
    <head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>استخراج كود النقاط</title>
    <style>
      body {{ background:#0f172a; color:#fff; font-family:sans-serif; text-align:center; padding:30px; }}
      .box {{ background:#1e293b; padding:24px; border-radius:14px; max-width:380px; margin:auto; border:1px solid #334155; }}
      input, button {{ width:90%; padding:12px; margin:10px 0; border-radius:8px; border:none; font-size:16px; }}
      input {{ background:#0f172a; color:#fff; border:1px solid #475569; text-align:center; }}
      button {{ background:#10b981; color:#000; font-weight:bold; cursor:pointer; }}
      .code-box {{ font-size:24px; color:#facc15; border:2px dashed #facc15; padding:12px; margin-top:15px; display:none; }}
    </style></head>
    <body>
      <div class="box">
        <h2>🐭 بوابة كود النقاط (رابط #{link_num})</h2>
        <p>أدخل آي دي حسابك في تيليغرام واضغط إرسال:</p>
        <input type="number" id="tgId" placeholder="مثال: 6123456789" />
        <button onclick="requestCode()">إرسال وطلب الكود</button>
        <div id="codeBox" class="code-box"></div>
        <p id="msg" style="color:#94a3b8;font-size:14px;"></p>
      </div>
      <script>
        async function requestCode() {{
          const tg_id = document.getElementById('tgId').value;
          if (!tg_id) return alert('أدخل آي دي تيليغرام أولاً');
          const res = await fetch('/api/generate-link-code', {{
            method: 'POST',
            headers: {{'Content-Type': 'application/json'}},
            body: JSON.stringify({{ tg_id: parseInt(tg_id), link_num: {link_num} }})
          }});
          const data = await res.json();
          if (!res.ok) return alert(data.error);
          const box = document.getElementById('codeBox');
          box.style.display = 'block';
          box.innerText = data.code;
          document.getElementById('msg').innerText = 'انسخ هذا الكود وضعه في البوت للحصول على النقاط!';
        }}
      </script>
    </body></html>
    """

@app.route("/api/generate-link-code", methods=["POST"])
def api_gen_link_code():
    data = request.json
    tg_id = data.get("tg_id")
    link_num = int(data.get("link_num", 1))
    col = "last_link1" if link_num == 1 else "last_link2"

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute(f"SELECT {col} FROM bot_users WHERE tg_id = ?", (tg_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "هذا الآي دي غير مسجل في البوت! أرسل /start في البوت أولاً."}), 400

    now = int(time.time())
    if now - row[0] < 86400:
        conn.close()
        return jsonify({"error": "لقد حصلت على نقاط هذا الرابط بالفعل! عد بعد 24 ساعة."}), 400

    code = "MICE-" + secrets.token_hex(3).upper()
    c.execute("INSERT INTO link_codes (code, tg_id, link_num, expires_at) VALUES (?, ?, ?, ?)", (code, tg_id, link_num, now + 900))
    conn.commit()
    conn.close()

    # البوت يرسل إشعاراً للمستخدم أنه ينتظر الكود
    try:
        bot.send_message(tg_id, "⏳ تم طلب كود التحقق من الصفحة، أنا بانتظارك لإرسال الكود هنا...")
    except Exception:
        pass

    return jsonify({"code": code})

# --- تسجيل الدخول / إنشاء حساب / التحقق بالبريد ---

@app.route("/api/register-request", methods=["POST"])
def api_register_request():
    data = request.json
    gmail = data.get("gmail", "").strip().lower()
    password = data.get("password", "").strip()
    if "@gmail.com" not in gmail or len(password) < 4:
        return jsonify({"error": "أدخل بريد Gmail صحيح وكلمة مرور من 4 أحرف على الأقل"}), 400

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT game_id FROM game_users WHERE gmail = ?", (gmail,))
    if c.fetchone():
        conn.close()
        return jsonify({"error": "هذا البريد مسجل مسبقاً! اختر استرداد حساب."}), 400

    code = str(random.randint(100000, 999999))
    c.execute("REPLACE INTO pending_verifications (gmail, password, code, expires_at) VALUES (?, ?, ?, ?)",
              (gmail, password, code, int(time.time()) + 600))
    conn.commit()
    conn.close()

    sent = send_verification_email(gmail, code)
    msg = "تم إرسال الرمز إلى بريدك الإلكتروني، أدخله بالأسفل:"
    # إذا لم يتم ضبط SMTP_EMAIL في السيرفر، نُرجع الرمز للتجربة حتى لا يتوقف المستخدم
    return jsonify({"message": msg, "demo_code": None if sent else code})

@app.route("/api/register-verify", methods=["POST"])
def api_register_verify():
    data = request.json
    gmail = data.get("gmail", "").strip().lower()
    code = data.get("code", "").strip()

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT password, code, expires_at FROM pending_verifications WHERE gmail = ?", (gmail,))
    row = c.fetchone()
    if not row or row[1] != code or int(time.time()) > row[2]:
        conn.close()
        return jsonify({"error": "رمز التحقق غير صحيح أو منتهي الصلاحية"}), 400

    default_name = "فأر_" + str(random.randint(1000, 9999))
    c.execute("INSERT INTO game_users (gmail, password, username, last_active) VALUES (?, ?, ?, ?)",
              (gmail, row[0], default_name, int(time.time())))
    c.execute("DELETE FROM pending_verifications WHERE gmail = ?", (gmail,))
    conn.commit()
    conn.close()
    return api_recover_account_internal(gmail, row[0])

@app.route("/api/recover", methods=["POST"])
def api_recover():
    data = request.json
    gmail = data.get("gmail", "").strip().lower()
    password = data.get("password", "").strip()
    return api_recover_account_internal(gmail, password)

def api_recover_account_internal(gmail, password):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT * FROM game_users WHERE gmail = ?", (gmail,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"error": "هذا الحساب غير موجود فيه حساب في اللعبة"}), 404
    if row[2] != password:
        conn.close()
        return jsonify({"error": "كلمة المرور خطأ"}), 401

    c.execute("UPDATE game_users SET last_active = ? WHERE game_id = ?", (int(time.time()), row[0]))
    conn.commit()
    conn.close()
