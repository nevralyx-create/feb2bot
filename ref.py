import telebot
from telebot import types
import sqlite3
import time
from datetime import datetime
import threading
import os

# Configurazioni
TOKEN = "8643044028:AAHPCGzbda3-28yK1YbYZ1it0KnMQmaHhu0"
CHANNEL_ID = -1003785582826  # ID del canale
ADMIN_ID = 8031298588
BOT_USERNAME = "FreeEthLesterBot"
WITHDRAW_CONTACT = "@pippa"  # Contatto per i prelievi

# Inizializza il bot
bot = telebot.TeleBot(TOKEN)

# Inizializza il database
def init_db():
    conn = sqlite3.connect('febl_bot.db', check_same_thread=False)
    cursor = conn.cursor()
    
    # Tabella utenti
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            eth_address TEXT,
            points INTEGER DEFAULT 0,
            referrer_id INTEGER,
            joined_date TIMESTAMP,
            is_banned BOOLEAN DEFAULT 0,
            is_admin BOOLEAN DEFAULT 0,
            has_withdrawn BOOLEAN DEFAULT 0
        )
    ''')
    
    # Tabella per tracciare i referral
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER,
            referred_id INTEGER,
            date TIMESTAMP,
            is_active BOOLEAN DEFAULT 1
        )
    ''')
    
    # Tabella per tracciare i withdraw
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            eth_address TEXT,
            points_used INTEGER,
            date TIMESTAMP,
            status TEXT DEFAULT 'pending'
        )
    ''')
    
    # Aggiungi l'admin se non esiste
    cursor.execute('''
        INSERT OR IGNORE INTO users (user_id, username, joined_date, is_admin)
        VALUES (?, ?, ?, ?)
    ''', (ADMIN_ID, "admin", datetime.now(), 1))
    
    conn.commit()
    conn.close()

init_db()

# Funzioni di utilità
def get_db():
    return sqlite3.connect('febl_bot.db', check_same_thread=False)

def is_user_banned(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT is_banned FROM users WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result and result[0] == 1

def is_user_admin(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT is_admin FROM users WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result and result[0] == 1

def is_user_in_channel(user_id):
    try:
        member = bot.get_chat_member(CHANNEL_ID, user_id)
        return member.status in ['member', 'administrator', 'creator']
    except:
        return False

def get_user_points(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT points FROM users WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else 0

def add_point(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET points = points + 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

def remove_point(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET points = points - 1 WHERE user_id = ? AND points > 0", (user_id,))
    conn.commit()
    conn.close()

def get_referral_stats(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id = ? AND is_active = 1", (user_id,))
    active = cursor.fetchone()[0]
    cursor.execute("SELECT points FROM users WHERE user_id = ?", (user_id,))
    points = cursor.fetchone()
    conn.close()
    return active, points[0] if points else 0

def get_leaderboard():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT username, points FROM users 
        WHERE points > 0 AND username IS NOT NULL 
        ORDER BY points DESC LIMIT 10
    ''')
    result = cursor.fetchall()
    conn.close()
    return result

def send_admin_notification(message):
    try:
        bot.send_message(ADMIN_ID, message)
    except:
        pass

