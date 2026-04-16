import asyncio
import json
import os
from datetime import datetime
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

# ========== КОНФИГ ==========
BOT_TOKEN = "8583615914:AAEV6TMNRrQzaJITWC_JIjXspuUVs-w3wY0"
SUPPORT_USERNAME = "An1luckk"

DATA_FILE = "bot_data.json"


# ========== ЗАГРУЗКА/СОХРАНЕНИЕ ==========
def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return {
                int(k): v for k, v in data.get("users", {}).items()
            }, data.get("deals", {}), data.get("deal_counter", 1)
    return {}, {}, 1


def save_data():
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump({
            "users": users_data,
            "deals": deals_db,
            "deal_counter": deal_counter
        }, f, indent=4, ensure_ascii=False)


users_data = {}
deals_db = {}
deal_counter = 1


# ========== FSM ==========
class EditRequisiteStates(StatesGroup):
    waiting_for_value = State()


class DealStates(StatesGroup):
    choose_role = State()
    choose_payment = State()
    ask_amount = State()
    ask_partner_username = State()
    ask_description = State()


# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========
def migrate_user_data(user_data):
    if "balances" not in user_data:
        user_data["balances"] = {
            "ton": 0.0,
            "stars": 0.0,
            "usdt": 0.0,
            "card": 0.0,
            "btc": 0.0
        }
    if "requisites" not in user_data:
        user_data["requisites"] = {
            "ton": "",
            "stars": "",
            "usdt": "",
            "card": "",
            "btc": ""
        }
    if "lang" not in user_data:
        user_data["lang"] = "ru"
    if "deals" not in user_data:
        user_data["deals"] = []
    if "username" not in user_data:
        user_data["username"] = None
    if "total_deals" not in user_data:
        user_data["total_deals"] = 0
    if "success_deals" not in user_data:
        user_data["success_deals"] = 0
    return user_data


def get_user(user_id):
    if user_id not in users_data:
        users_data[user_id] = {
            "balances": {
                "ton": 0.0,
                "stars": 0.0,
                "usdt": 0.0,
                "card": 0.0,
                "btc": 0.0
            },
            "lang": "ru",
            "requisites": {
                "ton": "",
                "stars": "",
                "usdt": "",
                "card": "",
                "btc": ""
            },
            "deals": [],
            "username": None,
            "total_deals": 0,
            "success_deals": 0
        }
        save_data()
    else:
        users_data[user_id] = migrate_user_data(users_data[user_id])
    return users_data[user_id]


def get_user_id_by_username(username):
    username = username.lower().strip()
    for uid, data in users_data.items():
        if data.get("username") and data["username"].lower() == username:
            return uid
    return None


def format_number(num):
    if num >= 1000000:
        return f"{num / 1000000:.1f}M"
    elif num >= 1000:
        return f"{num / 1000:.1f}K"
    return str(int(num)) if num == int(num) else f"{num:.2f}"


def get_status_text(status, lang):
    statuses = {
        "ru": {
            "waiting_payment": "⏳ Ожидает оплаты от покупателя",
            "payment_confirmed": "✅ Оплата подтверждена, ожидает отправки товара",
            "shipped": "📦 Товар отправлен, ожидает подтверждения получения",
            "completed": "🎉 Сделка завершена"
        },
        "en": {
            "waiting_payment": "⏳ Waiting for payment from buyer",
            "payment_confirmed": "✅ Payment confirmed, waiting for shipment",
            "shipped": "📦 Goods shipped, waiting for receipt confirmation",
            "completed": "🎉 Deal completed"
        }
    }
    return statuses[lang].get(status, status)


def get_status_emoji(status):
    emojis = {
        "waiting_payment": "⏳",
        "payment_confirmed": "✅",
        "shipped": "📦",
        "completed": "🎉"
    }
    return emojis.get(status, "❓")


def add_back_button(keyboard, user_id):
    """Добавляет кнопку назад в меню в любую клавиатуру"""
    lang = get_user(user_id)["lang"]
    back_text = "🔙 Назад в меню" if lang == "ru" else "🔙 Back to menu"

    # Проверяем, есть ли уже кнопка назад
    has_back = False
    for row in keyboard.inline_keyboard:
        for btn in row:
            if btn.callback_data == "back_to_menu":
                has_back = True
                break
        if has_back:
            break

    if not has_back:
        keyboard.inline_keyboard.append([InlineKeyboardButton(text=back_text, callback_data="back_to_menu")])

    return keyboard


# ========== КЛАВИАТУРЫ ==========
def main_menu_keyboard(user_id):
    lang = get_user(user_id)["lang"]
    user = get_user(user_id)

    total_balance = sum(user["balances"].values())

    if lang == "ru":
        text = (
            f"👑 *ГЛАВНОЕ МЕНЮ* 👑\n\n"
            f"👤 Ваш ID: `{user_id}`\n"
            f"💰 Общий баланс: `{format_number(total_balance)}` ед.\n"
            f"🏆 Успешных сделок: `{user['success_deals']}`\n\n"
            f"✨ Выберите действие:"
        )
        buttons = [
            [InlineKeyboardButton(text=f"👛 Мои реквизиты", callback_data="show_requisites")],
            [InlineKeyboardButton(text=f"🔄 Создать сделку", callback_data="create_deal")],
            [InlineKeyboardButton(text=f"💰 Балансы", callback_data="show_balances")],
            [InlineKeyboardButton(text=f"📋 Мои сделки", callback_data="my_deals")],
            [InlineKeyboardButton(text=f"🌐 Язык", callback_data="change_lang")],
            [InlineKeyboardButton(text=f"🆘 Техподдержка", callback_data="support")]
        ]
    else:
        text = (
            f"👑 *MAIN MENU* 👑\n\n"
            f"👤 Your ID: `{user_id}`\n"
            f"💰 Total balance: `{format_number(total_balance)}` units\n"
            f"🏆 Successful deals: `{user['success_deals']}`\n\n"
            f"✨ Choose action:"
        )
        buttons = [
            [InlineKeyboardButton(text=f"👛 My requisites", callback_data="show_requisites")],
            [InlineKeyboardButton(text=f"🔄 Create deal", callback_data="create_deal")],
            [InlineKeyboardButton(text=f"💰 Balances", callback_data="show_balances")],
            [InlineKeyboardButton(text=f"📋 My deals", callback_data="my_deals")],
            [InlineKeyboardButton(text=f"🌐 Language", callback_data="change_lang")],
            [InlineKeyboardButton(text=f"🆘 Support", callback_data="support")]
        ]

    return text, InlineKeyboardMarkup(inline_keyboard=buttons)


