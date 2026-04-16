#!/usr/bin/env python3
"""
Патч для исправления бота рассылок v3 - финальная версия
Запустите этот скрипт для автоматического исправления всех ошибок
"""

import os
import re
import shutil
from datetime import datetime


def backup_file(filepath):
    """Создает бэкап файла"""
    if os.path.exists(filepath):
        backup_name = f"{filepath}.backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        shutil.copy2(filepath, backup_name)
        print(f"✅ Создан бэкап: {backup_name}")
        return True
    return False


def fix_bot_file(filepath):
    """Исправляет ошибки в файле бота"""

    if not os.path.exists(filepath):
        print(f"❌ Файл {filepath} не найден!")
        return False

    # Создаем бэкап
    backup_file(filepath)

    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    original_content = content
    changes = 0

    # ==================== 1. Удаляем дубликат main_keyboard ====================
    old_keyboard = r'def main_keyboard\(\):\s+kb = \[\s+\[KeyboardButton\(text="\+ Добавить аккаунт"\), KeyboardButton\(text="👤 Аккаунты"\)\],\s+\[KeyboardButton\(text="📦 Пресеты"\), KeyboardButton\(text="🚀 Активные рассылки"\)\],\s+\[KeyboardButton\(text="📊 Статус"\), KeyboardButton\(text="📈 Статистика"\)\]\s+\]\s+return ReplyKeyboardMarkup\(keyboard=kb, resize_keyboard=True\)'

    if re.search(old_keyboard, content, re.DOTALL):
        content = re.sub(old_keyboard, '', content, flags=re.DOTALL)
        changes += 1
        print("✅ 1. Удален дубликат main_keyboard")

    # ==================== 2. Исправляем отступы run_broadcast ====================
    # Находим неправильно вложенный run_broadcast
    pattern = r'(async def send_message\([^:]+:.*?)(\n\s+)(async def run_broadcast\()'
    replacement = r'\1\n\n    async def run_broadcast('
    if re.search(pattern, content, re.DOTALL):
        content = re.sub(pattern, replacement, content, flags=re.DOTALL)
        changes += 1
        print("✅ 2. Исправлены отступы run_broadcast")

    # ==================== 3. Добавляем user в process_media_or_text ====================
    old_media = r'@dp\.message\(PresetEdit\.waiting_for_media_or_text\)\s+async def process_media_or_text\(message: Message, state: FSMContext\):'
    new_media = r'@dp.message(PresetEdit.waiting_for_media_or_text)\nasync def process_media_or_text(message: Message, state: FSMContext):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)'
    content = re.sub(old_media, new_media, content, flags=re.DOTALL)

    # ==================== 4. Добавляем user в edit_preset_forward_from ====================
    old_forward = r'@dp\.message\(PresetEdit\.waiting_for_forward_from\)\s+async def edit_preset_forward_from\(message: Message, state: FSMContext\):'
    new_forward = r'@dp.message(PresetEdit.waiting_for_forward_from)\nasync def edit_preset_forward_from(message: Message, state: FSMContext):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)'
    content = re.sub(old_forward, new_forward, content, flags=re.DOTALL)

    # ==================== 5. Добавляем user в process_new_forwarded ====================
    old_new_forwarded = r'@dp\.message\(PresetEdit\.waiting_for_forwarded\)\s+async def process_new_forwarded\(message: Message, state: FSMContext\):'
    new_new_forwarded = r'@dp.message(PresetEdit.waiting_for_forwarded)\nasync def process_new_forwarded(message: Message, state: FSMContext):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)'
    content = re.sub(old_new_forwarded, new_new_forwarded, content, flags=re.DOTALL)

    # ==================== 6. Добавляем user в active_broadcasts ====================
    old_active = r'@dp\.message\(F\.text == "🚀 Активные рассылки"\)\s+async def active_broadcasts\(message: Message\):'
    new_active = r'@dp.message(F.text == "🚀 Активные рассылки")\nasync def active_broadcasts(message: Message):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)'
    content = re.sub(old_active, new_active, content, flags=re.DOTALL)

    # ==================== 7. Добавляем user в status ====================
    old_status = r'@dp\.message\(F\.text == "📊 Статус"\)\s+async def status\(message: Message\):'
    new_status = r'@dp.message(F.text == "📊 Статус")\nasync def status(message: Message):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)'
    content = re.sub(old_status, new_status, content, flags=re.DOTALL)

    # ==================== 8. Добавляем user в statistics ====================
    old_stats = r'@dp\.message\(F\.text == "📈 Статистика"\)\s+async def statistics\(message: Message\):'
    new_stats = r'@dp.message(F.text == "📈 Статистика")\nasync def statistics(message: Message):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)'
    content = re.sub(old_stats, new_stats, content, flags=re.DOTALL)

    # ==================== 9. Добавляем user в start_broadcast ====================
    old_start = r'@dp\.callback_query\(lambda c: c\.data\.startswith\("start_broadcast_"\)\)\s+async def start_broadcast\(query: CallbackQuery\):'
    new_start = r'@dp.callback_query(lambda c: c.data.startswith("start_broadcast_"))\nasync def start_broadcast(query: CallbackQuery):\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)'
    content = re.sub(old_start, new_start, content, flags=re.DOTALL)

    # ==================== 10. Добавляем user в import_chats ====================
    old_import = r'@dp\.callback_query\(lambda c: c\.data\.startswith\("import_chats_"\)\)\s+async def import_chats\(query: CallbackQuery\):'
    new_import = r'@dp.callback_query(lambda c: c.data.startswith("import_chats_"))\nasync def import_chats(query: CallbackQuery):\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)'
    content = re.sub(old_import, new_import, content, flags=re.DOTALL)

    # ==================== 11. Добавляем user в import_folder ====================
    old_import_folder = r'@dp\.callback_query\(lambda c: c\.data\.startswith\("import_folder_"\)\)\s+async def import_folder\(query: CallbackQuery\):'
    new_import_folder = r'@dp.callback_query(lambda c: c.data.startswith("import_folder_"))\nasync def import_folder(query: CallbackQuery):\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)'
    content = re.sub(old_import_folder, new_import_folder, content, flags=re.DOTALL)

    # ==================== 12. Добавляем user в process_username ====================
    old_username = r'@dp\.message\(PresetEdit\.waiting_for_username\)\s+async def process_username\(message: Message, state: FSMContext\):'
    new_username = r'@dp.message(PresetEdit.waiting_for_username)\nasync def process_username(message: Message, state: FSMContext):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)'
    content = re.sub(old_username, new_username, content, flags=re.DOTALL)

    # ==================== 13. Исправляем db.get_chats вызовы ====================
    # Заменяем db.get_chats(preset_id) на db.get_chats(preset_id, user["id"])
    content = re.sub(r'db\.get_chats\(preset_id\)(?!,)', r'db.get_chats(preset_id, user["id"])', content)

    # ==================== 14. Исправляем db.get_chats в preset_menu_display ====================
    content = re.sub(r'chats = db\.get_chats\(preset\[0\]\)', r'chats = db.get_chats(preset[0], user_id)', content)

    # ==================== 15. Исправляем db.get_accounts вызовы ====================
    # В preset_menu_display
    content = re.sub(
        r'is_active = any\(broadcast_manager\.is_active\(preset\[0\], acc\[0\]\) for acc in db\.get_accounts\(\)\)',
        r'accounts = db.get_user_accounts(user_id)\n    is_active = any(broadcast_manager.is_active(preset[0], acc[0]) for acc in accounts)',
        content)

    # ==================== 16. Исправляем db.add_chat вызовы ====================
    content = re.sub(r'db\.add_chat\(preset_id, chat\[\'id\'\], chat\[\'title\'\]\)',
                     r'db.add_chat(user["id"], preset_id, chat["id"], chat["title"])', content)

    # ==================== 17. Исправляем db.chat_exists вызовы ====================
    content = re.sub(r'db\.chat_exists\(preset_id, chat\[\'id\'\]\)',
                     r'db.chat_exists(preset_id, user["id"], chat["id"])', content)

    # ==================== 18. Исправляем db.delete_chat вызовы ====================
    content = re.sub(r'db\.delete_chat\(chat_id\)', r'db.delete_chat(chat_id, user["id"])', content)

    # ==================== 19. Исправляем db.clear_chats вызовы ====================
    content = re.sub(r'db\.clear_chats\(preset_id\)', r'db.clear_chats(preset_id, user["id"])', content)

    # ==================== 20. Исправляем db.get_preset вызовы ====================
    content = re.sub(r'db\.get_preset\(preset_id\)(?!,)', r'db.get_preset(preset_id, user["id"])', content)

    # ==================== 21. Исправляем db.add_account_qr в complete_qr_2fa ====================
    content = re.sub(r'account_id = db\.add_account_qr\(phone, session_file, first_name, username\)',
                     r'account_id = db.add_account_qr(user_id, phone, session_file, first_name, username)', content)

    # ==================== 22. Исправляем db.add_history в run_broadcast ====================
    content = re.sub(r'history_id = db\.add_history\(preset_id, account_id, len\(chats\)\)',
                     r'history_id = db.add_history(user_id, preset_id, account_id, len(chats))', content)

    # ==================== 23. Исправляем db.update_history в run_broadcast ====================
    content = re.sub(r'db\.update_history\(history_id, total_sent, total_errors, loops, \'stopped\'\)',
                     r'db.update_history(history_id, user_id, total_sent, total_errors, loops, "stopped")', content)
    content = re.sub(r'db\.update_history\(history_id, total_sent, total_errors, loops, \'completed\'\)',
                     r'db.update_history(history_id, user_id, total_sent, total_errors, loops, "completed")', content)

    # ==================== 24. Исправляем db.add_account в process_code ====================
    content = re.sub(
        r'result = db\.add_account\(data\["phone"\], data\["api_id"\], data\["api_hash"\], data\["session_file"\]\)',
        r'user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)\n        result = db.add_account(user["id"], data["phone"], data["api_id"], data["api_hash"], data["session_file"])',
        content)

    # ==================== 25. Исправляем db.add_account в process_2fa ====================
    content = re.sub(
        r'result = db\.add_account\(data\["phone"\], data\["api_id"\], data\["api_hash"\], data\["session_file"\], message\.text\)',
        r'user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)\n        result = db.add_account(user["id"], data["phone"], data["api_id"], data["api_hash"], data["session_file"], message.text)',
        content)

    # ==================== 26. Исправляем db.add_preset в preset_forwarded_message ====================
    content = re.sub(
        r'preset_id = db\.add_preset\(name=data\["name"\], content_type=\'forwarded\', is_formatted=False\)',
        r'user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)\n    preset_id = db.add_preset(user["id"], name=data["name"], content_type="forwarded", is_formatted=False)',
        content)

    # ==================== 27. Исправляем db.add_preset в preset_duration ====================
    old_preset_create = r'preset_id = db\.add_preset\(\s+name=data\["name"\],\s+content_type=data\.get\(\'content_type\', \'text\'\),\s+message_text=data\.get\(\'message_text\', \'\'\),\s+media_path=data\.get\(\'media_path\'\),\s+delay_min=data\[\'delay_min\'\],\s+delay_max=data\[\'delay_max\'\],\s+duration=duration,\s+forward_from=data\.get\(\'forward_from\'\),\s+is_formatted=data\.get\(\'is_formatted\', False\),\s+forwarded_data=data\.get\(\'forwarded_data\'\)\s+\)'
    new_preset_create = r'user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)\n            preset_id = db.add_preset(\n                user_id=user["id"],\n                name=data["name"],\n                content_type=data.get("content_type", "text"),\n                message_text=data.get("message_text", ""),\n                media_path=data.get("media_path"),\n                delay_min=data["delay_min"],\n                delay_max=data["delay_max"],\n                duration=duration,\n                forward_from=data.get("forward_from"),\n                is_formatted=data.get("is_formatted", False),\n                forwarded_data=data.get("forwarded_data")\n            )'
    content = re.sub(old_preset_create, new_preset_create, content, flags=re.DOTALL)

    # ==================== 28. Исправляем лишний except ValueError ====================
    # В process_cycle_delay
    content = re.sub(
        r'except ValueError:\s+await message\.answer\("❌ Введите число"\)\s+if preset:\s+await preset_menu_display\(message, preset, user\["id"\]\)\s+except ValueError:\s+await message\.answer\("❌ Введите число"\)',
        r'except ValueError:\n        await message.answer("❌ Введите число")', content)

    # В process_new_duration
    content = re.sub(
        r'except ValueError:\s+await message\.answer\("❌ Введите число"\)\s+if preset:\s+await preset_menu_display\(message, preset, user\["id"\]\)\s+except ValueError:\s+await message\.answer\("❌ Введите число"\)',
        r'except ValueError:\n        await message.answer("❌ Введите число")', content)

    # ==================== 29. Добавляем user в вызовы preset_menu_display ====================
    content = re.sub(r'await preset_menu_display\(message, preset\)',
                     r'await preset_menu_display(message, preset, user["id"])', content)
    content = re.sub(r'await preset_menu_display\(query, preset\)',
                     r'await preset_menu_display(query, preset, user["id"])', content)

    # ==================== 30. Исправляем параметры preset_menu_display ====================
    old_display = r'async def preset_menu_display\(target, preset\):'
    new_display = r'async def preset_menu_display(target, preset, user_id):'
    content = content.replace(old_display, new_display)

    # ==================== 31. Добавляем user в account_details ====================
    # Уже есть, проверяем
    if 'user = db.get_or_create_user' not in content[
        content.find('async def account_details'):content.find('async def account_details') + 1000]:
        content = re.sub(
            r'@dp\.callback_query\(lambda c: c\.data\.startswith\("acc_"\)\)\s+async def account_details\(query: CallbackQuery\):\s+await query\.answer\(\)\s+acc_id = int\(query\.data\.split\("_"\)\[1\]\)\s+acc = db\.get_account\(acc_id\)',
            r'@dp.callback_query(lambda c: c.data.startswith("acc_"))\nasync def account_details(query: CallbackQuery):\n    await query.answer()\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)\n    acc_id = int(query.data.split("_")[1])\n    acc = db.get_account(acc_id, user["id"])',
            content,
            flags=re.DOTALL
        )

    # ==================== 32. Добавляем user в delete_account ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("delacc_yes_"\)\)\s+async def delete_account\(query: CallbackQuery\):\s+await query\.answer\("✅ Удалено"\)\s+acc_id = int\(query\.data\.split\("_"\)\[2\]\)\s+db\.delete_account\(acc_id\)',
        r'@dp.callback_query(lambda c: c.data.startswith("delacc_yes_"))\nasync def delete_account(query: CallbackQuery):\n    await query.answer("✅ Удалено")\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)\n    acc_id = int(query.data.split("_")[2])\n    db.delete_account(acc_id, user["id"])',
        content,
        flags=re.DOTALL
    )

    # ==================== 33. Добавляем user в list_presets ====================
    content = re.sub(
        r'@dp\.message\(F\.text == "📦 Мои пресеты"\)\s+async def list_presets\(message: Message\):',
        r'@dp.message(F.text == "📦 Мои пресеты")\nasync def list_presets(message: Message):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)',
        content,
        flags=re.DOTALL
    )

    # ==================== 34. Добавляем user в run_preset ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("run_preset_"\)\)\s+async def run_preset\(query: CallbackQuery\):\s+await query\.answer\(\)\s+preset_id = int\(query\.data\.split\("_"\)\[2\]\)\s+chats = db\.get_chats\(preset_id\)',
        r'@dp.callback_query(lambda c: c.data.startswith("run_preset_"))\nasync def run_preset(query: CallbackQuery):\n    await query.answer()\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)\n    preset_id = int(query.data.split("_")[2])\n    chats = db.get_chats(preset_id, user["id"])',
        content,
        flags=re.DOTALL
    )

    # ==================== 35. Исправляем вызов client_manager.run_broadcast в start_broadcast ====================
    content = re.sub(r'asyncio\.create_task\(client_manager\.run_broadcast\(preset_id, account_id\)\)',
                     r'asyncio.create_task(client_manager.run_broadcast(user["id"], preset_id, account_id))', content)

    # ==================== 36. Исправляем db.get_account в active_broadcasts ====================
    content = re.sub(r'account = db\.get_account\(account_id\)',
                     r'account = db.get_account(account_id, user["id"])', content)

    # ==================== 37. Исправляем db.get_preset в active_broadcasts ====================
    content = re.sub(r'preset = db\.get_preset\(preset_id\)',
                     r'preset = db.get_preset(preset_id, user["id"])', content)

    # ==================== 38. Исправляем db.get_preset в status ====================
    content = re.sub(r'preset = db\.get_preset\(preset_id\)',
                     r'preset = db.get_preset(preset_id, user["id"])', content)

    # ==================== 39. Добавляем user в view_chats ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("view_chats_"\)\)\s+async def view_chats\(query: CallbackQuery\):\s+await query\.answer\(\)\s+preset_id = int\(query\.data\.split\("_"\)\[2\]\)\s+chats = db\.get_chats\(preset_id\)',
        r'@dp.callback_query(lambda c: c.data.startswith("view_chats_"))\nasync def view_chats(query: CallbackQuery):\n    await query.answer()\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)\n    preset_id = int(query.data.split("_")[2])\n    chats = db.get_chats(preset_id, user["id"])',
        content,
        flags=re.DOTALL
    )

    # ==================== 40. Добавляем user в delete_chat ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("delchat_"\)\)\s+async def delete_chat\(query: CallbackQuery\):\s+await query\.answer\("✅ Чат удален"\)\s+parts = query\.data\.split\("_"\)\s+chat_id = int\(parts\[1\]\)\s+preset_id = int\(parts\[2\]\)\s+db\.delete_chat\(chat_id\)',
        r'@dp.callback_query(lambda c: c.data.startswith("delchat_"))\nasync def delete_chat(query: CallbackQuery):\n    await query.answer("✅ Чат удален")\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)\n    parts = query.data.split("_")\n    chat_id = int(parts[1])\n    preset_id = int(parts[2])\n    db.delete_chat(chat_id, user["id"])',
        content,
        flags=re.DOTALL
    )

    # ==================== 41. Добавляем user в clear_chats ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("confirm_clear_"\)\)\s+async def clear_chats\(query: CallbackQuery\):\s+await query\.answer\("✅ Все чаты удалены"\)\s+preset_id = int\(query\.data\.split\("_"\)\[2\]\)\s+db\.clear_chats\(preset_id\)',
        r'@dp.callback_query(lambda c: c.data.startswith("confirm_clear_"))\nasync def clear_chats(query: CallbackQuery):\n    await query.answer("✅ Все чаты удалены")\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)\n    preset_id = int(query.data.split("_")[2])\n    db.clear_chats(preset_id, user["id"])',
        content,
        flags=re.DOTALL
    )

    # ==================== 42. Добавляем user в add_by_username ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data == "add_by_username"\)\s+async def add_by_username\(query: CallbackQuery, state: FSMContext\):',
        r'@dp.callback_query(lambda c: c.data == "add_by_username")\nasync def add_by_username(query: CallbackQuery, state: FSMContext):\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)',
        content,
        flags=re.DOTALL
    )

    # ==================== 43. Добавляем user в process_username ====================
    content = re.sub(
        r'@dp\.message\(PresetEdit\.waiting_for_username\)\s+async def process_username\(message: Message, state: FSMContext\):',
        r'@dp.message(PresetEdit.waiting_for_username)\nasync def process_username(message: Message, state: FSMContext):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)',
        content,
        flags=re.DOTALL
    )

    # ==================== 44. Добавляем user в add_from_account ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data == "add_from_account"\)\s+async def add_from_account\(query: CallbackQuery, state: FSMContext\):',
        r'@dp.callback_query(lambda c: c.data == "add_from_account")\nasync def add_from_account(query: CallbackQuery, state: FSMContext):\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)',
        content,
        flags=re.DOTALL
    )

    # ==================== 45. Добавляем user в select_folder ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("select_folder_"\)\)\s+async def select_folder\(query: CallbackQuery, state: FSMContext\):',
        r'@dp.callback_query(lambda c: c.data.startswith("select_folder_"))\nasync def select_folder(query: CallbackQuery, state: FSMContext):\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)',
        content,
        flags=re.DOTALL
    )

    # ==================== 46. Добавляем user в from_folder ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("from_folder_"\)\)\s+async def from_folder\(query: CallbackQuery, state: FSMContext\):',
        r'@dp.callback_query(lambda c: c.data.startswith("from_folder_"))\nasync def from_folder(query: CallbackQuery, state: FSMContext):\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)',
        content,
        flags=re.DOTALL
    )

    # ==================== 47. Добавляем user в edit_delay ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("edit_delay_"\)\)\s+async def edit_delay\(query: CallbackQuery, state: FSMContext\):\s+await query\.answer\(\)\s+preset_id = int\(query\.data\.split\("_"\)\[2\]\)',
        r'@dp.callback_query(lambda c: c.data.startswith("edit_delay_"))\nasync def edit_delay(query: CallbackQuery, state: FSMContext):\n    await query.answer()\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)\n    preset_id = int(query.data.split("_")[2])',
        content,
        flags=re.DOTALL
    )

    # ==================== 48. Добавляем user в edit_duration ====================
    content = re.sub(
        r'@dp\.callback_query\(lambda c: c\.data\.startswith\("edit_duration_"\)\)\s+async def edit_duration\(query: CallbackQuery, state: FSMContext\):\s+await query\.answer\(\)\s+preset_id = int\(query\.data\.split\("_"\)\[2\]\)',
        r'@dp.callback_query(lambda c: c.data.startswith("edit_duration_"))\nasync def edit_duration(query: CallbackQuery, state: FSMContext):\n    await query.answer()\n    user = db.get_or_create_user(query.from_user.id, query.from_user.username, query.from_user.first_name)\n    preset_id = int(query.data.split("_")[2])',
        content,
        flags=re.DOTALL
    )

    # ==================== 49. Добавляем user в process_new_delay_max ====================
    content = re.sub(
        r'@dp\.message\(PresetEdit\.waiting_for_new_delay_max\)\s+async def process_new_delay_max\(message: Message, state: FSMContext\):',
        r'@dp.message(PresetEdit.waiting_for_new_delay_max)\nasync def process_new_delay_max(message: Message, state: FSMContext):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)',
        content,
        flags=re.DOTALL
    )

    # ==================== 50. Добавляем user в process_new_duration ====================
    content = re.sub(
        r'@dp\.message\(PresetEdit\.waiting_for_new_duration\)\s+async def process_new_duration\(message: Message, state: FSMContext\):',
        r'@dp.message(PresetEdit.waiting_for_new_duration)\nasync def process_new_duration(message: Message, state: FSMContext):\n    user = db.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.first_name)',
        content,
        flags=re.DOTALL
    )

    # Сохраняем исправленный файл
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(content)

    if content != original_content:
        print(f"\n✅ Сделано {changes} исправлений!")
        return True
    else:
        print("\n⚠️ Изменений не найдено. Возможно, файл уже исправлен?")
        return True