def has_withdrawn_before(user_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT has_withdrawn FROM users WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result and result[0] == 1

# Gestione referral
def process_referral(referred_id, referrer_id):
    if referred_id == referrer_id:
        return
    
    conn = get_db()
    cursor = conn.cursor()
    
    # Controlla se il referral esiste già
    cursor.execute("SELECT * FROM referrals WHERE referred_id = ?", (referred_id,))
    if cursor.fetchone():
        conn.close()
        return
    
    # Aggiungi il referral
    cursor.execute('''
        INSERT INTO referrals (referrer_id, referred_id, date, is_active)
        VALUES (?, ?, ?, 1)
    ''', (referrer_id, referred_id, datetime.now()))
    
    # Aggiungi punto al referrer
    cursor.execute("UPDATE users SET points = points + 1 WHERE user_id = ?", (referrer_id,))
    
    conn.commit()
    
    # Ottieni informazioni per la notifica
    cursor.execute("SELECT username, points FROM users WHERE user_id = ?", (referrer_id,))
    referrer_info = cursor.fetchone()
    conn.close()
    
    # Notifica il referrer
    try:
        referred_user = bot.get_chat(referred_id)
        username = referred_user.username or referred_user.first_name
        
        points = get_user_points(referrer_id)
        bot.send_message(referrer_id, 
            f"🎉 @{referrer_info[0] if referrer_info[0] else 'User'} joined through your referral link!\n"
            f"✨ +1 point!\n"
            f"📊 You now have {points}/150 points!"
        )
    except:
        pass

# Keyboard markup
def main_keyboard():
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn_stats = types.KeyboardButton("📊 My Stats")
    btn_link = types.KeyboardButton("🔗 My Referral Link")
    btn_leaderboard = types.KeyboardButton("🏆 Leaderboard")
    btn_address = types.KeyboardButton("💰 Set ETH Address")
    btn_withdraw = types.KeyboardButton("💸 Withdraw ETH")
    keyboard.add(btn_stats, btn_link, btn_leaderboard, btn_address, btn_withdraw)
    return keyboard

def admin_keyboard():
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    btn_stats = types.KeyboardButton("📊 My Stats")
    btn_link = types.KeyboardButton("🔗 My Referral Link")
    btn_leaderboard = types.KeyboardButton("🏆 Leaderboard")
    btn_address = types.KeyboardButton("💰 Set ETH Address")
    btn_withdraw = types.KeyboardButton("💸 Withdraw ETH")
    btn_admin = types.KeyboardButton("🔧 Admin Panel")
    keyboard.add(btn_stats, btn_link, btn_leaderboard, btn_address, btn_withdraw, btn_admin)
    return keyboard

# Comando start
@bot.message_handler(commands=['start'])
def start_command(message):
    user_id = message.from_user.id
    
    # Controlla se l'utente è bannato
    if is_user_banned(user_id):
        bot.send_message(user_id, "🚫 You have been banned from using this bot.")
        return
    
    # Estrai il referrer dall'argomento start
    args = message.text.split()
    referrer_id = None
    if len(args) > 1:
        try:
            referrer_id = int(args[1])
        except:
            pass
    
    # Registra l'utente se non esiste
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    if not cursor.fetchone():
        cursor.execute('''
            INSERT INTO users (user_id, username, joined_date, referrer_id)
            VALUES (?, ?, ?, ?)
        ''', (user_id, message.from_user.username, datetime.now(), referrer_id))
        conn.commit()
        
        # Processa il referral se presente
        if referrer_id and referrer_id != user_id:
            process_referral(user_id, referrer_id)
    
    conn.close()
    
    # Messaggio iniziale con pulsante per il canale
    markup = types.InlineKeyboardMarkup()
    btn_channel = types.InlineKeyboardButton("📢 Join Channel", url="https://t.me/+K_-7CZySSOk3NzJk")
    btn_check = types.InlineKeyboardButton("✅ Check Membership", callback_data="check_membership")
    markup.add(btn_channel, btn_check)
    
    bot.send_message(user_id, 
        "🚀 *Welcome to F.E.B.L (Free ETH by Lester)*\n\n"
        "To access the bot and start earning, you must first join our official channel.\n\n"
        "🔒 *This is required to use all features of the bot.*\n\n"
        "👉 *Please join the channel below, then press \"Check Membership\"*",
        parse_mode="Markdown",
        reply_markup=markup)

# Callback per il check del canale
@bot.callback_query_handler(func=lambda call: call.data == "check_membership")
def check_membership(call):
    user_id = call.from_user.id
    
    if is_user_banned(user_id):
        bot.answer_callback_query(call.id, "You are banned from using this bot.")
        return
    
    if is_user_in_channel(user_id):
        # Mostra foto welcome se disponibile
        try:
            with open('welcome.jpg', 'rb') as photo:
                bot.send_photo(user_id, photo, caption=
                    "✅ *Access Granted!*\n\n"
                    "*Welcome to F.E.B.L (Free ETH by Lester)* 🚀\n\n"
                    "*To get started, click the button below:*\n"
                    "🔘 *Generate Referral Link*\n\n"
                    "*You will receive your personal referral link to share.*\n\n"
                    "📈 *How it works:*\n"
                    "• *Every user who joins the bot using your link = +1 point*\n"
                    "• *If that user leaves the bot = -1 point*\n\n"
                    "💰 *Earn $50 in ETH for every 150 points collected.*\n\n"
                    "📢 *Share your link anywhere and grow your points to start earning.*\n\n"
                    "*Good luck* 🍀",
                    parse_mode="Markdown")
        except:
            bot.send_message(user_id,
                "✅ *Access Granted!*\n\n"
                "*Welcome to F.E.B.L (Free ETH by Lester)* 🚀\n\n"
                "*To get started, click the button below:*\n"
                "🔘 *Generate Referral Link*\n\n"
                "*You will receive your personal referral link to share.*\n\n"
                "📈 *How it works:*\n"
                "• *Every user who joins the bot using your link = +1 point*\n"
                "• *If that user leaves the bot = -1 point*\n\n"
                "💰 *Earn $50 in ETH for every 150 points collected.*\n\n"
                "📢 *Share your link anywhere and grow your points to start earning.*\n\n"
                "*Good luck* 🍀",
                parse_mode="Markdown")
        
        # Mostra la keyboard appropriata
        if is_user_admin(user_id):
            bot.send_message(user_id, "Choose an option:", reply_markup=admin_keyboard())
        else:
            bot.send_message(user_id, "Choose an option:", reply_markup=main_keyboard())
    else:
        bot.answer_callback_query(call.id, "You haven't joined the channel yet! Please join and try again.", show_alert=True)

# Gestione messaggi
@bot.message_handler(func=lambda message: True)
def handle_messages(message):
    user_id = message.from_user.id
    
    if is_user_banned(user_id):
        bot.send_message(user_id, "🚫 You have been banned from using this bot.")
        return
    
    if not is_user_in_channel(user_id):
        markup = types.InlineKeyboardMarkup()
        btn_channel = types.InlineKeyboardButton("📢 Join Channel", url="https://t.me/+7GNPGyFruXRlODg0")
        btn_check = types.InlineKeyboardButton("✅ Check Membership", callback_data="check_membership")
        markup.add(btn_channel, btn_check)
        bot.send_message(user_id, "Please join the channel first to use the bot.", reply_markup=markup)
        return
    
    if message.text == "🔗 My Referral Link":
        # Controlla se l'utente ha impostato l'indirizzo ETH
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT eth_address FROM users WHERE user_id = ?", (user_id,))
        result = cursor.fetchone()
        conn.close()
        
        if not result[0]:
            msg = bot.send_message(user_id, "💰 *Please set your ETH address first to receive rewards!*\n\nSend your ETH wallet address:", parse_mode="Markdown")
            bot.register_next_step_handler(msg, set_eth_address)
            return
        
        referral_link = f"https://t.me/{BOT_USERNAME}?start={user_id}"
        bot.send_message(user_id, f"🔗 *Your Referral Link:*\n`{referral_link}`\n\nShare this link to earn points!", parse_mode="Markdown")
    
    elif message.text == "📊 My Stats":
        points = get_user_points(user_id)
        remaining = 150 - points if points < 150 else 0
        bot.send_message(user_id, f"📊 *Your Stats:*\n\n✨ Points: {points}/150\n🎯 Remaining: {remaining}\n💰 Reward: {'$50 ETH' if points >= 150 else 'Not yet'}",
                        parse_mode="Markdown")
    
    elif message.text == "🏆 Leaderboard":
        leaderboard = get_leaderboard()
        if leaderboard:
            text = "🏆 *Top 10 Referrers:*\n\n"
            for i, (username, points) in enumerate(leaderboard, 1):
                text += f"{i}. @{username if username else 'Anonymous'} - {points} points\n"
            bot.send_message(user_id, text, parse_mode="Markdown")
        else:
            bot.send_message(user_id, "No one has points yet! Be the first!")
    
    elif message.text == "💰 Set ETH Address":
        msg = bot.send_message(user_id, "💰 *Please send your ETH wallet address:*", parse_mode="Markdown")
        bot.register_next_step_handler(msg, set_eth_address)
    
    elif message.text == "💸 Withdraw ETH":
        handle_withdraw(user_id)
    
    elif message.text == "🔧 Admin Panel" and is_user_admin(user_id):
        show_admin_panel(user_id)
    
    else:
        bot.send_message(user_id, "Please use the buttons below to navigate the bot.", reply_markup=main_keyboard())

def set_eth_address(message):
    user_id = message.from_user.id
    address = message.text.strip()
    
    # Validazione semplice dell'indirizzo ETH
    if address.startswith('0x') and len(address) == 42:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET eth_address = ? WHERE user_id = ?", (address, user_id))
        conn.commit()
        conn.close()
        bot.send_message(user_id, "✅ *ETH address saved successfully!*\n\nYou can now generate your referral link.", parse_mode="Markdown")
    else:
        bot.send_message(user_id, "❌ *Invalid ETH address!*\nPlease send a valid Ethereum address (starts with 0x and is 42 characters long).", parse_mode="Markdown")

def handle_withdraw(user_id):
    points = get_user_points(user_id)
    
    # Controlla se ha già ritirato
    if has_withdrawn_before(user_id):
        bot.send_message(user_id, "⚠️ *You have already withdrawn your reward!*\n\nEach user can only withdraw once.", parse_mode="Markdown")
        return
    
    # Controlla se ha abbastanza punti
    if points < 150:
        remaining = 150 - points
        bot.send_message(user_id, f"❌ *Cannot withdraw yet!*\n\nYou need {remaining} more points to reach 150.\n\n📊 Current points: {points}/150\n🎯 Keep sharing your referral link to earn more points!", parse_mode="Markdown")
        return
    
    # Controlla se ha impostato l'indirizzo ETH
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT eth_address FROM users WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    
    if not result or not result[0]:
        bot.send_message(user_id, "⚠️ *Please set your ETH address first!*\n\nUse the '💰 Set ETH Address' button to add your wallet address before withdrawing.", parse_mode="Markdown")
        return
    
    # Procedi con il withdraw
    eth_address = result[0]
    
    # Registra la richiesta di withdraw
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO withdrawals (user_id, eth_address, points_used, date, status)
        VALUES (?, ?, ?, ?, 'pending')
    ''', (user_id, eth_address, points, datetime.now()))
    
    # Segna l'utente come "ha ritirato"
    cursor.execute("UPDATE users SET has_withdrawn = 1 WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()
    
    # Invia conferma all'utente
    bot.send_message(user_id, 
        f"✅ *Withdrawal Request Submitted!*\n\n"
        f"💰 Amount: $50 in ETH\n"
        f"📍 Address: `{eth_address}`\n\n"
        f"📞 *Contact {WITHDRAW_CONTACT} to complete your withdrawal.*\n\n"
        f"Please send your withdrawal request ID and wallet address to {WITHDRAW_CONTACT} to receive your reward.",
        parse_mode="Markdown")
    
    # Notifica l'admin
    send_admin_notification(
        f"💰 *New Withdrawal Request!*\n\n"
        f"👤 User: @{message.from_user.username or 'No username'} (ID: {user_id})\n"
        f"💰 Amount: $50 ETH\n"
        f"📍 Address: `{eth_address}`\n"
        f"📊 Points used: {points}\n"
        f"📅 Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        f"Contact the user at: tg://user?id={user_id}"
    )

def show_admin_panel(user_id):
    keyboard = types.InlineKeyboardMarkup(row_width=2)
    btn_broadcast = types.InlineKeyboardButton("📢 Broadcast Message", callback_data="admin_broadcast")
    btn_stats = types.InlineKeyboardButton("📊 Total Users", callback_data="admin_stats")
    btn_ban = types.InlineKeyboardButton("🔨 Ban User", callback_data="admin_ban")
    btn_unban = types.InlineKeyboardButton("🔓 Unban User", callback_data="admin_unban")
    btn_withdrawals = types.InlineKeyboardButton("💰 Pending Withdrawals", callback_data="admin_withdrawals")
    keyboard.add(btn_broadcast, btn_stats, btn_ban, btn_unban, btn_withdrawals)
    
    bot.send_message(user_id, "🔧 *Admin Panel*\n\nChoose an action:", parse_mode="Markdown", reply_markup=keyboard)

# Admin callbacks
@bot.callback_query_handler(func=lambda call: call.data.startswith('admin_'))
def admin_actions(call):
    user_id = call.from_user.id
    
    if not is_user_admin(user_id):
        bot.answer_callback_query(call.id, "You are not authorized to use admin commands.")
        return
    
    if call.data == "admin_broadcast":
        bot.answer_callback_query(call.id)
        msg = bot.send_message(user_id, "📢 *Send the message you want to broadcast:*\n\nYou can also send a photo with caption.", parse_mode="Markdown")
        bot.register_next_step_handler(msg, broadcast_message)
    
    elif call.data == "admin_stats":
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users")
        total_users = cursor.fetchone()[0]
        cursor.execute("SELECT SUM(points) FROM users")
        total_points = cursor.fetchone()[0] or 0
        cursor.execute("SELECT COUNT(*) FROM withdrawals WHERE status = 'pending'")
        pending_withdrawals = cursor.fetchone()[0]
        conn.close()
        
        bot.answer_callback_query(call.id)
        bot.send_message(user_id, 
            f"📊 *Bot Statistics:*\n\n"
            f"👥 Total Users: {total_users}\n"
            f"⭐ Total Points: {total_points}\n"
            f"💰 Total Rewards: ${(total_points//150)*50} ETH\n"
            f"⏳ Pending Withdrawals: {pending_withdrawals}")
    
    elif call.data == "admin_ban":
        bot.answer_callback_query(call.id)
        msg = bot.send_message(user_id, "🔨 *Enter the user ID to ban:*\n\nYou can get user IDs from the database or by forwarding a user's message to this bot.")
        bot.register_next_step_handler(msg, ban_user)
    
    elif call.data == "admin_unban":
        bot.answer_callback_query(call.id)
        msg = bot.send_message(user_id, "🔓 *Enter the user ID to unban:*")
        bot.register_next_step_handler(msg, unban_user)
    
    elif call.data == "admin_withdrawals":
        show_pending_withdrawals(user_id)

def show_pending_withdrawals(admin_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, user_id, eth_address, points_used, date 
        FROM withdrawals 
        WHERE status = 'pending' 
        ORDER BY date DESC
    ''')
    withdrawals = cursor.fetchall()
    conn.close()
    
    if not withdrawals:
        bot.send_message(admin_id, "📭 No pending withdrawals at the moment.")
        return
    
    text = "💰 *Pending Withdrawals:*\n\n"
    for w in withdrawals[:10]:  # Mostra le ultime 10
        text += f"📌 *ID:* {w[0]}\n"
        text += f"👤 *User:* {w[1]}\n"
        text += f"📍 *Address:* `{w[2]}`\n"
        text += f"⭐ *Points:* {w[3]}\n"
        text += f"📅 *Date:* {w[4]}\n"
        text += "─" * 20 + "\n"
    
    text += f"\n📞 *Contact users via:* `tg://user?id=USER_ID`\n"
    text += f"✅ *After sending payment, mark as completed with:* /complete_withdraw ID"
    
    bot.send_message(admin_id, text, parse_mode="Markdown")