def requisites_keyboard(user_id):
    lang = get_user(user_id)["lang"]
    req = get_user(user_id)["requisites"]

    ton_status = "✅" if req['ton'] else "❌"
    stars_status = "✅" if req['stars'] else "❌"
    usdt_status = "✅" if req['usdt'] else "❌"
    card_status = "✅" if req['card'] else "❌"
    btc_status = "✅" if req['btc'] else "❌"

    ton_text = f"💎 TON: {ton_status} {req['ton'][:15] + '...' if len(req['ton']) > 15 else req['ton'] or 'не указан'}"
    stars_text = f"⭐ Stars: {stars_status} {req['stars'][:15] + '...' if len(req['stars']) > 15 else req['stars'] or 'не указан'}"
    usdt_text = f"💵 USDT: {usdt_status} {req['usdt'][:15] + '...' if len(req['usdt']) > 15 else req['usdt'] or 'не указан'}"
    card_text = f"💳 Card: {card_status} {req['card'][:15] + '...' if len(req['card']) > 15 else req['card'] or 'не указана'}"
    btc_text = f"₿ BTC: {btc_status} {req['btc'][:15] + '...' if len(req['btc']) > 15 else req['btc'] or 'не указан'}"

    buttons = [
        [InlineKeyboardButton(text=ton_text, callback_data="edit_ton")],
        [InlineKeyboardButton(text=stars_text, callback_data="edit_stars")],
        [InlineKeyboardButton(text=usdt_text, callback_data="edit_usdt")],
        [InlineKeyboardButton(text=card_text, callback_data="edit_card")],
        [InlineKeyboardButton(text=btc_text, callback_data="edit_btc")],
    ]

    back_text = "🔙 Назад в меню" if lang == "ru" else "🔙 Back to menu"
    buttons.append([InlineKeyboardButton(text=back_text, callback_data="back_to_menu")])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def balances_keyboard(user_id):
    lang = get_user(user_id)["lang"]
    balances = get_user(user_id)["balances"]

    text = (
        f"💰 *ВАШИ БАЛАНСЫ* 💰\n\n"
        f"▫️▪️▫️▪️▫️▪️▫️▪️▫️▪️▫️▪️\n"
        f"💎 TON: `{format_number(balances['ton'])}`\n"
        f"⭐ Stars: `{format_number(balances['stars'])}`\n"
        f"💵 USDT: `{format_number(balances['usdt'])}`\n"
        f"💳 Card: `{format_number(balances['card'])}` ₽\n"
        f"₿ BTC: `{format_number(balances['btc'])}`\n"
        f"▫️▪️▫️▪️▫️▪️▫️▪️▫️▪️▫️▪️\n\n"
        f"✨ *Выберите валюту для вывода:*"
    ) if lang == "ru" else (
        f"💰 *YOUR BALANCES* 💰\n\n"
        f"▫️▪️▫️▪️▫️▪️▫️▪️▫️▪️▫️▪️\n"
        f"💎 TON: `{format_number(balances['ton'])}`\n"
        f"⭐ Stars: `{format_number(balances['stars'])}`\n"
        f"💵 USDT: `{format_number(balances['usdt'])}`\n"
        f"💳 Card: `{format_number(balances['card'])}` ₽\n"
        f"₿ BTC: `{format_number(balances['btc'])}`\n"
        f"▫️▪️▫️▪️▫️▪️▫️▪️▫️▪️▫️▪️\n\n"
        f"✨ *Select currency to withdraw:*"
    )

    buttons = []
    currency_names = {
        "ton": f"💎 TON",
        "stars": f"⭐ Stars",
        "usdt": f"💵 USDT",
        "card": f"💳 Card",
        "btc": f"₿ BTC"
    }

    for currency, name in currency_names.items():
        if balances[currency] > 0:
            buttons.append([InlineKeyboardButton(
                text=f"💸 {name} ({format_number(balances[currency])})",
                callback_data=f"withdraw_{currency}"
            )])

    back_text = "🔙 Назад в меню" if lang == "ru" else "🔙 Back to menu"
    buttons.append([InlineKeyboardButton(text=back_text, callback_data="back_to_menu")])

    return text, InlineKeyboardMarkup(inline_keyboard=buttons)


def payment_methods_keyboard(user_id):
    lang = get_user(user_id)["lang"]
    buttons = [
        [InlineKeyboardButton(text=f"💎 TON", callback_data="pay_method_ton")],
        [InlineKeyboardButton(text=f"⭐ Stars", callback_data="pay_method_stars")],
        [InlineKeyboardButton(text=f"💵 USDT", callback_data="pay_method_usdt")],
        [InlineKeyboardButton(text=f"💳 Card", callback_data="pay_method_card")],
        [InlineKeyboardButton(text=f"₿ BTC", callback_data="pay_method_btc")],
    ]
    cancel_text = f"❌ Отмена" if lang == "ru" else f"❌ Cancel"
    buttons.append([InlineKeyboardButton(text=cancel_text, callback_data="cancel_deal")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def deal_detail_keyboard(deal_id, user_id, lang):
    deal = deals_db[deal_id]
    is_buyer = (deal["buyer_id"] == user_id)
    is_seller = (deal["seller_id"] == user_id)

    if deal["status"] == "waiting_payment":
        if is_buyer:
            text = f"✅ Я оплатил" if lang == "ru" else f"✅ I paid"
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=text, callback_data=f"mark_paid_{deal_id}")]
            ])
        else:
            text = f"🔄 Проверить статус" if lang == "ru" else f"🔄 Check status"
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=text, callback_data=f"check_deal_{deal_id}")]
            ])

    elif deal["status"] == "payment_confirmed":
        if is_seller:
            text = f"📦 Подтвердить отправку" if lang == "ru" else f"📦 Confirm shipment"
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=text, callback_data=f"confirm_shipment_{deal_id}")]
            ])
        else:
            text = f"🔄 Проверить статус" if lang == "ru" else f"🔄 Check status"
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=text, callback_data=f"check_deal_{deal_id}")]
            ])

    elif deal["status"] == "shipped":
        if is_buyer:
            text = f"✅ Подтвердить получение" if lang == "ru" else f"✅ Confirm receipt"
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=text, callback_data=f"confirm_receipt_{deal_id}")]
            ])
        else:
            text = f"🔄 Проверить статус" if lang == "ru" else f"🔄 Check status"
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=text, callback_data=f"check_deal_{deal_id}")]
            ])

    else:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[])

    # Добавляем кнопку назад
    back_text = "🔙 Назад" if lang == "ru" else "🔙 Back"
    keyboard.inline_keyboard.append([InlineKeyboardButton(text=back_text, callback_data="back_to_deals")])

    return keyboard


def language_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="set_lang_ru")],
        [InlineKeyboardButton(text="🇬🇧 English", callback_data="set_lang_en")],
        [InlineKeyboardButton(text="🔙 Назад в меню", callback_data="back_to_menu")]
    ])


