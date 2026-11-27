import os
import sqlite3
import secrets
import time
import threading
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from flask import Flask, render_template, request, jsonify

# قراءة التوكن من متغيرات البيئة في Render أو استخدام التوكن الحالي للتجربة في Termux
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8925665338:AAE2rAkAOcsuztiF44wWJtHjROW6uLirk0c")
SITE_URL = os.environ.get("RENDER_EXTERNAL_URL", "http://127.0.0.1:5000")

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

DB_PATH = "game_data.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tg_id INTEGER UNIQUE,
            gmail TEXT UNIQUE,
            username TEXT,
            gems INTEGER DEFAULT 50,
            level INTEGER DEFAULT 1,
            xp INTEGER DEFAULT 0,
            rank_points INTEGER DEFAULT 0,
            equipped_glove TEXT DEFAULT 'glove_basic',
            equipped_outfit TEXT DEFAULT 'outfit_basic',
            owned_items TEXT DEFAULT 'glove_basic,outfit_basic'
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS reward_codes (
            code TEXT PRIMARY KEY,
            tg_id INTEGER,
            gems INTEGER,
            used INTEGER DEFAULT 0,
            expires_at INTEGER
        )
    """)
    conn.commit()
    conn.close()

init_db()

SHOP_ITEMS = {
    "glove_fire": {"name": "قفازات النار", "type": "glove", "price": 100, "power": 15},
    "glove_gold": {"name": "قفازات الذهب", "type": "glove", "price": 250, "power": 25},
    "outfit_pro": {"name": "لبسة الملاكم المحترف", "type": "outfit", "price": 150, "hp": 130},
    "outfit_king": {"name": "لبسة بطل الحلبة", "type": "outfit", "price": 300, "hp": 160}
}

def get_rank_name(points):
    if points < 200:
        return "برونز III"
    elif points < 400:
        return "برونز II"
    elif points < 600:
        return "برونز I"
    elif points < 900:
        return "فضي"
    elif points < 1300:
        return "ذهبي"
    return "بطل أسطوري"

# ================= أوامر بوت تيليغرام =================

@bot.message_handler(commands=["start"])
def start_cmd(message):
    tg_id = message.from_user.id
    name = message.from_user.first_name or "ملاكم"
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (tg_id, username) VALUES (?, ?)", (tg_id, name))
    conn.commit()
    c.execute("SELECT gmail, gems, level, rank_points FROM users WHERE tg_id = ?", (tg_id,))
    row = c.fetchone()
    conn.close()

    gmail_status = row[0] if row[0] else "غير مربوط (أرسل /link email@gmail.com)"
    text = (
        f"أهلاً بك في حلبة ملاكمة الفئران يا {name}!\n\n"
        f"الجواهر: {row[1]} | المستوى: {row[2]} | التصنيف: {get_rank_name(row[3])}\n"
        f"حساب Gmail: {gmail_status}\n\n"
        "الأوامر:\n"
        "/link بريدك@gmail.com - ربط حساب اللعبة بالبوت\n"
        "/gems - اختصار رابط للحصول على جواهر\n"
        "/code الكود - تفعيل كود الجواهر\n"
        "/shop - متجر القفازات واللبسات\n"
        "/play - رابط الدخول إلى اللعبة"
    )
    bot.reply_to(message, text)

@bot.message_handler(commands=["link"])
def link_gmail(message):
    parts = message.text.split()
    if len(parts) < 2 or "@gmail.com" not in parts[1].lower():
        bot.reply_to(message, "اكتب الأمر هكذا:\n/link example@gmail.com")
        return

    gmail = parts[1].strip().lower()
    tg_id = message.from_user.id
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    # إذا كان الحساب موجود من الموقع مسبقاً ندمجه
    c.execute("SELECT id, gems, level, rank_points, owned_items FROM users WHERE gmail = ?", (gmail,))
    web_user = c.fetchone()
    if web_user:
        c.execute("DELETE FROM users WHERE tg_id = ? AND gmail IS NULL", (tg_id,))
        c.execute("UPDATE users SET tg_id = ? WHERE gmail = ?", (tg_id, gmail))
    else:
        c.execute("UPDATE users SET gmail = ? WHERE tg_id = ?", (gmail, tg_id))
    conn.commit()
    conn.close()
    bot.reply_to(message, f"تم ربط حسابك بنجاح مع: {gmail}\nالآن أي شيء تشتريه من البوت يظهر في اللعبة مباشرة.")

@bot.message_handler(commands=["gems"])
def get_shortlink_task(message):
    tg_id = message.from_user.id
    code = "MICE-" + secrets.token_hex(3).upper()
    expires = int(time.time()) + 900  # صالح 15 دقيقة

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO reward_codes (code, tg_id, gems, expires_at) VALUES (?, ?, ?, ?)", (code, tg_id, 50, expires))
    conn.commit()
    conn.close()

    # صفحة عرض الكود داخل موقعك (هذه الصفحة هي التي تختصر رابطها في VPLINK / Short Jambo / Ouo)
    target_url = f"{SITE_URL}/reward?code={code}"
    
    # مثال للربط التلقائي مع API موقع اختصار روابط (ضع مفتاح API الخاص بك مكان YOUR_API_KEY)
    # short_url = requests.get(f"https://vplink.in/api?api=YOUR_API_KEY&url={target_url}").json().get("shortenedUrl", target_url)
    short_url = target_url

    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("تخطي الرابط وأخذ الكود (+50 جوهرة)", url=short_url))
    bot.reply_to(
        message,
        "تجاوز الرابط المختصر وانسخ الكود، ثم أرسله هنا بهذا الشكل:\n"
        f"/code {code}",
        reply_markup=markup
    )

@bot.message_handler(commands=["code"])
def redeem_code(message):
    parts = message.text.split()
    if len(parts) < 2:
        bot.reply_to(message, "أرسل الكود هكذا:\n/code MICE-XXXXXX")
        return

    code = parts[1].strip().upper()
    tg_id = message.from_user.id
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT tg_id, gems, used, expires_at FROM reward_codes WHERE code = ?", (code,))
    row = c.fetchone()

    if not row:
        bot.reply_to(message, "الكود غير صحيح.")
    elif row[0] != tg_id:
        bot.reply_to(message, "هذا الكود ليس لحسابك.")
    elif row[2] == 1:
        bot.reply_to(message, "تم استخدام هذا الكود من قبل.")
    elif int(time.time()) > row[3]:
        bot.reply_to(message, "انتهت صلاحية الكود.")
    else:
        c.execute("UPDATE reward_codes SET used = 1 WHERE code = ?", (code,))
        c.execute("UPDATE users SET gems = gems + ? WHERE tg_id = ?", (row[1], tg_id))
        conn.commit()
        bot.reply_to(message, f"مبروك! تمت إضافة {row[1]} جوهرة إلى حسابك.")
    conn.close()

@bot.message_handler(commands=["shop"])
def show_shop(message):
    markup = InlineKeyboardMarkup()
    for item_id, info in SHOP_ITEMS.items():
        markup.add(InlineKeyboardButton(f"{info['name']} ({info['price']} جوهرة)", callback_data=f"buy_{item_id}"))
    bot.reply_to(message, "اختر الغرض الذي تريد شراءه وتجهيزه في اللعبة:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith("buy_"))
def handle_buy(call):
    item_id = call.data.replace("buy_", "")
    item = SHOP_ITEMS.get(item_id)
    if not item:
        return

    tg_id = call.from_user.id
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT gems, owned_items FROM users WHERE tg_id = ?", (tg_id,))
    row = c.fetchone()

    if not row:
        bot.answer_callback_query(call.id, "اضغط /start أولاً")
    else:
        gems, owned_str = row
        owned = owned_str.split(",")
        if item_id in owned:
            col = "equipped_glove" if item["type"] == "glove" else "equipped_outfit"
            c.execute(f"UPDATE users SET {col} = ? WHERE tg_id = ?", (item_id, tg_id))
            conn.commit()
            bot.answer_callback_query(call.id, f"تم تجهيز {item['name']}!")
        elif gems < item["price"]:
            bot.answer_callback_query(call.id, "جواهرك غير كافية! استخدم /gems")
        else:
            owned.append(item_id)
            col = "equipped_glove" if item["type"] == "glove" else "equipped_outfit"
            c.execute(
                f"UPDATE users SET gems = gems - ?, owned_items = ?, {col} = ? WHERE tg_id = ?",
                (item["price"], ",".join(owned), item_id, tg_id)
            )
            conn.commit()
            bot.answer_callback_query(call.id, f"تم شراء وتجهيز {item['name']}!")
    conn.close()

@bot.message_handler(commands=["play"])
def play_cmd(message):
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("افتح حلبة ملاكمة الفئران", url=SITE_URL))
    bot.reply_to(message, "اضغط للدخول إلى اللعبة وتسجيل الدخول بحساب Gmail الخاص بك:", reply_markup=markup)

# ================= مسارات موقع اللعبة (Flask) =================

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/reward")
def reward_page():
    code = request.args.get("code", "")
    return f"""
    <html dir="rtl"><body style="background:#111;color:#fff;font-family:sans-serif;text-align:center;padding-top:50px;">
    <h2>كود الجواهر الخاص بك:</h2>
    <h1 style="color:#00ffcc;border:2px dashed #00ffcc;display:inline-block;padding:15px;">{code}</h1>
    <p>انسخ هذا الكود وأرسله في البوت: <b>/code {code}</b></p>
    </body></html>
    """

@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.json
    gmail = data.get("gmail", "").strip().lower()
    username = data.get("username", "ملاكم_فأر").strip()
    if "@gmail.com" not in gmail:
        return jsonify({"error": "أدخل بريد Gmail صحيح"}), 400

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT gmail, username, gems, level, xp, rank_points, equipped_glove, equipped_outfit, owned_items FROM users WHERE gmail = ?", (gmail,))
    row = c.fetchone()
    if not row:
        c.execute("INSERT INTO users (gmail, username) VALUES (?, ?)", (gmail, username))
        conn.commit()
        c.execute("SELECT gmail, username, gems, level, xp, rank_points, equipped_glove, equipped_outfit, owned_items FROM users WHERE gmail = ?", (gmail,))
        row = c.fetchone()
    conn.close()

    return jsonify({
        "gmail": row[0],
        "username": row[1],
        "gems": row[2],
        "level": row[3],
        "xp": row[4],
        "rank_points": row[5],
        "rank_name": get_rank_name(row[5]),
        "glove": row[6],
        "outfit": row[7],
        "owned": row[8].split(",")
    })

@app.route("/api/match_result", methods=["POST"])
def api_match_result():
    data = request.json
    gmail = data.get("gmail")
    mode = data.get("mode")
    won = data.get("won", False)

    xp_gain = 40 if won else 10
    rank_delta = 0
    # التصنيف يُحتسب فقط في الرانكد وكلاش سكواد
    if mode in ["ranked", "clash_squad"]:
        rank_delta = 25 if won else -15

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT xp, level, rank_points FROM users WHERE gmail = ?", (gmail,))
    row = c.fetchone()
    if row:
        new_xp = row[0] + xp_gain
        new_level = row[1] + (1 if new_xp >= row[1] * 100 else 0)
        if new_xp >= row[1] * 100:
            new_xp = 0
        new_rank = max(0, row[2] + rank_delta)
        c.execute("UPDATE users SET xp = ?, level = ?, rank_points = ? WHERE gmail = ?", (new_xp, new_level, new_rank, gmail))
        conn.commit()
    conn.close()
    return jsonify({"status": "ok", "rank_delta": rank_delta})

def run_bot():
    bot.infinity_polling(skip_pending=True)

# تشغيل البوت في الخلفية ليعمل مع Gunicorn على Render
threading.Thread(target=run_bot, daemon=True).start()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
  