def broadcast_message(message):
    user_id = message.from_user.id
    
    if not is_user_admin(user_id):
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT user_id FROM users WHERE is_banned = 0")
    users = cursor.fetchall()
    conn.close()
    
    bot.send_message(user_id, f"📢 Broadcasting to {len(users)} users...")
    
    success = 0
    for user in users:
        try:
            if message.photo:
                bot.send_photo(user[0], message.photo[-1].file_id, caption=message.caption)
            else:
                bot.send_message(user[0], message.text)
            success += 1
            time.sleep(0.05)  # Per evitare rate limit
        except:
            pass
    
    bot.send_message(user_id, f"✅ Broadcast completed!\n\nSent to {success}/{len(users)} users.")

def ban_user(message):
    user_id = message.from_user.id
    target_id = int(message.text.strip())
    
    if not is_user_admin(user_id):
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET is_banned = 1 WHERE user_id = ?", (target_id,))
    conn.commit()
    conn.close()
    
    bot.send_message(user_id, f"✅ User {target_id} has been banned.")
    
    # Notifica l'utente bannato
    try:
        bot.send_message(target_id, "🚫 You have been banned from using F.E.B.L bot.")
    except:
        pass

def unban_user(message):
    user_id = message.from_user.id
    target_id = int(message.text.strip())
    
    if not is_user_admin(user_id):
        return
    
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET is_banned = 0 WHERE user_id = ?", (target_id,))
    conn.commit()
    conn.close()
    
    bot.send_message(user_id, f"✅ User {target_id} has been unbanned.")
    
    # Notifica l'utente sbloccato
    try:
        bot.send_message(target_id, "✅ You have been unbanned from F.E.B.L bot. You can now use the bot again.")
    except:
        pass

# Avvia il bot
if __name__ == "__main__":
    print("🤖 F.E.B.L Bot is running...")
    print(f"Bot username: {BOT_USERNAME}")
    print(f"Admin ID: {ADMIN_ID}")
    print(f"Withdraw contact: {WITHDRAW_CONTACT}")
    
    while True:
        try:
            bot.polling(none_stop=True, interval=0)
        except Exception as e:
            print(f"Error: {e}")
            time.sleep(5)