# ========== СОЗДАНИЕ СДЕЛКИ ==========
def create_deal(buyer_id, seller_id, payment_method, amount, description):
    global deal_counter
    deal_id = deal_counter
    deal_counter += 1

    deal = {
        "id": deal_id,
        "buyer_id": buyer_id,
        "seller_id": seller_id,
        "payment_method": payment_method,
        "amount": amount,
        "description": description,
        "status": "waiting_payment",
        "paid_by": None,
        "shipped_by": None,
        "received_by": None,
        "created_at": datetime.now().isoformat()
    }
    deals_db[deal_id] = deal

    get_user(buyer_id)["deals"].append(deal_id)
    get_user(seller_id)["deals"].append(deal_id)
    save_data()

    return deal_id


# ========== ИНИЦИАЛИЗАЦИЯ ==========
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


# ========== ОБРАБОТЧИКИ ==========
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user = get_user(message.from_user.id)
    user["username"] = message.from_user.username
    save_data()

    text, keyboard = main_menu_keyboard(message.from_user.id)
    await message.answer(text, parse_mode="Markdown", reply_markup=keyboard)


@dp.callback_query(F.data == "show_requisites")
async def show_requisites(callback: CallbackQuery):
    lang = get_user(callback.from_user.id)["lang"]
    text = (
        f"👛 *УПРАВЛЕНИЕ РЕКВИЗИТАМИ* 👛\n\n"
        f"Нажмите на любой реквизит, чтобы изменить его:\n"
        f"✨ Зеленый ✅ - реквизит указан\n"
        f"⚠️ Красный ❌ - реквизит не указан"
        if lang == "ru" else
        f"👛 *REQUISITES MANAGEMENT* 👛\n\n"
        f"Click on any requisite to change it:\n"
        f"✨ Green ✅ - requisite set\n"
        f"⚠️ Red ❌ - requisite not set"
    )
    await callback.message.edit_text(
        text,
        parse_mode="Markdown",
        reply_markup=requisites_keyboard(callback.from_user.id)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("edit_"))
async def edit_requisite_start(callback: CallbackQuery, state: FSMContext):
    req_type = callback.data.split("_")[1]
    await state.update_data(req_type=req_type)
    await state.set_state(EditRequisiteStates.waiting_for_value)

    lang = get_user(callback.from_user.id)["lang"]
    prompts = {
        "ru": {
            "ton": f"💎 Введите ваш TON кошелек (адрес):\n\nПример: `EQB...`",
            "stars": f"⭐ Введите ваш username для звезд:\n\nПример: `@username`",
            "usdt": f"💵 Введите ваш USDT кошелек (адрес):\n\nПример: `0x...` или `T...`",
            "card": f"💳 Введите номер вашей карты:\n\nПример: `**** **** **** ****`",
            "btc": f"₿ Введите ваш BTC кошелек (адрес):\n\nПример: `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa`"
        },
        "en": {
            "ton": f"💎 Enter your TON wallet address:\n\nExample: `EQB...`",
            "stars": f"⭐ Enter your username for stars:\n\nExample: `@username`",
            "usdt": f"💵 Enter your USDT wallet address:\n\nExample: `0x...` or `T...`",
            "card": f"💳 Enter your card number:\n\nExample: `**** **** **** ****`",
            "btc": f"₿ Enter your BTC wallet address:\n\nExample: `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa`"
        }
    }

    # Добавляем кнопку отмены
    cancel_text = "🔙 Отмена" if lang == "ru" else "🔙 Cancel"
    cancel_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=cancel_text, callback_data="back_to_menu")]
    ])

    await callback.message.answer(prompts[lang][req_type], parse_mode="Markdown", reply_markup=cancel_keyboard)
    await callback.answer()


@dp.message(EditRequisiteStates.waiting_for_value)
async def edit_requisite_save(message: Message, state: FSMContext):
    data = await state.get_data()
    req_type = data["req_type"]
    value = message.text.strip()

    user = get_user(message.from_user.id)
    user["requisites"][req_type] = value
    save_data()

    lang = user["lang"]
    success_text = (
        f"✅ Реквизит {req_type.upper()} успешно обновлен!\n"
        f"✨ Новое значение: `{value}`"
        if lang == "ru" else
        f"✅ Requisite {req_type.upper()} successfully updated!\n"
        f"✨ New value: `{value}`"
    )

    await message.answer(success_text, parse_mode="Markdown")
    await state.clear()

    text = (
        f"👛 *УПРАВЛЕНИЕ РЕКВИЗИТАМИ* 👛\n\n"
        f"Нажмите на любой реквизит, чтобы изменить его:"
        if lang == "ru" else
        f"👛 *REQUISITES MANAGEMENT* 👛\n\n"
        f"Click on any requisite to change it:"
    )
    await message.answer(text, parse_mode="Markdown", reply_markup=requisites_keyboard(message.from_user.id))


@dp.callback_query(F.data == "show_balances")
async def show_balances(callback: CallbackQuery):
    text, keyboard = balances_keyboard(callback.from_user.id)
    await callback.message.edit_text(
        text,
        parse_mode="Markdown",
        reply_markup=keyboard
    )
    await callback.answer()


@dp.callback_query(F.data == "back_to_menu")
async def back_to_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    text, keyboard = main_menu_keyboard(callback.from_user.id)
    await callback.message.edit_text(text, parse_mode="Markdown", reply_markup=keyboard)
    await callback.answer()


@dp.callback_query(F.data == "back_to_deals")
async def back_to_deals(callback: CallbackQuery):
    await my_deals(callback)


@dp.callback_query(F.data == "create_deal")
async def start_create_deal(callback: CallbackQuery, state: FSMContext):
    await state.set_state(DealStates.choose_role)
    lang = get_user(callback.from_user.id)["lang"]

    if lang == "ru":
        buttons = [
            [InlineKeyboardButton(text=f"🛍️ Я покупатель", callback_data="role_buyer")],
            [InlineKeyboardButton(text=f"📦 Я продавец", callback_data="role_seller")],
            [InlineKeyboardButton(text=f"❌ Отмена", callback_data="back_to_menu")]
        ]
        text = f"🔄 *СОЗДАНИЕ СДЕЛКИ* 🔄\n\nВыберите вашу роль:"
    else:
        buttons = [
            [InlineKeyboardButton(text=f"🛍️ I'm buyer", callback_data="role_buyer")],
            [InlineKeyboardButton(text=f"📦 I'm seller", callback_data="role_seller")],
            [InlineKeyboardButton(text=f"❌ Cancel", callback_data="back_to_menu")]
        ]
        text = f"🔄 *CREATE DEAL* 🔄\n\nChoose your role:"

    await callback.message.edit_text(
        text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("role_"))
