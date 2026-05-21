import sqlite3
import logging
from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

# ==========================================
# ⚙️ НАСТРОЙКИ БОТА — ЗАПОЛНИ ПЕРЕД ЗАПУСКОМ
# ==========================================
BOT_TOKEN = "ВАШ_ТОКЕН_ОТ_BOTFATHER"  # Токен твоего бота
ADMIN_ID = 123456789                  # Твой Telegram ID (чтобы приходили заявки)
TON_WALLET = "UQBb2Kf7pIUVKsZ5eZj_oZJVHlvoH6pCWTR2SSsjoW0sNmWf"  # Кошелек для приема TON
DB_FILE = "bot.db"                    # Имя файла базы данных

# ID твоего друга и его персональная скидка (10%)
FRIEND_ID = 8975557973
FRIEND_DISCOUNT = 0.10

# Фиксированная сетка цен: сколько TON стоит определенное количество USDT
RATES = {
    1000: 2.04, 2000: 3.50, 3000: 4.47, 4000: 4.95, 5000: 5.68,
    6000: 6.41, 7000: 6.90, 8000: 7.38, 9000: 8.60, 10000: 9.81,
    11000: 10.54, 12000: 11.27, 13000: 11.99, 14000: 12.72, 15000: 13.45,
    16000: 14.18, 17000: 14.91, 18000: 15.63, 19000: 16.36, 20000: 17.09,
    21000: 17.58, 22000: 18.06, 23000: 18.55, 24000: 19.03, 25000: 19.27,
    26000: 19.52, 27000: 19.76, 28000: 20.00, 29000: 20.25, 30000: 19.52,
    31000: 19.76, 32000: 20.00, 33000: 20.25, 34000: 20.49, 35000: 20.73,
    36000: 20.97, 37000: 21.22, 38000: 21.46, 39000: 21.70, 40000: 21.94,
    41000: 22.19, 42000: 22.43, 43000: 22.67, 44000: 22.92, 45000: 23.16,
    46000: 23.40, 47000: 23.64, 48000: 23.79, 49000: 24.03, 50000: 24.27
}

logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)

# ==========================================
# 🗄️ БАЗА ДАННЫХ (SQLite)
# ==========================================
def get_conn():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id       INTEGER PRIMARY KEY,
            username      TEXT,
            wallet        TEXT DEFAULT NULL,
            spent_usdt    REAL DEFAULT 0,
            received_usdt REAL DEFAULT 0,
            created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER,
            asset      TEXT,
            amount     REAL,
            paid_ton   REAL,
            memo       TEXT,
            status     TEXT DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            text       TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = get_conn()
    user = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
    conn.close()
    return user

def create_user(user_id, username):
    conn = get_conn()
    conn.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (user_id, username))
    conn.commit()
    conn.close()

def set_wallet(user_id, wallet):
    conn = get_conn()
    conn.execute("UPDATE users SET wallet = ? WHERE user_id = ?", (wallet, user_id))
    conn.commit()
    conn.close()

def create_transaction(user_id, asset, amount, paid_ton, memo):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "INSERT INTO transactions (user_id, asset, amount, paid_ton, memo) VALUES (?, ?, ?, ?, ?)",
        (user_id, asset, amount, paid_ton, memo)
    )
    tx_id = c.lastrowid
    conn.commit()
    conn.close()
    return tx_id

def approve_transaction(tx_id):
    conn = get_conn()
    tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
    if tx and tx["status"] == 'pending':
        conn.execute("UPDATE transactions SET status = 'approved' WHERE id = ?", (tx_id,))
        conn.execute(
            "UPDATE users SET spent_usdt = spent_usdt + ?, received_usdt = received_usdt + ? WHERE user_id = ?",
            (tx["paid_ton"], tx["amount"], tx["user_id"])
        )
    conn.commit()
    conn.close()
    return tx

def reject_transaction(tx_id):
    conn = get_conn()
    tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
    if tx and tx["status"] == 'pending':
        conn.execute("UPDATE transactions SET status = 'rejected' WHERE id = ?", (tx_id,))
    conn.commit()
    conn.close()
    return tx

def get_user_history(user_id, limit=10):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM transactions WHERE user_id = ? ORDER BY created_at DESC LIMIT ?", (user_id, limit)).fetchall()
    conn.close()
    return rows