def main():
    print("=" * 60)
    print("🔧 ПАТЧ ДЛЯ ИСПРАВЛЕНИЯ БОТА РАССЫЛОК v3 - ФИНАЛЬНАЯ ВЕРСИЯ")
    print("=" * 60)
    print()

    # Ищем файл бота
    py_files = [f for f in os.listdir('.') if
                f.endswith('.py') and f not in ['fix_bot.py', 'fix_bot_v2.py', 'fix_bot_v3.py']]

    if not py_files:
        print("❌ Не найдены Python файлы!")
        return

    print("📁 Найдены Python файлы:")
    for i, f in enumerate(py_files, 1):
        print(f"   {i}. {f}")

    choice = input(f"\nВведите номер файла (1-{len(py_files)}) или имя: ").strip()

    if choice.isdigit() and 1 <= int(choice) <= len(py_files):
        bot_file = py_files[int(choice) - 1]
    else:
        bot_file = choice

    if not os.path.exists(bot_file):
        print(f"❌ Файл {bot_file} не найден!")
        return

    print(f"\n📄 Исправляем файл: {bot_file}")
    print()

    confirm = input("Продолжить? (y/n): ").strip().lower()
    if confirm != 'y':
        print("❌ Отменено")
        return

    if fix_bot_file(bot_file):
        print("\n" + "=" * 60)
        print("✅ ПАТЧ УСПЕШНО ПРИМЕНЕН!")
        print("=" * 60)
        print("\n📌 ДАЛЬНЕЙШИЕ ДЕЙСТВИЯ:")
        print("   1. Удалите старую базу данных: del bot.db")
        print("   2. Запустите бота: python", bot_file)
        print("   3. Проверьте работу бота")
        print("\n💾 Бэкап сохранен рядом с оригиналом")
    else:
        print("\n❌ Ошибка при исправлении файла!")


if __name__ == "__main__":
    main()