async def choose_role(callback: CallbackQuery, state: FSMContext):
    role = callback.data.split("_")[1]
    await state.update_data(my_role=role)
    await state.set_state(DealStates.choose_payment)

    lang = get_user(callback.from_user.id)["lang"]
    text = f"💰 Выберите валюту оплаты:" if lang == "ru" else f"💰 Choose payment currency:"

    await callback.message.edit_text(
        text,
        reply_markup=payment_methods_keyboard(callback.from_user.id)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("pay_method_"), DealStates.choose_payment)
async def choose_payment(callback: CallbackQuery, state: FSMContext):
    method = callback.data.split("_")[2]
    await state.update_data(payment_method=method)
    await state.set_state(DealStates.ask_amount)

    lang = get_user(callback.from_user.id)["lang"]
    text = (
        f"💰 Введите сумму сделки в {method.upper()}:\n\n"
        f"✨ Пример: `100` или `50.5`"
        if lang == "ru" else
        f"💰 Enter the deal amount in {method.upper()}:\n\n"
        f"✨ Example: `100` or `50.5`"
    )

    # Добавляем кнопку отмены
    cancel_text = "🔙 Отмена" if lang == "ru" else "🔙 Cancel"
    cancel_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=cancel_text, callback_data="cancel_deal")]
    ])

    await callback.message.edit_text(text, parse_mode="Markdown", reply_markup=cancel_keyboard)
    await callback.answer()


@dp.message(DealStates.ask_amount)
async def get_amount(message: Message, state: FSMContext):
    try:
        amount = float(message.text.replace(',', '.'))
        if amount <= 0:
            raise ValueError
        await state.update_data(amount=amount)
        await state.set_state(DealStates.ask_partner_username)

        lang = get_user(message.from_user.id)["lang"]
        text = (
            f"👤 Введите @username второй стороны (без @):\n\n"
            f"✨ Пример: `username`"
            if lang == "ru" else
            f"👤 Enter the @username of the other party (without @):\n\n"
            f"✨ Example: `username`"
        )

        cancel_text = "🔙 Отмена" if lang == "ru" else "🔙 Cancel"
        cancel_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=cancel_text, callback_data="cancel_deal")]
        ])

        await message.answer(text, parse_mode="Markdown", reply_markup=cancel_keyboard)
    except ValueError:
        lang = get_user(message.from_user.id)["lang"]
        await message.answer(
            f"❌ Введите корректную сумму (число больше 0)!" if lang == "ru"
            else f"❌ Enter a valid amount (number greater than 0)!"
        )


@dp.message(DealStates.ask_partner_username)
async def get_partner_username(message: Message, state: FSMContext):
    username = message.text.strip().lstrip('@')
    await state.update_data(partner_username=username)
    await state.set_state(DealStates.ask_description)

    lang = get_user(message.from_user.id)["lang"]
    text = (
        f"✏️ Опишите суть сделки:\n\n"
        f"✨ Например: `Продаю iPhone 13, новый`"
        if lang == "ru" else
        f"✏️ Describe the deal:\n\n"
        f"✨ Example: `Selling iPhone 13, new`"
    )

    cancel_text = "🔙 Отмена" if lang == "ru" else "🔙 Cancel"
    cancel_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=cancel_text, callback_data="cancel_deal")]
    ])

    await message.answer(text, parse_mode="Markdown", reply_markup=cancel_keyboard)