def add_notification(text):
    conn = get_conn()
    conn.execute("INSERT INTO notifications (text) VALUES (?)", (text,))
    conn.commit()
    conn.close()

def get_notifications(limit=5):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM notifications ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return rows

def get_all_user_ids():
    conn = get_conn()
    rows = conn.execute("SELECT user_id FROM users").fetchall()
    conn.close()
    return [r["user_id"] for r in rows]

# ==========================================
# 🎹 КЛАВИАТУРЫ (Reply и Inline)
# ==========================================
def main_menu():
    return ReplyKeyboardMarkup(
        [["Купить", "Адреса"], ["Профиль", "История"], ["Уведомления", "Документация"]],
        resize_keyboard=True
    )

def buy_menu():
    return ReplyKeyboardMarkup(
        [["💲 USDT", "💎 TON"], ["← Назад"]],
        resize_keyboard=True
    )

def back_only():
    return ReplyKeyboardMarkup([["← Назад"]], resize_keyboard=True)

def pay_or_back():
    return ReplyKeyboardMarkup([["Оплатить", "← Назад"]], resize_keyboard=True)

def sent_or_back():
    return ReplyKeyboardMarkup([["Отправил!", "← Назад"]], resize_keyboard=True)

def admin_approve_kb(tx_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Подтвердить", callback_data=f"approve_{tx_id}"),
            InlineKeyboardButton("❌ Отклонить",   callback_data=f"reject_{tx_id}")
        ]
    ])

# ==========================================
# 🧠 ЛОГИКА И ОБРАБОТЧИКИ ХЭНДЛЕРОВ
# ==========================================
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or f"id{user_id}"
    create_user(user_id, username)
    context.user_data['state'] = None
    await update.message.reply_text(f"👋 Привет, @{username}! Добро пожаловать в обменник.", reply_markup=main_menu())