@dp.message(DealStates.ask_description)
async def get_description(message: Message, state: FSMContext):
    description = message.text
    data = await state.get_data()
    my_role = data["my_role"]
    payment_method = data["payment_method"]
    amount = data["amount"]
    partner_username = data["partner_username"]

    creator_id = message.from_user.id
    partner_id = get_user_id_by_username(partner_username)

    lang = get_user(creator_id)["lang"]

    if my_role == "buyer":
        buyer_id = creator_id
        seller_id = partner_id
    else:
        buyer_id = partner_id
        seller_id = creator_id

    if not seller_id or not buyer_id:
        error_text = (
            f"❌ Пользователь @{partner_username} не найден в системе.\n\n"
            f"ℹ️ Попросите его написать `/start` боту."
            if lang == "ru" else
            f"❌ User @{partner_username} not found in the system.\n\n"
            f"ℹ️ Ask them to write `/start` to the bot."
        )
        await message.answer(error_text, parse_mode="Markdown")
        text, keyboard = main_menu_keyboard(creator_id)
        await message.answer(text, parse_mode="Markdown", reply_markup=keyboard)
        await state.clear()
        return

    deal_id = create_deal(buyer_id, seller_id, payment_method, amount, description)
    seller_req = get_user(seller_id)["requisites"][payment_method]

    if my_role == "buyer":
        creator_text = (
            f"✅ *СДЕЛКА СОЗДАНА* #{deal_id} ✅\n\n"
            f"🛍️ Вы: *ПОКУПАТЕЛЬ*\n"
            f"📦 Продавец: @{partner_username}\n"
            f"💰 Сумма: `{amount} {payment_method.upper()}`\n"
            f"✏️ Описание: `{description}`\n\n"
            f"👛 *Реквизиты продавца для оплаты:*\n"
            f"`{seller_req if seller_req else '⚠️ НЕ УКАЗАНЫ'}`\n\n"
            f"📌 *Порядок сделки:*\n"
            f"1️⃣ Вы оплачиваете по реквизитам выше\n"
            f"2️⃣ Нажимаете кнопку *'Я оплатил'*\n"
            f"3️⃣ Продавец подтверждает оплату и отправляет товар\n"
            f"4️⃣ Вы подтверждаете получение товара\n"
            f"5️⃣ Деньги зачисляются продавцу\n\n"
            f"🚀 После оплаты нажмите кнопку *'Я оплатил'*"
        )
    else:
        creator_text = (
            f"✅ *СДЕЛКА СОЗДАНА* #{deal_id} ✅\n\n"
            f"📦 Вы: *ПРОДАВЕЦ*\n"
            f"🛍️ Покупатель: @{partner_username}\n"
            f"💰 Сумма: `{amount} {payment_method.upper()}`\n"
            f"✏️ Описание: `{description}`\n\n"
            f"👛 *Ваши реквизиты для получения оплаты:*\n"
            f"`{seller_req if seller_req else '⚠️ НЕ УКАЗАНЫ'}`\n\n"
            f"📌 *Порядок сделки:*\n"
            f"1️⃣ Ожидайте оплаты от покупателя\n"
            f"2️⃣ Покупатель нажмет *'Я оплатил'*\n"
            f"3️⃣ Вы проверяете получение средств\n"
            f"4️⃣ Подтверждаете оплату и отправляете товар\n"
            f"5️⃣ Покупатель подтверждает получение\n"
            f"6️⃣ Деньги поступают на ваш баланс\n\n"
            f"⏳ *Ожидайте оплаты от покупателя*"
        )

    await message.answer(creator_text, parse_mode="Markdown")
    text, keyboard = main_menu_keyboard(creator_id)
    await message.answer(text, parse_mode="Markdown", reply_markup=keyboard)

    partner_lang = get_user(partner_id)["lang"]
    partner_username_creator = get_user(creator_id)["username"]

    if my_role == "buyer":
        partner_text = (
            f"🔥 *НОВАЯ СДЕЛКА* #{deal_id} 🔥\n\n"
            f"📦 Вы: *ПРОДАВЕЦ*\n"
            f"🛍️ Покупатель: @{partner_username_creator}\n"
            f"💰 Сумма: `{amount} {payment_method.upper()}`\n"
            f"✏️ Описание: `{description}`\n\n"
            f"👛 *Ваши реквизиты для получения оплаты:*\n"
            f"`{seller_req if seller_req else '⚠️ НЕ УКАЗАНЫ'}`\n\n"
            f"📌 *Порядок сделки:*\n"
            f"1️⃣ Ожидайте оплаты от покупателя\n"
            f"2️⃣ Покупатель нажмет *'Я оплатил'*\n"
            f"3️⃣ Вы проверяете получение средств\n"
            f"4️⃣ Подтверждаете оплату и отправляете товар\n"
            f"5️⃣ Покупатель подтверждает получение\n"
            f"6️⃣ Деньги поступают на ваш баланс\n\n"
            f"⏳ *Ожидайте оплаты от покупателя*"
        ) if partner_lang == "ru" else (
            f"🔥 *NEW DEAL* #{deal_id} 🔥\n\n"
            f"📦 You are: *SELLER*\n"
            f"🛍️ Buyer: @{partner_username_creator}\n"
            f"💰 Amount: `{amount} {payment_method.upper()}`\n"
            f"✏️ Description: `{description}`\n\n"
            f"👛 *Your requisites for payment:*\n"
            f"`{seller_req if seller_req else '⚠️ NOT SET'}`\n\n"
            f"📌 *Deal steps:*\n"
            f"1️⃣ Wait for buyer's payment\n"
            f"2️⃣ Buyer will click *'I paid'*\n"
            f"3️⃣ Check receipt of funds\n"
            f"4️⃣ Confirm payment and ship goods\n"
            f"5️⃣ Buyer confirms receipt\n"
            f"6️⃣ Money credited to your balance\n\n"
            f"⏳ *Waiting for buyer's payment*"
        )
    else:
        partner_text = (
            f"🔥 *НОВАЯ СДЕЛКА* #{deal_id} 🔥\n\n"
            f"🛍️ Вы: *ПОКУПАТЕЛЬ*\n"
            f"📦 Продавец: @{partner_username_creator}\n"
            f"💰 Сумма: `{amount} {payment_method.upper()}`\n"
            f"✏️ Описание: `{description}`\n\n"
            f"👛 *Реквизиты продавца для оплаты:*\n"
            f"`{seller_req if seller_req else '⚠️ НЕ УКАЗАНЫ'}`\n\n"
            f"📌 *Порядок сделки:*\n"
            f"1️⃣ Вы оплачиваете по реквизитам выше\n"
            f"2️⃣ Нажимаете кнопку *'Я оплатил'*\n"
            f"3️⃣ Продавец подтверждает оплату и отправляет товар\n"
            f"4️⃣ Вы подтверждаете получение товара\n"
            f"5️⃣ Деньги зачисляются продавцу\n\n"
            f"🚀 После оплаты нажмите кнопку *'Я оплатил'*"
        ) if partner_lang == "ru" else (
            f"🔥 *NEW DEAL* #{deal_id} 🔥\n\n"
            f"🛍️ You are: *BUYER*\n"
            f"📦 Seller: @{partner_username_creator}\n"
            f"💰 Amount: `{amount} {payment_method.upper()}`\n"
            f"✏️ Description: `{description}`\n\n"
            f"👛 *Seller's requisites for payment:*\n"
            f"`{seller_req if seller_req else '⚠️ NOT SET'}`\n\n"
            f"📌 *Deal steps:*\n"
            f"1️⃣ Pay using the requisites above\n"
            f"2️⃣ Click *'I paid'*\n"
            f"3️⃣ Seller confirms payment and ships goods\n"
            f"4️⃣ You confirm goods receipt\n"
            f"5️⃣ Money credited to seller\n\n"
            f"🚀 After payment, click *'I paid'*"
        )

    try:
        await bot.send_message(partner_id, partner_text, parse_mode="Markdown")
    except Exception as e:
        print(f"Не удалось отправить сообщение партнеру: {e}")

    await state.clear()


@dp.callback_query(F.data == "my_deals")
async def my_deals(callback: CallbackQuery):
    user_id = callback.from_user.id
    user_deals = get_user(user_id)["deals"]
    lang = get_user(user_id)["lang"]

    if not user_deals:
        text = (
            f"ℹ️ У вас пока нет сделок.\n\n"
            f"🔄 Создайте новую сделку через главное меню."
            if lang == "ru" else
            f"ℹ️ You have no deals yet.\n\n"
            f"🔄 Create a new deal through the main menu."
        )
        text_menu, keyboard = main_menu_keyboard(user_id)
        await callback.message.edit_text(text, parse_mode="Markdown", reply_markup=keyboard)
        await callback.answer()
        return

    text = f"📋 *МОИ СДЕЛКИ* 📋\n\n" if lang == "ru" else f"📋 *MY DEALS* 📋\n\n"
    buttons = []

    for deal_id in user_deals:
        deal = deals_db.get(deal_id)
        if deal:
            status_emoji = get_status_emoji(deal["status"])
            status_text = get_status_text(deal["status"], lang)

            text += f"{status_emoji} Сделка #{deal_id}: {deal['amount']} {deal['payment_method'].upper()} - {status_text}\n"
            buttons.append([InlineKeyboardButton(text=f"➡️ Сделка #{deal_id}", callback_data=f"view_deal_{deal_id}")])

    back_text = "🔙 Назад в меню" if lang == "ru" else "🔙 Back to menu"
    buttons.append([InlineKeyboardButton(text=back_text, callback_data="back_to_menu")])

    await callback.message.edit_text(
        text,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("view_deal_"))
async def view_deal(callback: CallbackQuery):
    deal_id = int(callback.data.split("_")[2])
    deal = deals_db.get(deal_id)
    user_id = callback.from_user.id
    lang = get_user(user_id)["lang"]

    if not deal:
        await callback.answer(f"❌ Сделка не найдена" if lang == "ru" else f"❌ Deal not found")
        return

    is_buyer = (deal["buyer_id"] == user_id)
    is_seller = (deal["seller_id"] == user_id)
    partner_id = deal["seller_id"] if is_buyer else deal["buyer_id"]
    partner_username = users_data.get(partner_id, {}).get("username", "unknown")

    status_text = get_status_text(deal["status"], lang)
    status_emoji = get_status_emoji(deal["status"])

    deal_text = (
        f"💎 *ДЕТАЛИ СДЕЛКИ* #{deal_id} 💎\n\n"
        f"🛍️ Покупатель: {'**ВЫ**' if is_buyer else f'@{partner_username}'}\n"
        f"📦 Продавец: {'**ВЫ**' if is_seller else f'@{partner_username}'}\n"
        f"💰 Сумма: `{deal['amount']} {deal['payment_method'].upper()}`\n"
        f"✏️ Описание: `{deal['description']}`\n"
        f"📊 Статус: {status_emoji} {status_text}\n\n"
    )

    if deal["status"] == "waiting_payment":
        if is_buyer:
            deal_text += (
                f"📌 *Ваши действия:*\n"
                f"1️⃣ Оплатите сумму по реквизитам продавца\n"
                f"2️⃣ Нажмите кнопку *'Я оплатил'* ниже"
            )
        else:
            deal_text += (
                f"📌 *Ваши действия:*\n"
                f"1️⃣ Ожидайте оплаты от покупателя\n"
                f"2️⃣ Покупатель нажмет *'Я оплатил'*\n"
                f"3️⃣ Проверьте получение средств"
            )

    elif deal["status"] == "payment_confirmed":
        if is_seller:
            deal_text += (
                f"📌 *Ваши действия:*\n"
                f"1️⃣ Проверьте получение средств\n"
                f"2️⃣ Отправьте товар покупателю\n"
                f"3️⃣ Нажмите кнопку *'Подтвердить отправку'* ниже"
            )
        else:
            deal_text += (
                f"📌 *Ваши действия:*\n"
                f"1️⃣ Вы подтвердили оплату\n"
                f"2️⃣ Ожидайте отправки товара от продавца\n"
                f"3️⃣ Продавец нажмет *'Подтвердить отправку'*"
            )

    elif deal["status"] == "shipped":
        if is_buyer:
            deal_text += (
                f"📌 *Ваши действия:*\n"
                f"1️⃣ Товар отправлен!\n"
                f"2️⃣ Дождитесь получения товара\n"
                f"3️⃣ Проверьте, что все соответствует описанию\n"
                f"4️⃣ Нажмите кнопку *'Подтвердить получение'* ниже"
            )
        else:
            deal_text += (
                f"📌 *Ваши действия:*\n"
                f"1️⃣ Вы подтвердили отправку товара\n"
                f"2️⃣ Ожидайте подтверждения получения от покупателя\n"
                f"3️⃣ После подтверждения деньги поступят на ваш баланс"
            )

    elif deal["status"] == "completed":
        deal_text += f"✅ Сделка успешно завершена! Деньги зачислены продавцу."

    await callback.message.edit_text(
        deal_text,
        parse_mode="Markdown",
        reply_markup=deal_detail_keyboard(deal_id, user_id, lang)
    )
    await callback.answer()


# ---- ОСНОВНАЯ ЛОГИКА СДЕЛКИ ----
@dp.callback_query(F.data.startswith("mark_paid_"))
async def mark_paid(callback: CallbackQuery):
    deal_id = int(callback.data.split("_")[2])
    deal = deals_db.get(deal_id)
    user_id = callback.from_user.id
    lang = get_user(user_id)["lang"]

    if not deal:
        await callback.answer(f"❌ Сделка не найдена" if lang == "ru" else f"❌ Deal not found")
        return

    if user_id != deal["buyer_id"]:
        await callback.answer(
            f"❌ Только покупатель может подтвердить оплату!" if lang == "ru" else f"❌ Only the buyer can confirm payment!",
            show_alert=True)
        return

    if deal["status"] != "waiting_payment":
        await callback.answer(f"⚠️ Эта сделка уже обработана" if lang == "ru" else f"⚠️ This deal is already processed",
                              show_alert=True)
        return

    deal["status"] = "payment_confirmed"
    deal["paid_by"] = user_id
    save_data()

    buyer_text = (
        f"✅ *ОПЛАТА ПОДТВЕРЖДЕНА!* ✅\n\n"
        f"📦 Теперь ожидайте, пока продавец:\n"
        f"1️⃣ Проверит получение средств\n"
        f"2️⃣ Отправит вам товар\n"
        f"3️⃣ Подтвердит отправку\n\n"
        f"⏳ Статус: {get_status_text(deal['status'], lang)}"
        if lang == "ru" else
        f"✅ *PAYMENT CONFIRMED!* ✅\n\n"
        f"📦 Now wait for the seller to:\n"
        f"1️⃣ Check receipt of funds\n"
        f"2️⃣ Ship your goods\n"
        f"3️⃣ Confirm shipment\n\n"
        f"⏳ Status: {get_status_text(deal['status'], lang)}"
    )
    await callback.message.edit_text(buyer_text, parse_mode="Markdown")
    text, keyboard = main_menu_keyboard(user_id)
    await callback.message.answer(text, parse_mode="Markdown", reply_markup=keyboard)

    seller_lang = get_user(deal["seller_id"])["lang"]
    seller_text = (
        f"💰 *ПОКУПАТЕЛЬ ПОДТВЕРДИЛ ОПЛАТУ!* 💰\n\n"
        f"📌 Сделка #{deal_id}\n"
        f"💰 Сумма: `{deal['amount']} {deal['payment_method'].upper()}`\n\n"
        f"📌 *Ваши действия:*\n"
        f"1️⃣ Проверьте получение средств\n"
        f"2️⃣ Отправьте товар покупателю\n"
        f"3️⃣ Нажмите *'Подтвердить отправку'*\n\n"
        f"🚀 Статус: {get_status_text(deal['status'], seller_lang)}"
        if seller_lang == "ru" else
        f"💰 *BUYER CONFIRMED PAYMENT!* 💰\n\n"
        f"📌 Deal #{deal_id}\n"
        f"💰 Amount: `{deal['amount']} {deal['payment_method'].upper()}`\n\n"
        f"📌 *Your actions:*\n"
        f"1️⃣ Check receipt of funds\n"
        f"2️⃣ Ship goods to the buyer\n"
        f"3️⃣ Click *'Confirm shipment'*\n\n"
        f"🚀 Status: {get_status_text(deal['status'], seller_lang)}"
    )

    try:
        await bot.send_message(deal["seller_id"], seller_text, parse_mode="Markdown")
    except:
        pass

    await callback.answer(f"✅ Оплата подтверждена!" if lang == "ru" else f"✅ Payment confirmed!")