async def show_documentation(update: Update):
    keyboard = [
        [InlineKeyboardButton("📄 Пользовательское соглашение", url="https://telegra.ph/Polzovatelskoe-Soglashenie-03-05-28")],
        [InlineKeyboardButton("🛡️ Политика безопасности", url="https://telegra.ph/Politika-Bezopasnosti-03-05")],
        [InlineKeyboardButton("🔒 Политика конфиденциальности", url="https://telegra.ph/Politika-Konfidencialnosti-03-05-45")],
        [InlineKeyboardButton("❓ Часто задаваемые вопросы (FAQ)", url="https://t.me/+YdJlxJoLAvg0YjY1")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "📚 *Официальная документация и справочные материалы:*\n\nВыберите интересующий вас документ из списка ниже:",
        parse_mode="Markdown",
        reply_markup=reply_markup
    )

async def notify_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    text = " ".join(context.args)
    if not text:
        await update.message.reply_text("Использование: /notify Текст уведомления")
        return
    
    add_notification(text)
    user_ids = get_all_user_ids()
    count = 0
    for u_id in user_ids:
        try:
            await context.bot.send_message(chat_id=u_id, text=f"📢 *Новое уведомление:*\n\n{text}", parse_mode="Markdown")
            count += 1
        except Exception:
            pass
    await update.message.reply_text(f"Уведомление успешно разослано {count} пользователям.")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text
    user_id = update.effective_user.id
    username = update.effective_user.username or f"id{user_id}"
    
    create_user(user_id, username)
    state = context.user_data.get('state')

    # Глобальные кнопки меню (доступны всегда)
    if text == "← Назад":
        context.user_data['state'] = None
        await update.message.reply_text("Возвращаемся в главное меню.", reply_markup=main_menu())
        return
    elif text == "Документация":
        await show_documentation(update)
        return
    elif text == "Купить":
        context.user_data['state'] = 'BUY_MENU'
        await update.message.reply_text("Выберите актив для покупки:", reply_markup=buy_menu())
        return
    elif text == "Профиль":
        user = get_user(user_id)
        wallet = user['wallet'] if user['wallet'] else "Не привязан"
        msg = (
            f"👤 *Ваш профиль:*\n\n"
            f"🆔 Ваш ID: `{user_id}`\n"
            f"💳 BSC Кошелёк: `{wallet}`\n"
            f"📊 Всего потрачено: {user['spent_usdt']} TON\n"
            f"📥 Всего получено: {user['received_usdt']} USDT"
        )
        await update.message.reply_text(msg, parse_mode="Markdown")
        return
    elif text == "История":
        history = get_user_history(user_id)
        if not history:
            await update.message.reply_text("У вас ещё нет истории транзакций.")
            return
        msg = "📜 *История ваших последних операций:*\n\n"
        for tx in history:
            status_emoji = "⏳" if tx['status'] == 'pending' else "✅" if tx['status'] == 'approved' else "❌"
            msg += f"{status_emoji} Заявка №{tx['id']}: {tx['amount']} {tx['asset']} за {tx['paid_ton']} TON ({tx['status']})\n"
        await update.message.reply_text(msg, parse_mode="Markdown")
        return
    elif text == "Уведомления":
        notes = get_notifications()
        if not notes:
            await update.message.reply_text("Уведомлений пока нет.")
            return
        msg = "📢 *Последние важные уведомления:*\n\n"
        for n in notes:
            msg += f"🔹 {n['text']} _({n['created_at']})_\n\n"
        await update.message.reply_text(msg, parse_mode="Markdown")
        return
    elif text == "Адреса":
        user = get_user(user_id)
        wallet = user['wallet'] if user['wallet'] else "Не указан"
        await update.message.reply_text(
            f"💳 Ваш текущий адрес кошелька BSC (BEP-20):\n`{wallet}`\n\n"
            f"Чтобы изменить или привязать кошелёк, выберите пункт 'Купить' и создайте заявку.",
            reply_markup=main_menu(), parse_mode="Markdown"
        )
        return

    # Состояния процесса покупки
    if state == 'BUY_MENU':
        if text == "💲 USDT":
            context.user_data['state'] = 'WAITING_AMOUNT'
            await update.message.reply_text(
                "Введите сумму USDT, которую вы хотите приобрести.\n"
                "⚠️ *Только тысячные число* (например: 1000, 2000, 5000 и т.д. до 50000):",
                reply_markup=back_only(), parse_mode="Markdown"
            )
        elif text == "💎 TON":
            await update.message.reply_text("Покупка TON временно недоступна. Пожалуйста, выберите 💲 USDT.")
        return

    elif state == 'WAITING_AMOUNT':
        try:
            amount = int(text)
            if amount % 1000 != 0 or amount not in RATES:
                await update.message.reply_text("❌ Только тысячные число! Введите корректное число (например: 1000, 2000...):")
                return
            
            context.user_data['buy_amount'] = amount
            base_ton = RATES[amount]
            
            # Логика скидки для друга
            if user_id == FRIEND_ID:
                final_ton = round(base_ton * (1 - FRIEND_DISCOUNT), 2)
                context.user_data['is_discounted'] = True
            else:
                final_ton = base_ton
                context.user_data['is_discounted'] = False
                
            context.user_data['ton_price'] = final_ton
            context.user_data['state'] = 'WAITING_BSC'
            
            discount_note = "🎁 *Вам доступна скидка друга 10%!*\n" if context.user_data['is_discounted'] else ""
            await update.message.reply_text(
                f"✅ Сумма: {amount} USDT принята.\n"
                f"{discount_note}"
                f"💎 Цена к оплате: *{final_ton} TON*\n\n"
                f"Теперь введите ваш кошелёк *BSC (Binance Smart Chain / BEP-20)* для отправки вам USDT:",
                reply_markup=back_only(), parse_mode="Markdown"
            )
        except ValueError:
            await update.message.reply_text("❌ Пожалуйста, введите числовое значение кратное 1000.")
        return

    elif state == 'WAITING_BSC':
        if len(text) < 20 or not text.startswith("0x"):
            await update.message.reply_text("❌ Некорректный BSC адрес. Кошелек должен начинаться на '0x'. Попробуйте еще раз:")
            return
        
        context.user_data['bsc_address'] = text
        set_wallet(user_id, text)  # Сохраняем кошелёк в профиль
        
        amount = context.user_data['buy_amount']
        final_ton = context.user_data['ton_price']
        context.user_data['state'] = 'CONFIRM_ORDER'
        
        confirm_msg = (
            f"🧾 *Проверьте детали вашего заказа:*\n\n"
            f"📦 Актив: `USDT (BEP-20)`\n"
            f"🔢 Количество: `{amount} USDT`\n"
            f"💎 Сумма к оплате: `{final_ton} TON`\n"
            f"🌐 Получатель (Ваш BSC адрес):\n`{text}`\n\n"
            f"Все данные верны? Нажмите «Оплатить», чтобы получить реквизиты."
        )
        await update.message.reply_text(confirm_msg, reply_markup=pay_or_back(), parse_mode="Markdown")
        return

    elif state == 'CONFIRM_ORDER':
        if text == "Оплатить":
            amount = context.user_data['buy_amount']
            final_ton = context.user_data['ton_price']
            
            tx_id = create_transaction(user_id, "USDT", amount, final_ton, f"Order {amount}")
            context.user_data['current_tx_id'] = tx_id
            context.user_data['state'] = 'WAITING_PAYMENT'
            
            pay_instructions = (
                f"⚠️ *ИНСТРУКЦИЯ ПО ОПЛАТЕ* (Заявка №{tx_id})\n\n"
                f"Для совершения обмена отправьте ровно *{final_ton} TON* на кошелёк:\n"
                f"`{TON_WALLET}`\n\n"
                f"❗ *ОБЯЗАТЕЛЬНО* укажите в поле комментарий (MEMO / Код) номер вашей заявки:\n"
                f"`{tx_id}`\n\n"
                f"После перевода средств обязательно нажмите кнопку *«Отправил!»* ниже."
            )
            await update.message.reply_text(pay_instructions, reply_markup=sent_or_back(), parse_mode="Markdown")
        return

    elif state == 'WAITING_PAYMENT':
        if text == "Отправил!":
            tx_id = context.user_data.get('current_tx_id')
            amount = context.user_data.get('buy_amount')
            final_ton = context.user_data.get('ton_price')
            bsc_address = context.user_data.get('bsc_address')
            
            await update.message.reply_text(
                "🎉 *Ваша заявка успешно отправлена на проверку администратору.*\n\n"
                "После проверки зачисления TON, купленные USDT поступят на ваш BSC кошелек. Ожидайте уведомления.",
                reply_markup=main_menu(), parse_mode="Markdown"
            )
            
            discount_info = " (Скидка 10% друга)" if context.user_data.get('is_discounted') else ""
            admin_msg = (
                f"🚨 *ПОСТУПИЛА НОВАЯ ЗАЯВКА НА ПРОВЕРКУ!* (№`{tx_id}`)\n\n"
                f"👤 Клиент: @{username} (ID: `{user_id}`)\n"
                f"💵 Сумма: `{amount} USDT`\n"
                f"💎 Ожидаемая оплата: `{final_ton} TON`{discount_info}\n"
                f"🔑 Обязательный Memo/Комментарий: `{tx_id}`\n"
                f"🌐 BSC адрес для перевода USDT:\n`{bsc_address}`"
            )
            
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=admin_msg,
                reply_markup=admin_approve_kb(tx_id),
                parse_mode="Markdown"
            )
            context.user_data['state'] = None
        return