@dp.callback_query(F.data.startswith("confirm_shipment_"))
async def confirm_shipment(callback: CallbackQuery):
    deal_id = int(callback.data.split("_")[2])
    deal = deals_db.get(deal_id)
    user_id = callback.from_user.id
    lang = get_user(user_id)["lang"]

    if not deal:
        await callback.answer(f"❌ Сделка не найдена" if lang == "ru" else f"❌ Deal not found")
        return

    if user_id != deal["seller_id"]:
        await callback.answer(
            f"❌ Только продавец может подтвердить отправку!" if lang == "ru" else f"❌ Only the seller can confirm shipment!",
            show_alert=True)
        return

    if deal["status"] != "payment_confirmed":
        await callback.answer(
            f"⚠️ Сначала покупатель должен подтвердить оплату!" if lang == "ru" else f"⚠️ Buyer must confirm payment first!",
            show_alert=True)
        return

    deal["status"] = "shipped"
    deal["shipped_by"] = user_id
    save_data()

    seller_text = (
        f"📦 *ОТПРАВКА ПОДТВЕРЖДЕНА!* 📦\n\n"
        f"✅ Вы подтвердили отправку товара по сделке #{deal_id}\n\n"
        f"⏳ Теперь ожидайте, пока покупатель подтвердит получение товара.\n"
        f"💰 После подтверждения деньги поступят на ваш баланс.\n\n"
        f"📊 Статус: {get_status_text(deal['status'], lang)}"
        if lang == "ru" else
        f"📦 *SHIPMENT CONFIRMED!* 📦\n\n"
        f"✅ You confirmed shipment for deal #{deal_id}\n\n"
        f"⏳ Now wait for the buyer to confirm receipt of goods.\n"
        f"💰 After confirmation, the money will be credited to your balance.\n\n"
        f"📊 Status: {get_status_text(deal['status'], lang)}"
    )
    await callback.message.edit_text(seller_text, parse_mode="Markdown")
    text, keyboard = main_menu_keyboard(user_id)
    await callback.message.answer(text, parse_mode="Markdown", reply_markup=keyboard)

    buyer_lang = get_user(deal["buyer_id"])["lang"]
    buyer_text = (
        f"📦 *ПРОДАВЕЦ ПОДТВЕРДИЛ ОТПРАВКУ!* 📦\n\n"
        f"📌 Сделка #{deal_id}\n\n"
        f"✅ Товар отправлен!\n\n"
        f"📌 *Ваши действия:*\n"
        f"1️⃣ Дождитесь получения товара\n"
        f"2️⃣ Проверьте, что все соответствует описанию\n"
        f"3️⃣ Нажмите *'Подтвердить получение'*\n\n"
        f"🎉 После подтверждения сделка будет завершена!\n\n"
        f"📊 Статус: {get_status_text(deal['status'], buyer_lang)}"
        if buyer_lang == "ru" else
        f"📦 *SELLER CONFIRMED SHIPMENT!* 📦\n\n"
        f"📌 Deal #{deal_id}\n\n"
        f"✅ Goods have been shipped!\n\n"
        f"📌 *Your actions:*\n"
        f"1️⃣ Wait for goods delivery\n"
        f"2️⃣ Check that everything matches the description\n"
        f"3️⃣ Click *'Confirm receipt'*\n\n"
        f"🎉 After confirmation, the deal will be completed!\n\n"
        f"📊 Status: {get_status_text(deal['status'], buyer_lang)}"
    )

    try:
        await bot.send_message(deal["buyer_id"], buyer_text, parse_mode="Markdown")
    except:
        pass

    await callback.answer(f"✅ Отправка подтверждена!" if lang == "ru" else f"✅ Shipment confirmed!")


@dp.callback_query(F.data.startswith("confirm_receipt_"))
async def confirm_receipt(callback: CallbackQuery):
    deal_id = int(callback.data.split("_")[2])
    deal = deals_db.get(deal_id)
    user_id = callback.from_user.id
    lang = get_user(user_id)["lang"]

    if not deal:
        await callback.answer(f"❌ Сделка не найдена" if lang == "ru" else f"❌ Deal not found")
        return

    if user_id != deal["buyer_id"]:
        await callback.answer(
            f"❌ Только покупатель может подтвердить получение!" if lang == "ru" else f"❌ Only the buyer can confirm receipt!",
            show_alert=True)
        return

    if deal["status"] != "shipped":
        await callback.answer(
            f"⚠️ Сначала продавец должен подтвердить отправку!" if lang == "ru" else f"⚠️ Seller must confirm shipment first!",
            show_alert=True)
        return

    deal["status"] = "completed"
    deal["received_by"] = user_id

    seller = get_user(deal["seller_id"])
    currency = deal["payment_method"]
    seller["balances"][currency] += deal["amount"]
    seller["success_deals"] += 1

    buyer = get_user(deal["buyer_id"])
    buyer["success_deals"] += 1
    save_data()

    buyer_text = (
        f"🎉 *СДЕЛКА УСПЕШНО ЗАВЕРШЕНА!* 🎉\n\n"
        f"✅ Вы подтвердили получение товара по сделке #{deal_id}\n\n"
        f"💰 Деньги переведены продавцу.\n"
        f"📦 Спасибо за использование нашего сервиса!\n"
        f"⭐ Надеемся на дальнейшее сотрудничество!\n\n"
        f"📊 Статус: {get_status_text(deal['status'], lang)}"
        if lang == "ru" else
        f"🎉 *DEAL SUCCESSFULLY COMPLETED!* 🎉\n\n"
        f"✅ You confirmed receipt of goods for deal #{deal_id}\n\n"
        f"💰 Money has been transferred to the seller.\n"
        f"📦 Thank you for using our service!\n"
        f"⭐ We look forward to further cooperation!\n\n"
        f"📊 Status: {get_status_text(deal['status'], lang)}"
    )
    await callback.message.edit_text(buyer_text, parse_mode="Markdown")
    text, keyboard = main_menu_keyboard(user_id)
    await callback.message.answer(text, parse_mode="Markdown", reply_markup=keyboard)

    seller_lang = get_user(deal["seller_id"])["lang"]
    seller_text = (
        f"🎉 *СДЕЛКА УСПЕШНО ЗАВЕРШЕНА!* 🎉\n\n"
        f"📌 Сделка #{deal_id}\n"
        f"💰 `{deal['amount']} {deal['payment_method'].upper()}` ЗАЧИСЛЕНЫ на ваш баланс!\n\n"
        f"✅ Покупатель подтвердил получение товара!\n"
        f"🚀 Баланс обновлен в разделе 'Балансы'.\n\n"
        f"📊 Статус: {get_status_text(deal['status'], seller_lang)}"
        if seller_lang == "ru" else
        f"🎉 *DEAL SUCCESSFULLY COMPLETED!* 🎉\n\n"
        f"📌 Deal #{deal_id}\n"
        f"💰 `{deal['amount']} {deal['payment_method'].upper()}` CREDITED to your balance!\n\n"
        f"✅ Buyer confirmed receipt of goods!\n"
        f"🚀 Balance updated in 'Balances' section.\n\n"
        f"📊 Status: {get_status_text(deal['status'], seller_lang)}"
    )

    try:
        await bot.send_message(deal["seller_id"], seller_text, parse_mode="Markdown")
    except:
        pass

    await callback.answer(
        f"✅ Сделка завершена, деньги зачислены!" if lang == "ru" else f"✅ Deal completed, money credited!")


@dp.callback_query(F.data.startswith("check_deal_"))
async def check_deal(callback: CallbackQuery):
    deal_id = int(callback.data.split("_")[2])
    deal = deals_db.get(deal_id)
    lang = get_user(callback.from_user.id)["lang"]

    status_text = get_status_text(deal["status"], lang)
    await callback.answer(status_text, show_alert=True)


@dp.callback_query(F.data.startswith("withdraw_"))
async def withdraw_request(callback: CallbackQuery):
    currency = callback.data.split("_")[1]
    user = get_user(callback.from_user.id)
    lang = user["lang"]

    balance = user["balances"][currency]

    if balance <= 0:
        await callback.answer(
            f"❌ Нет средств для вывода в {currency.upper()}" if lang == "ru" else f"❌ No funds to withdraw in {currency.upper()}",
            show_alert=True)
        return

    req = user["requisites"].get(currency, "")
    if not req:
        await callback.answer(
            f"⚠️ Сначала укажите реквизит для {currency.upper()} в 'Мои реквизиты'" if lang == "ru" else f"⚠️ First set {currency.upper()} requisites in 'My requisites'",
            show_alert=True)
        return

    amount = balance
    user["balances"][currency] = 0
    save_data()

    success_text = (
        f"📤 *ЗАЯВКА НА ВЫВОД СОЗДАНА* 📤\n\n"
        f"💰 Сумма: `{amount} {currency.upper()}`\n"
        f"👛 Реквизит: `{req}`\n\n"
        f"⏳ Ожидайте обработки администратором.\n"
        f"🆘 Вопросы: @{SUPPORT_USERNAME}"
        if lang == "ru" else
        f"📤 *WITHDRAWAL REQUEST CREATED* 📤\n\n"
        f"💰 Amount: `{amount} {currency.upper()}`\n"
        f"👛 Requisite: `{req}`\n\n"
        f"⏳ Wait for admin processing.\n"
        f"🆘 Questions: @{SUPPORT_USERNAME}"
    )

    await callback.message.edit_text(success_text, parse_mode="Markdown")
    text, keyboard = main_menu_keyboard(callback.from_user.id)
    await callback.message.answer(text, parse_mode="Markdown", reply_markup=keyboard)
    await callback.answer()


@dp.callback_query(F.data == "change_lang")
async def change_lang_menu(callback: CallbackQuery):
    await callback.message.edit_text(
        f"🌐 *ВЫБОР ЯЗЫКА* 🌐\n\n"
        f"Пожалуйста, выберите язык:\n"
        f"Please select your language:",
        parse_mode="Markdown",
        reply_markup=language_keyboard()
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("set_lang_"))
async def set_language(callback: CallbackQuery):
    lang = callback.data.split("_")[2]
    user = get_user(callback.from_user.id)
    user["lang"] = lang
    save_data()

    text = f"✅ Язык изменен на русский" if lang == "ru" else f"✅ Language changed to English"
    await callback.message.edit_text(text, parse_mode="Markdown")

    text_menu, keyboard = main_menu_keyboard(callback.from_user.id)
    await callback.message.answer(text_menu, parse_mode="Markdown", reply_markup=keyboard)
    await callback.answer()


@dp.callback_query(F.data == "support")
async def support(callback: CallbackQuery):
    lang = get_user(callback.from_user.id)["lang"]
    text = (
        f"🆘 *ТЕХНИЧЕСКАЯ ПОДДЕРЖКА* 🆘\n\n"
        f"📱 Связь с администратором: @{SUPPORT_USERNAME}\n\n"
        f"ℹ️ По всем вопросам обращайтесь в личные сообщения.\n"
        f"🚀 Мы стараемся отвечать в течение 24 часов."
        if lang == "ru" else
        f"🆘 *TECHNICAL SUPPORT* 🆘\n\n"
        f"📱 Contact admin: @{SUPPORT_USERNAME}\n\n"
        f"ℹ️ For any questions, contact us in private messages.\n"
        f"🚀 We try to respond within 24 hours."
    )
    await callback.message.edit_text(text, parse_mode="Markdown")
    text_menu, keyboard = main_menu_keyboard(callback.from_user.id)
    await callback.message.answer(text_menu, parse_mode="Markdown", reply_markup=keyboard)
    await callback.answer()


@dp.callback_query(F.data == "cancel_deal")
async def cancel_deal(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    lang = get_user(callback.from_user.id)["lang"]
    text = f"❌ Создание сделки отменено." if lang == "ru" else f"❌ Deal creation cancelled."
    await callback.message.edit_text(text, parse_mode="Markdown")
    text_menu, keyboard = main_menu_keyboard(callback.from_user.id)
    await callback.message.answer(text_menu, parse_mode="Markdown", reply_markup=keyboard)
    await callback.answer()


# ========== ЗАПУСК ==========
async def main():
    global users_data, deals_db, deal_counter

    if BOT_TOKEN == "ВАШ_ТОКЕН_БОТА":
        print("\n" + "=" * 50)
        print("⚠️ ОШИБКА: Токен бота не настроен!")
        print("=" * 50)
        print("\nИнструкция:")
        print("1. Зайдите в Telegram и найдите @BotFather")
        print("2. Создайте бота командой /newbot")
        print("3. Скопируйте полученный токен")
        print("4. Вставьте токен в переменную BOT_TOKEN")
        print("\nПример:")
        print('BOT_TOKEN = "1234567890:ABCdefGHIjklmNOPqrstUVwxyz"')
        print("\n" + "=" * 50)
        return

    print("\n🚀 Запуск бота...")

    try:
        global bot
        bot = Bot(token=BOT_TOKEN)

        me = await bot.get_me()
        print(f"✅ Бот успешно запущен: @{me.username}")

        users_data, deals_db, deal_counter = load_data()

        for user_id in list(users_data.keys()):
            users_data[user_id] = migrate_user_data(users_data[user_id])
        save_data()

        print(f"💰 Загружено {len(users_data)} пользователей, {len(deals_db)} сделок")
        print(f"🎉 Бот готов к работе!\n")
        print("=" * 50)

        await dp.start_polling(bot)

    except Exception as e:
        print(f"\n❌ Ошибка: {e}")


if __name__ == "__main__":
    asyncio.run(main())