# ==========================================
# ⚡ ОБРАБОТКА ДЕЙСТВИЙ АДМИНИСТРАТОРА (Кнопки)
# ==========================================
async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.from_user.id != ADMIN_ID:
        return

    data = query.data
    if data.startswith("approve_"):
        tx_id = int(data.split("_")[1])
        tx = approve_transaction(tx_id)
        if tx:
            await query.edit_message_text(f"{query.message.text}\n\n✅ *Подтверждено администратором!*", parse_mode="Markdown")
            try:
                await context.bot.send_message(
                    chat_id=tx["user_id"],
                    text=f"✅ *Ваша заявка №{tx_id} подтверждена!* {tx['amount']} USDT отправлены на ваш BSC кошелёк.",
                    parse_mode="Markdown"
                )
            except Exception:
                pass
                
    elif data.startswith("reject_"):
        tx_id = int(data.split("_")[1])
        tx = reject_transaction(tx_id)
        if tx:
            await query.edit_message_text(f"{query.message.text}\n\n❌ *Отклонено администратором!*", parse_mode="Markdown")
            try:
                await context.bot.send_message(
                    chat_id=tx["user_id"],
                    text=f"❌ *Ваша заявка №{tx_id} отклонена администратором.* Оплата не была получена или указаны неверные данные.",
                    parse_mode="Markdown"
                )
            except Exception:
                pass

# ==========================================
# 🚀 ЗАПУСК БОТА
# ==========================================
if __name__ == '__main__':
    init_db()  # Инициализация базы данных
    
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("notify", notify_command))
    app.add_handler(CallbackQueryHandler(admin_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    print("🤖 Бот успешно запущен и готов к работе...")
    app.run_polling()