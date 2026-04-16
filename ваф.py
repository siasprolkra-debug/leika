import asyncio
import logging
import sqlite3
import json
import os
import hashlib
import random
import socks
import time
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
from collections import OrderedDict
from io import BytesIO  # ДОБАВИТЬ ЭТОТ ИМПОРТ

import segno  # ДОБАВИТЬ ЭТОТ ИМПОРТ (если используете segno)
from telethon import TelegramClient
from telethon.network.connection.tcpabridged import ConnectionTcpAbridged
from telethon import TelegramClient, functions
from telethon.errors import (
    SessionPasswordNeededError,
    FloodWaitError
)
from telethon.tl.types import (
    MessageEntityTextUrl, MessageEntityUrl, MessageEntityMention,
    MessageEntityHashtag, MessageEntityBold, MessageEntityItalic,
    MessageEntityCode, MessageEntityPre, MessageEntityStrike
)

from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram import F  # убедитесь, что импорт есть
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
    BufferedInputFile  # ДОБАВИТЬ ЭТОТ ИМПОРТ
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.exceptions import TelegramBadRequest

# ==================== ИМПОРТЫ ДЛЯ ПРОВЕРКИ IP ====================
CHATS_PER_PAGE = 10  # Количество чатов на странице
MAX_ERRORS_PER_CHAT = 1  # Максимальное количество ошибок для чата перед предложением удалить

# ==================== НАСТРОЙКИ ПРОВЕРКИ ПОДПИСКИ ====================
# ДИАГНОСТИЧЕСКИЙ ОБРАБОТЧИК - ДОБАВИТЬ ПЕРВЫМ!

REQUIRED_CHANNELS = [
    "@kiloyaka",  # ЗАМЕНИТЕ НА ВАШИ КАНАЛЫ
    "@tafikov",
]
SUBSCRIPTION_CACHE_TTL = 300  # 5 минут
SUBSCRIPTION_CHECK_INTERVAL = 300  # Интервал фоновой проверки

# ==================== КОНФИГУРАЦИЯ ====================
BOT_TOKEN = "8745224323:AAFLvGid5PfmSUFqNoeRXOrn9hXItpYLc3A"

# ==================== НАСТРОЙКИ ПРОВЕРКИ АККАУНТОВ ====================
ACCOUNT_CHECK_INTERVAL = 60  # Секунд между проверками (по умолчанию 60)
AUTO_DELETE_INVALID = True  # Автоматически удалять недействительные аккаунты
NOTIFY_ON_DELETE = True  # Уведомлять админа при удален
# ==================== АДМИНИСТРАТОРЫ ====================
OWNER_ID = 6897371200

# ==================== НАСТРОЙКА ЛОГИРОВАНИЯ ====================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# ==================== ИНИЦИАЛИЗАЦИЯ БОТА ====================
bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

# ==================== ИМПОРТЫ ДЛЯ ПРОВЕРКИ IP ====================
# ==================== ИМПОРТЫ ДЛЯ ПРОВЕРКИ IP ====================
# Объявляем переменные заранее (глобально)
aiohttp = None
ProxyConnector = None
AIOHTTP_AVAILABLE = False

try:
    import aiohttp
    from aiohttp_socks import ProxyConnector
    AIOHTTP_AVAILABLE = True
    print("✅ aiohttp-socks установлен - IP прокси будет определяться")
except ImportError:
    # Переменные уже объявлены выше как None
    AIOHTTP_AVAILABLE = False
    print("⚠️ aiohttp-socks НЕ УСТАНОВЛЕН! IP прокси не будет определяться")
    print("⚠️ Установите: pip install aiohttp-socks")

# ==================== УПРАВЛЕНИЕ ДОСТУПОМ ====================
class ProxyManager:
    """Менеджер для работы с прокси"""

    PROXY_TYPES = {
        'socks5': socks.SOCKS5,
        'socks4': socks.SOCKS4,
        'http': socks.HTTP,
    }

    @staticmethod
    def parse_proxy_string(proxy_string: str) -> Optional[dict]:
        """
        Парсит строку прокси в формате:
        type://user:pass@host:port
        или
        type://host:port
        """
        if not proxy_string or proxy_string.strip() == "":
            return None

        proxy_string = proxy_string.strip()

        # Поддерживаемые типы
        proxy_types = ['socks5', 'socks4', 'http', 'https']

        for ptype in proxy_types:
            if proxy_string.startswith(f"{ptype}://"):
                # Убираем тип
                rest = proxy_string[len(f"{ptype}://"):]

                # Проверяем наличие аутентификации
                if '@' in rest:
                    # Формат: user:pass@host:port
                    auth_part, host_part = rest.split('@', 1)
                    if ':' in auth_part:
                        username, password = auth_part.split(':', 1)
                    else:
                        username, password = auth_part, ''
                else:
                    username, password = None, None
                    host_part = rest

                # Парсим host:port
                if ':' in host_part:
                    host, port_str = host_part.rsplit(':', 1)
                    try:
                        port = int(port_str)
                    except ValueError:
                        continue
                else:
                    continue

                # Определяем тип для socks
                proxy_type = ProxyManager.PROXY_TYPES.get(ptype.replace('https', 'socks5'), socks.SOCKS5)

                proxy_dict = {
                    'proxy_type': proxy_type,
                    'addr': host,
                    'port': port,
                }
                if username:
                    proxy_dict['username'] = username
                if password:
                    proxy_dict['password'] = password

                return proxy_dict

        return None

    @staticmethod
    def proxy_to_string(proxy_dict: Optional[dict]) -> Optional[str]:
        """Преобразует словарь прокси в строку"""
        if not proxy_dict:
            return None

        # Определяем тип строки
        proxy_type_map = {
            socks.SOCKS5: 'socks5',
            socks.SOCKS4: 'socks4',
            socks.HTTP: 'http',
        }

        ptype = proxy_type_map.get(proxy_dict.get('proxy_type'), 'socks5')
        host = proxy_dict.get('addr', '')
        port = proxy_dict.get('port', 0)
        username = proxy_dict.get('username')
        password = proxy_dict.get('password')

        if username and password:
            return f"{ptype}://{username}:{password}@{host}:{port}"
        elif username:
            return f"{ptype}://{username}@{host}:{port}"
        else:
            return f"{ptype}://{host}:{port}"


# ==================== ОБНОВЛЕНИЕ БАЗЫ ДАННЫХ ====================
def add_proxy_column():
    """Добавляет колонку proxy в таблицу accounts"""
    cursor = db.conn.cursor()
    try:
        cursor.execute("ALTER TABLE accounts ADD COLUMN proxy TEXT")
        db.conn.commit()
        logger.info("✅ Добавлена колонка proxy в таблицу accounts")
    except sqlite3.OperationalError:
        # Колонка уже существует
        pass

    # Также добавляем колонку proxy_type для хранения типа прокси (старый формат)
    try:
        cursor.execute("ALTER TABLE accounts ADD COLUMN proxy_type TEXT")
        db.conn.commit()
    except sqlite3.OperationalError:
        pass

class AccessManager:
    def __init__(self):
        self.admins = {
            OWNER_ID: {"name": "Владелец", "role": "owner", "added_by": None, "added_at": datetime.now()}
        }
        self._load_from_db()

    def _load_from_db(self):
        try:
            cursor = db.conn.cursor()
            cursor.execute(
                "CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY, name TEXT, role TEXT, added_by INTEGER, added_at TIMESTAMP)")
            cursor.execute("SELECT user_id, name, role, added_by, added_at FROM admins")
            for row in cursor.fetchall():
                user_id, name, role, added_by, added_at = row
                # Исправление: проверяем тип added_at
                if added_at:
                    try:
                        if isinstance(added_at, str):
                            added_at_dt = datetime.fromisoformat(added_at)
                        else:
                            added_at_dt = added_at
                    except:
                        added_at_dt = datetime.now()
                else:
                    added_at_dt = datetime.now()

                self.admins[user_id] = {
                    "name": name,
                    "role": role,
                    "added_by": added_by,
                    "added_at": added_at_dt
                }
        except Exception as e:
            logger.error(f"Error loading admins: {e}")

    def _save_to_db(self, user_id, name, role, added_by):
        try:
            cursor = db.conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO admins (user_id, name, role, added_by, added_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, name, role, added_by, datetime.now().isoformat()))
            db.conn.commit()
        except Exception as e:
            logger.error(f"Error saving admin: {e}")

    def is_allowed(self, user_id):
        return user_id in self.admins

    def get_role(self, user_id):
        if user_id in self.admins:
            return self.admins[user_id]["role"]
        return None

    def get_name(self, user_id):
        if user_id in self.admins:
            return self.admins[user_id]["name"]
        return str(user_id)

    def add_admin(self, user_id, name, added_by):
        if user_id in self.admins:
            return False, "Пользователь уже является администратором"
        self.admins[user_id] = {
            "name": name,
            "role": "admin",
            "added_by": added_by,
            "added_at": datetime.now()
        }
        self._save_to_db(user_id, name, "admin", added_by)
        return True, "Администратор добавлен"

    def remove_admin(self, user_id):
        if user_id not in self.admins:
            return False, "Пользователь не является администратором"
        if self.admins[user_id]["role"] == "owner":
            return False, "Нельзя удалить владельца"
        del self.admins[user_id]
        try:
            cursor = db.conn.cursor()
            cursor.execute("DELETE FROM admins WHERE user_id = ?", (user_id,))
            db.conn.commit()
        except Exception as e:
            logger.error(f"Error removing admin: {e}")
        return True, "Администратор удален"

    def get_admins_list(self):
        result = []
        for uid, info in self.admins.items():
            result.append({
                "id": uid,
                "name": info["name"],
                "role": info["role"],
                "added_by": info.get("added_by"),
                "added_at": info.get("added_at")
            })
        return result


# ==================== MIDDLEWARE ДЛЯ ПРОВЕРКИ ДОСТУПА ====================
class AuthMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user_id = event.from_user.id

        # Пропускаем кнопку проверки подписки
        if isinstance(event, CallbackQuery) and event.data == "check_subscription":
            return await handler(event, data)

        # Получаем или создаем пользователя
        user_data = user_manager.get_user(user_id)
        if not user_data:
            user_data = user_manager.create_or_update(
                user_id,
                event.from_user.first_name,
                event.from_user.username
            )

        # Принудительная проверка подписки
        is_verified, subscription_status = await subscription_checker.verify_user(user_data, force_check=True)

        logger.info(f"Пользователь {user_id}: подписка={is_verified}, админ={user_data.is_admin}")

        # Если админ - пропускаем
        if user_data.is_admin or user_data.role == 'owner':
            data['user_role'] = user_data.role
            data['user_info'] = user_data
            return await handler(event, data)

        # Если НЕ ПОДПИСАН - БЛОКИРУЕМ ВСЕ
        if not is_verified:
            logger.info(f"Пользователь {user_id} НЕ ПОДПИСАН - БЛОКИРУЕМ")

            if isinstance(event, CallbackQuery):
                await event.answer("🔒 Вы не подписаны на каналы!", show_alert=True)
                await self._show_subscription_required(event, user_data)
            elif isinstance(event, Message):
                await self._show_subscription_required(event, user_data)

            return  # ❌ НЕ вызываем handler

        # Подписан - даем доступ
        data['user_role'] = user_data.role
        data['user_info'] = user_data
        return await handler(event, data)

    async def _show_subscription_required(self, event, user_data):
        """Показывает сообщение о необходимости подписки (без меню)"""
        text = "🔒 **Доступ ограничен**\n\nДля использования бота подпишитесь на каналы:\n\n"
        for channel in REQUIRED_CHANNELS:
            text += f"• [{channel}](https://t.me/{channel.lstrip('@')})\n"
        text += "\n✅ **После подписки нажмите кнопку «Проверить подписку»**"

        try:
            if isinstance(event, CallbackQuery):
                # Для callback - пробуем отредактировать
                try:
                    await event.message.edit_text(
                        text,
                        parse_mode=None,
                        reply_markup=subscription_checker.get_subscription_keyboard(),
                        disable_web_page_preview=True
                    )
                except TelegramBadRequest as e:
                    if "message is not modified" in str(e):
                        # Сообщение уже такое, ничего не делаем
                        pass
                    else:
                        # Другая ошибка - отправляем новое
                        await event.message.answer(
                            text,
                            parse_mode=None,
                            reply_markup=subscription_checker.get_subscription_keyboard(),
                            disable_web_page_preview=True
                        )
            elif isinstance(event, Message):
                # Для сообщения - отправляем новое
                await event.answer(
                    text,
                    parse_mode=None,
                    reply_markup=subscription_checker.get_subscription_keyboard(),
                    disable_web_page_preview=True
                )
        except Exception as e:
            logger.error(f"Ошибка при показе сообщения о подписке: {e}")


# ==================== СОСТОЯНИЯ FSM ====================
class AccountAuth(StatesGroup):
    api_id = State()
    api_hash = State()
    phone = State()
    code = State()
    two_fa = State()
    proxy = State()  # ДОБАВИТЬ


class PresetCreation(StatesGroup):
    name = State()
    content_type = State()
    message_text = State()
    media_path = State()
    delay_min = State()
    delay_max = State()
    duration = State()
    forward_from = State()
    forwarded_message = State()
    preset_id = State()
    delay_between_cycles = State()  # НОВОЕ


class PresetEdit(StatesGroup):
    waiting_for_new_delay_min = State()
    waiting_for_new_delay_max = State()
    waiting_for_new_duration = State()
    waiting_for_account = State()
    waiting_for_username = State()
    waiting_for_forwarded = State()
    waiting_for_new_content_type = State()
    waiting_for_forward_from = State()
    waiting_for_media_or_text = State()  # Универсальное состояние для текста и медиа
    waiting_for_new_name = State()  # НОВОЕ - для изменения названия
    waiting_for_cycle_delay = State()  # НОВОЕ
    waiting_for_parallel_chats = State()  # ДОБАВИТЬ
    waiting_for_chunk_size = State()  # ДОБАВИТЬ
    waiting_for_chunk_delay = State()  # ДОБАВИТЬ
    waiting_for_proxy = State()  # ✅ ДОБАВЬТЕ ЭТУ СТРОКУ

# ==================== УПРАВЛЕНИЕ РАССЫЛКАМИ ====================
class BroadcastManager:
    def __init__(self):
        self.active = {}
        self.stopped = set()
        self.flood_locks = {}  # Словарь для блокировок по аккаунтам

    def is_account_in_broadcast(self, account_id):
        """Проверяет, используется ли аккаунт в активной рассылке"""
        for preset_id, accounts in self.active.items():
            if account_id in accounts:
                info = accounts[account_id]
                if info['status'] in ['running', 'flood_wait']:
                    return True
        return False

    def is_active(self, preset_id, account_id=None):
        if preset_id not in self.active:
            return False
        if account_id:
            return account_id in self.active[preset_id] and self.active[preset_id][account_id]['status'] in ['running',
                                                                                                             'flood_wait']
        return any(data['status'] in ['running', 'flood_wait'] for data in self.active.get(preset_id, {}).values())

    def start(self, preset_id, account_id, total_chats, chat_ids_list=None):
        if preset_id not in self.active:
            self.active[preset_id] = {}
        self.active[preset_id][account_id] = {
            'sent': 0,
            'errors': 0,
            'total': total_chats,
            'start_time': time.time(),
            'consecutive_errors': 0,
            'status': 'running',
            'current_index': 0,
            'loop_count': 0,
            'flood_wait_until': 0,
            'flood_wait_message': None,
            'duration_minutes': None,
            'total_chats_list': chat_ids_list or []  # ← ДОБАВИТЬ ЭТУ СТРОКУ
        }
        if (preset_id, account_id) in self.stopped:
            self.stopped.remove((preset_id, account_id))

    def set_duration(self, preset_id, account_id, duration_minutes):
        if preset_id in self.active and account_id in self.active[preset_id]:
            self.active[preset_id][account_id]['duration_minutes'] = duration_minutes

    def stop(self, preset_id, account_id):
        if preset_id in self.active and account_id in self.active[preset_id]:
            self.active[preset_id][account_id]['status'] = 'stopped'
            self.stopped.add((preset_id, account_id))

    def reset_consecutive_errors(self, preset_id, account_id):
        """Сбрасывает счетчик последовательных ошибок"""
        if preset_id in self.active and account_id in self.active[preset_id]:
            self.active[preset_id][account_id]['consecutive_errors'] = 0

    def increment_consecutive_errors(self, preset_id, account_id):
        """Увеличивает счетчик последовательных ошибок"""
        if preset_id in self.active and account_id in self.active[preset_id]:
            self.active[preset_id][account_id]['consecutive_errors'] += 1
            return self.active[preset_id][account_id]['consecutive_errors']
        return 0

    def update(self, preset_id, account_id, sent=0, errors=0, current_index=None):
        if preset_id in self.active and account_id in self.active[preset_id]:
            if sent:
                self.active[preset_id][account_id]['sent'] += sent
                # Если есть успешная отправка - сбрасываем счетчик ошибок
                if sent > 0:
                    self.reset_consecutive_errors(preset_id, account_id)
            if errors:
                self.active[preset_id][account_id]['errors'] += errors

    def set_flood_wait(self, preset_id, account_id, wait_seconds, message=None):
        if preset_id in self.active and account_id in self.active[preset_id]:
            self.active[preset_id][account_id]['flood_wait_until'] = time.time() + wait_seconds
            self.active[preset_id][account_id]['flood_wait_message'] = message
            self.active[preset_id][account_id]['status'] = 'flood_wait'

    def clear_flood_wait(self, preset_id, account_id):
        if preset_id in self.active and account_id in self.active[preset_id]:
            self.active[preset_id][account_id]['flood_wait_until'] = 0
            self.active[preset_id][account_id]['flood_wait_message'] = None
            self.active[preset_id][account_id]['status'] = 'running'

    def is_flood_wait(self, preset_id, account_id):
        if preset_id in self.active and account_id in self.active[preset_id]:
            if self.active[preset_id][account_id]['flood_wait_until'] > time.time():
                return True
            elif self.active[preset_id][account_id]['status'] == 'flood_wait':
                self.clear_flood_wait(preset_id, account_id)
        return False

    def increment_loop(self, preset_id, account_id):
        if preset_id in self.active and account_id in self.active[preset_id]:
            self.active[preset_id][account_id]['loop_count'] += 1
            self.active[preset_id][account_id]['current_index'] = 0

    def remove(self, preset_id, account_id=None):
        if account_id:
            if preset_id in self.active and account_id in self.active[preset_id]:
                del self.active[preset_id][account_id]
            if (preset_id, account_id) in self.stopped:
                self.stopped.remove((preset_id, account_id))
            if preset_id in self.active and not self.active[preset_id]:
                del self.active[preset_id]
        else:
            if preset_id in self.active:
                del self.active[preset_id]
            self.stopped = {(p, a) for p, a in self.stopped if p != preset_id}

    def get_info(self, preset_id, account_id=None):
        if account_id:
            return self.active.get(preset_id, {}).get(account_id)
        return self.active.get(preset_id)

    # В КЛАССЕ BroadcastManager ЗАМЕНИТЕ МЕТОД get_all_active:

    def get_all_active(self):
        """Возвращает все активные рассылки (включая flood_wait)"""
        result = []
        for preset_id, accounts in self.active.items():
            for account_id, data in accounts.items():
                # Показываем и running, и flood_wait
                if data.get('status') in ['running', 'flood_wait']:
                    result.append((preset_id, account_id, data))
                    logger.debug(
                        f"Найдена активная рассылка: preset={preset_id}, account={account_id}, status={data.get('status')}")
        return result

    async def wait_for_flood_safe(self, preset_id, account_id):
        """Безопасное ожидание Flood Wait с блокировкой"""
        # Создаем блокировку для аккаунта если ее нет
        if account_id not in self.flood_locks:
            self.flood_locks[account_id] = asyncio.Lock()

        async with self.flood_locks[account_id]:
            if preset_id in self.active and account_id in self.active[preset_id]:
                info = self.active[preset_id][account_id]
                if info.get('status') == 'flood_wait':
                    wait_until = info.get('flood_wait_until', 0)
                    wait_seconds = wait_until - time.time()
                    if wait_seconds > 0:
                        logger.info(f"⏳ Аккаунт в FloodWait, безопасное ожидание {wait_seconds} сек")
                        await asyncio.sleep(wait_seconds + 1)
                        self.clear_flood_wait(preset_id, account_id)
                        return True
            return False


broadcast_manager = BroadcastManager()


# ==================== БАЗА ДАННЫХ ====================
def adapt_datetime(dt):
    return dt.isoformat()


def convert_datetime(s):
    try:
        return datetime.fromisoformat(s.decode())
    except:
        return datetime.now()


sqlite3.register_adapter(datetime, adapt_datetime)
sqlite3.register_converter("timestamp", convert_datetime)


# ==================== МОДЕЛЬ ДАННЫХ ПОЛЬЗОВАТЕЛЯ ====================
@dataclass
class UserData:
    user_id: int
    first_name: str
    username: Optional[str]
    subscribed_channels: List[str]
    last_check: datetime
    is_verified: bool
    is_admin: bool = False
    role: str = "user"
    added_by: Optional[int] = None
    added_at: Optional[datetime] = None

    def to_dict(self):
        data = asdict(self)
        data['last_check'] = self.last_check.isoformat()
        if self.added_at:
            data['added_at'] = self.added_at.isoformat()
        return data

    @classmethod
    def from_dict(cls, data):
        data['last_check'] = datetime.fromisoformat(data['last_check'])
        if data.get('added_at'):
            data['added_at'] = datetime.fromisoformat(data['added_at'])
        return cls(**data)


# ==================== КЭШ ПОДПИСОК ====================
class SubscriptionCache:
    def __init__(self, max_size: int = 1000, ttl: int = SUBSCRIPTION_CACHE_TTL):
        self.cache: OrderedDict = OrderedDict()
        self.max_size = max_size
        self.ttl = ttl

    def get(self, user_id: int) -> Optional[UserData]:
        if user_id in self.cache:
            data = self.cache[user_id]
            if datetime.now() - data.last_check < timedelta(seconds=self.ttl):
                self.cache.move_to_end(user_id)
                return data
            else:
                del self.cache[user_id]
        return None

    def set(self, user_id: int, data: UserData):
        if user_id in self.cache:
            self.cache.move_to_end(user_id)
        self.cache[user_id] = data
        if len(self.cache) > self.max_size:
            self.cache.popitem(last=False)

    def invalidate(self, user_id: int):
        if user_id in self.cache:
            del self.cache[user_id]

    def clear(self):
        self.cache.clear()


# ==================== МЕНЕДЖЕР ПОЛЬЗОВАТЕЛЕЙ ====================
class UserManager:
    def __init__(self):
        self.cache = SubscriptionCache()
        self._init_db()
        self._load_from_db()

    def _init_db(self):
        cursor = db.conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                subscribed_channels TEXT,
                last_check TIMESTAMP,
                is_verified BOOLEAN,
                is_admin BOOLEAN DEFAULT 0,
                role TEXT DEFAULT 'user',
                added_by INTEGER,
                added_at TIMESTAMP
            )
        """)
        db.conn.commit()

    def _load_from_db(self):
        try:
            cursor = db.conn.cursor()
            cursor.execute("SELECT * FROM users")
            for row in cursor.fetchall():
                user_data = UserData(
                    user_id=row[0],
                    first_name=row[1],
                    username=row[2],
                    subscribed_channels=json.loads(row[3]) if row[3] else [],
                    last_check=datetime.fromisoformat(row[4]) if isinstance(row[4], str) else row[4],
                    is_verified=bool(row[5]),
                    is_admin=bool(row[6]),
                    role=row[7] or 'user',
                    added_by=row[8],
                    added_at=row[9] if isinstance(row[9], (datetime, type(None))) else datetime.fromisoformat(row[9]) if
                    row[9] else None
                )
                self.cache.set(user_data.user_id, user_data)
        except Exception as e:
            logger.error(f"Error loading users: {e}")

    def _save_to_db(self, user_data: UserData):
        try:
            cursor = db.conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO users 
                (user_id, first_name, username, subscribed_channels, last_check, is_verified, is_admin, role, added_by, added_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                user_data.user_id,
                user_data.first_name,
                user_data.username,
                json.dumps(user_data.subscribed_channels),
                user_data.last_check.isoformat(),
                user_data.is_verified,
                user_data.is_admin,
                user_data.role,
                user_data.added_by,
                user_data.added_at.isoformat() if user_data.added_at else None
            ))
            db.conn.commit()
        except Exception as e:
            logger.error(f"Error saving user: {e}")

    def get_user(self, user_id: int) -> Optional[UserData]:
        user_data = self.cache.get(user_id)
        if user_data:
            return user_data

        try:
            cursor = db.conn.cursor()
            cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
            row = cursor.fetchone()
            if row:
                user_data = UserData(
                    user_id=row[0],
                    first_name=row[1],
                    username=row[2],
                    subscribed_channels=json.loads(row[3]) if row[3] else [],
                    last_check=datetime.fromisoformat(row[4]) if isinstance(row[4], str) else row[4],
                    is_verified=bool(row[5]),
                    is_admin=bool(row[6]),
                    role=row[7] or 'user',
                    added_by=row[8],
                    added_at=row[9] if isinstance(row[9], (datetime, type(None))) else datetime.fromisoformat(row[9]) if
                    row[9] else None
                )
                self.cache.set(user_id, user_data)
                return user_data
        except Exception as e:
            logger.error(f"Error getting user {user_id}: {e}")
        return None

    def update_user(self, user_data: UserData):
        self.cache.set(user_data.user_id, user_data)
        self._save_to_db(user_data)

    def create_or_update(self, user_id: int, first_name: str, username: Optional[str] = None) -> UserData:
        user_data = self.get_user(user_id)
        if not user_data:
            user_data = UserData(
                user_id=user_id,
                first_name=first_name,
                username=username,
                subscribed_channels=[],
                last_check=datetime.now(),
                is_verified=False,
                is_admin=False
            )
        else:
            user_data.first_name = first_name
            user_data.username = username
        self.update_user(user_data)
        return user_data

    def invalidate_user(self, user_id: int):
        self.cache.invalidate(user_id)


# ==================== ПРОВЕРКА ПОДПИСКИ ====================
class SubscriptionChecker:
    def __init__(self, bot_client):
        self.bot = bot_client
        self.required_channels = REQUIRED_CHANNELS

    async def check_subscription(self, user_id: int) -> Dict[str, bool]:
        """Проверяет подписку пользователя на все каналы"""
        results = {}
        for channel in self.required_channels:
            try:
                member = await self.bot.get_chat_member(channel, user_id)
                results[channel] = member.status in ['member', 'creator', 'administrator']
                logger.info(f"Канал {channel}: {user_id} подписан = {results[channel]}")
            except Exception as e:
                logger.error(f"Error checking subscription for {channel}: {e}")
                results[channel] = False
        return results

    # ✅ ДОБАВЬТЕ ЭТОТ МЕТОД
    async def verify_user(self, user_data: UserData, force_check: bool = True) -> Tuple[bool, Dict[str, bool]]:
        """Проверяет подписку пользователя"""

        logger.info(f"verify_user вызван для {user_data.user_id}, force_check={force_check}")

        # Всегда проверяем реально
        subscription_status = await self.check_subscription(user_data.user_id)

        # Проверяем, подписан ли на все каналы
        is_fully_subscribed = all(subscription_status.values())

        logger.info(f"Пользователь {user_data.user_id}: подписка на все каналы = {is_fully_subscribed}")
        logger.info(f"Статусы: {subscription_status}")

        # Обновляем данные
        user_data.subscribed_channels = [channel for channel, status in subscription_status.items() if status]
        user_data.last_check = datetime.now()
        user_data.is_verified = is_fully_subscribed

        # Сохраняем
        user_manager.update_user(user_data)

        return is_fully_subscribed, subscription_status

    def get_subscription_keyboard(self) -> InlineKeyboardMarkup:
        kb = InlineKeyboardBuilder()
        for channel in self.required_channels:
            clean_channel = channel.lstrip('@')
            kb.row(InlineKeyboardButton(
                text=f"📢 Подписаться на {channel}",
                url=f"https://t.me/{clean_channel}"
            ))
        kb.row(InlineKeyboardButton(
            text="✅ Проверить подписку",
            callback_data="check_subscription"
        ))
        return kb.as_markup()


class Database:
    def __init__(self):
        self.conn = None
        self._init_db()

    def _init_db(self):
        self.conn = sqlite3.connect('bot.db', check_same_thread=False, detect_types=sqlite3.PARSE_DECLTYPES)
        cursor = self.conn.cursor()
        self.init_errors_table()

        cursor.execute('''
                    CREATE TABLE IF NOT EXISTS accounts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        phone TEXT UNIQUE,
                        api_id INTEGER,
                        api_hash TEXT,
                        session_file TEXT,
                        two_fa TEXT,
                        first_name TEXT,
                        username TEXT,
                        status TEXT DEFAULT 'active',
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        proxy TEXT
                    )
                ''')

        cursor.execute('''
                    CREATE TABLE IF NOT EXISTS presets (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT,
                        content_type TEXT DEFAULT 'text',
                        message_text TEXT,
                        media_path TEXT,
                        delay_min INTEGER DEFAULT 5,
                        delay_max INTEGER DEFAULT 10,
                        duration INTEGER DEFAULT 60,
                        forward_from TEXT,
                        is_formatted BOOLEAN DEFAULT 0,
                        forwarded_data TEXT
                    )
                ''')

        cursor.execute('''
                    CREATE TABLE IF NOT EXISTS chats (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        preset_id INTEGER,
                        chat_id TEXT,
                        chat_title TEXT,
                        UNIQUE(preset_id, chat_id)
                    )
                ''')

        cursor.execute('''
                    CREATE TABLE IF NOT EXISTS history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        preset_id INTEGER,
                        account_id INTEGER,
                        start_time TIMESTAMP,
                        end_time TIMESTAMP,
                        sent INTEGER DEFAULT 0,
                        errors INTEGER DEFAULT 0,
                        total INTEGER DEFAULT 0,
                        loops INTEGER DEFAULT 0,
                        status TEXT,
                        FOREIGN KEY (preset_id) REFERENCES presets (id),
                        FOREIGN KEY (account_id) REFERENCES accounts (id)
                    )
                ''')

        cursor.execute('''
                    CREATE TABLE IF NOT EXISTS admins (
                        user_id INTEGER PRIMARY KEY,
                        name TEXT,
                        role TEXT,
                        added_by INTEGER,
                        added_at TIMESTAMP
                    )
                ''')

        cursor.execute("PRAGMA table_info(accounts)")
        existing_columns = [column[1] for column in cursor.fetchall()]

        if 'proxy' not in existing_columns:
            cursor.execute("ALTER TABLE accounts ADD COLUMN proxy TEXT")
            print("✅ Добавлена колонка proxy в таблицу accounts")

        self.conn.commit()
        logger.info("✅ База данных инициализирована")

    def init_errors_table(self):
        """Создаёт таблицу для хранения ошибок"""
        cursor = self.conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS chat_errors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                preset_id INTEGER,
                chat_id TEXT,
                chat_title TEXT,
                chat_username TEXT,
                error_text TEXT,
                error_time TIMESTAMP,
                resolved BOOLEAN DEFAULT 0,
                FOREIGN KEY (preset_id) REFERENCES presets (id)
            )
        ''')
        self.conn.commit()
        logger.info("✅ Таблица ошибок создана")

    def add_chat_error(self, preset_id, chat_id, chat_title, chat_username, error_text):
        """Добавляет ошибку чата в базу"""
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO chat_errors (preset_id, chat_id, chat_title, chat_username, error_text, error_time, resolved)
            VALUES (?, ?, ?, ?, ?, ?, 0)
        ''', (preset_id, chat_id, chat_title, chat_username, error_text, datetime.now()))
        self.conn.commit()
        return cursor.lastrowid

    def get_chat_errors(self, preset_id=None, unresolved_only=True):
        """Получает ошибки чатов"""
        cursor = self.conn.cursor()
        if preset_id:
            if unresolved_only:
                cursor.execute('''
                    SELECT id, preset_id, chat_id, chat_title, chat_username, error_text, error_time 
                    FROM chat_errors WHERE preset_id = ? AND resolved = 0 
                    ORDER BY error_time DESC
                ''', (preset_id,))
            else:
                cursor.execute('''
                    SELECT id, preset_id, chat_id, chat_title, chat_username, error_text, error_time 
                    FROM chat_errors WHERE preset_id = ? 
                    ORDER BY error_time DESC
                ''', (preset_id,))
        else:
            if unresolved_only:
                cursor.execute('''
                    SELECT id, preset_id, chat_id, chat_title, chat_username, error_text, error_time 
                    FROM chat_errors WHERE resolved = 0 
                    ORDER BY error_time DESC
                ''')
            else:
                cursor.execute('''
                    SELECT id, preset_id, chat_id, chat_title, chat_username, error_text, error_time 
                    FROM chat_errors ORDER BY error_time DESC
                ''')
        return cursor.fetchall()

    def resolve_chat_error(self, error_id):
        """Отмечает ошибку как решённую"""
        cursor = self.conn.cursor()
        cursor.execute("UPDATE chat_errors SET resolved = 1 WHERE id = ?", (error_id,))
        self.conn.commit()

    def delete_chat_errors(self, chat_id, preset_id):
        """Удаляет все ошибки для чата"""
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM chat_errors WHERE chat_id = ? AND preset_id = ?", (chat_id, preset_id))
        self.conn.commit()

    def get_chat_by_id(self, preset_id, chat_id):
        """Получает чат по ID"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, preset_id, chat_id, chat_title FROM chats WHERE preset_id = ? AND chat_id = ?",
                       (preset_id, chat_id))
        return cursor.fetchone()

    def add_account_qr(self, phone, session_file, first_name=None, username=None):
        """Добавляет аккаунт через QR (без API данных)"""
        cursor = self.conn.cursor()
        try:
            # Нормализуем номер телефона
            import re
            normalized_phone = re.sub(r'[^\d]', '', str(phone))

            logger.info(f"Добавление QR аккаунта: исходный номер={phone}, нормализованный={normalized_phone}")

            cursor.execute(
                "INSERT INTO accounts (phone, session_file, first_name, username, status) VALUES (?, ?, ?, ?, 'active')",
                (normalized_phone, session_file, first_name, username)
            )
            self.conn.commit()
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            logger.error(f"QR аккаунт {phone} уже существует")
            return None

    def cleanup_orphan_sessions(self):
        """Очищает папку sessions от файлов, не привязанных к аккаунтам в БД"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT session_file FROM accounts")
        active_sessions = {row[0] for row in cursor.fetchall()}

        # Также добавляем номера телефонов без + как возможные имена сессий
        cursor.execute("SELECT phone FROM accounts")
        active_phones = {row[0].replace('+', '') for row in cursor.fetchall()}

        deleted = 0
        kept = 0

        if os.path.exists("sessions"):
            for file in os.listdir("sessions"):
                file_path = f"sessions/{file}"
                if os.path.isfile(file_path):
                    # Проверяем, принадлежит ли файл какому-либо аккаунту
                    is_active = False

                    # Проверяем по точному совпадению
                    if file in active_sessions:
                        is_active = True

                    # Проверяем по базовому имени (без расширения)
                    base_name = file.replace('.session', '').replace('.journal', '').replace('.lock', '')
                    if base_name in active_phones:
                        is_active = True

                    # Проверяем, начинается ли с активного имени
                    for active_phone in active_phones:
                        if file.startswith(active_phone):
                            is_active = True
                            break

                    if is_active:
                        kept += 1
                    else:
                        try:
                            os.remove(file_path)
                            deleted += 1
                            logger.info(f"🗑 Удалена orphan сессия: {file}")
                        except Exception as e:
                            logger.error(f"Ошибка при удалении {file}: {e}")

        return deleted, kept

    def migrate_database(self):
        cursor = self.conn.cursor()
        cursor.execute("PRAGMA table_info(presets)")
        columns = [col[1] for col in cursor.fetchall()]

        # Существующие поля
        if 'content_type' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN content_type TEXT DEFAULT 'text'")
        if 'media_path' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN media_path TEXT")
        if 'forward_from' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN forward_from TEXT")
        if 'is_formatted' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN is_formatted BOOLEAN DEFAULT 0")
        if 'forwarded_data' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN forwarded_data TEXT")
        if 'delay_min' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN delay_min INTEGER DEFAULT 5")
        if 'delay_max' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN delay_max INTEGER DEFAULT 10")
        if 'delay_between_cycles' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN delay_between_cycles INTEGER DEFAULT 0")

        # НОВЫЕ ПОЛЯ для расширенных настроек рассылки
        if 'send_mode' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN send_mode TEXT DEFAULT 'sequential'")
            # sequential - последовательно (чат за чатом)
            # parallel - параллельно (несколько чатов сразу)

        if 'parallel_chats' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN parallel_chats INTEGER DEFAULT 1")
            # Количество чатов для параллельной отправки (для одного аккаунта)

        if 'round_robin_mode' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN round_robin_mode INTEGER DEFAULT 0")
            # 0 - выключена, 1 - включена (аккаунты работают по кругу)

        if 'chunk_size' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN chunk_size INTEGER DEFAULT 1")
            # Количество чатов в блоке перед задержкой

        if 'chunk_delay' not in columns:
            cursor.execute("ALTER TABLE presets ADD COLUMN chunk_delay INTEGER DEFAULT 0")
            # Задержка после блока чатов (в секундах)

        # Обновление таблицы history (если нужно)
        cursor.execute("PRAGMA table_info(history)")
        history_columns = [col[1] for col in cursor.fetchall()]
        if 'loops' not in history_columns:
            cursor.execute("ALTER TABLE history ADD COLUMN loops INTEGER DEFAULT 0")

        self.conn.commit()
        logger.info("✅ База данных обновлена (добавлены новые поля для рассылки)")

    def update_preset_send_mode(self, preset_id, send_mode):
        """Обновить режим отправки (sequential/parallel)"""
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET send_mode = ? WHERE id = ?", (send_mode, preset_id))
        self.conn.commit()

    def update_preset_parallel_chats(self, preset_id, parallel_chats):
        """Обновить количество параллельных чатов"""
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET parallel_chats = ? WHERE id = ?", (parallel_chats, preset_id))
        self.conn.commit()

    def update_preset_round_robin(self, preset_id, enabled):
        """Включить/выключить круговую рассылку"""
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET round_robin_mode = ? WHERE id = ?", (1 if enabled else 0, preset_id))
        self.conn.commit()

    def get_preset_round_robin(self, preset_id):
        """Получить статус круговой рассылки"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT round_robin_mode FROM presets WHERE id = ?", (preset_id,))
        result = cursor.fetchone()
        return result[0] == 1 if result else False

    def update_preset_chunk_settings(self, preset_id, chunk_size, chunk_delay):
        """Обновить настройки блочной отправки"""
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET chunk_size = ?, chunk_delay = ? WHERE id = ?",
                       (chunk_size, chunk_delay, preset_id))
        self.conn.commit()

    def get_preset_advanced_settings(self, preset_id):
        """Получить все расширенные настройки пресета"""
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT send_mode, parallel_chats, round_robin_mode, chunk_size, chunk_delay 
            FROM presets WHERE id = ?
        """, (preset_id,))
        result = cursor.fetchone()
        if result:
            return {
                'send_mode': result[0] or 'sequential',
                'parallel_chats': result[1] or 1,
                'round_robin_mode': result[2] or 0,
                'chunk_size': result[3] or 1,
                'chunk_delay': result[4] or 0
            }
        return {
            'send_mode': 'sequential',
            'parallel_chats': 1,
            'round_robin_mode': 0,
            'chunk_size': 1,
            'chunk_delay': 0
        }

    def add_account(self, phone, api_id, api_hash, session_file, two_fa=None):
        cursor = self.conn.cursor()
        try:
            # Нормализуем номер телефона (удаляем плюс и другие символы)
            import re
            normalized_phone = re.sub(r'[^\d]', '', str(phone))

            logger.info(f"Добавление аккаунта: исходный номер={phone}, нормализованный={normalized_phone}")

            # Проверяем, что api_id и api_hash не None
            if api_id is None or api_hash is None:
                logger.error(f"❌ Попытка добавить аккаунт {phone} с api_id=None или api_hash=None!")
                return None

            # Приводим к правильным типам
            api_id = int(api_id)
            api_hash = str(api_hash)

            cursor.execute(
                "INSERT INTO accounts (phone, api_id, api_hash, session_file, two_fa, status) VALUES (?, ?, ?, ?, ?, 'active')",
                (normalized_phone, api_id, api_hash, session_file, two_fa)
            )
            self.conn.commit()
            account_id = cursor.lastrowid

            logger.info(f"✅ API аккаунт {normalized_phone} сохранен с ID={account_id}")
            return account_id

        except sqlite3.IntegrityError:
            logger.error(f"Аккаунт {phone} уже существует")
            return None
        except Exception as e:
            logger.error(f"Ошибка при добавлении аккаунта {phone}: {e}")
            return None

    def get_accounts(self):
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, phone, api_id, api_hash, session_file, two_fa, proxy FROM accounts ORDER BY id DESC")
        return cursor.fetchall()

    def get_account(self, account_id):
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, phone, api_id, api_hash, session_file, two_fa, proxy FROM accounts WHERE id = ?",
                       (account_id,))
        return cursor.fetchone()


    def update_preset_parallel_accounts_delay(self, preset_id, delay):
        """Обновить задержку между параллельными аккаунтами"""
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET parallel_accounts_delay = ? WHERE id = ?", (delay, preset_id))
        self.conn.commit()

    def get_preset_parallel_accounts_delay(self, preset_id):
        """Получить задержку между параллельными аккаунтами"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT parallel_accounts_delay FROM presets WHERE id = ?", (preset_id,))
        result = cursor.fetchone()
        return result[0] if result else 0

    def get_account_by_phone(self, phone):
        cursor = self.conn.cursor()
        # Нормализуем номер для поиска
        import re
        normalized_phone = re.sub(r'[^\d]', '', str(phone))
        cursor.execute("SELECT id FROM accounts WHERE phone = ?", (normalized_phone,))
        return cursor.fetchone()

    def delete_account(self, account_id):
        """Удаляет аккаунт и все связанные файлы сессий"""
        cursor = self.conn.cursor()

        # Получаем информацию об аккаунте
        cursor.execute("SELECT phone, session_file FROM accounts WHERE id = ?", (account_id,))
        result = cursor.fetchone()

        if result:
            phone, session_file = result

            # Удаляем основной файл сессии
            if session_file:
                self._delete_session_files(session_file)

            # Также удаляем файлы по номеру телефона (на случай если имя сессии отличается)
            if phone:
                phone_clean = phone.replace('+', '')
                self._delete_session_files(phone_clean)

        # Удаляем аккаунт из базы данных
        cursor.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        self.conn.commit()

        logger.info(f"✅ Аккаунт {account_id} удален из базы данных")

    def _delete_session_files(self, basename):
        """Удаляет все файлы сессии, связанные с базовым именем"""
        if not basename:
            return

        # Убираем .session если есть
        clean_basename = basename.replace('.session', '')

        # Возможные расширения файлов сессии
        extensions = ['.session', '.session-journal', '.session.lock', '.sqlite', '.sqlite-journal', '.sqlite-wal',
                      '.sqlite-shm']

        deleted = 0
        for ext in extensions:
            file_path = f"sessions/{clean_basename}{ext}"
            try:
                if os.path.exists(file_path):
                    os.remove(file_path)
                    deleted += 1
                    logger.info(f"🗑 Удален файл сессии: {file_path}")
            except Exception as e:
                logger.error(f"Ошибка при удалении {file_path}: {e}")

        # Также ищем любые файлы, начинающиеся с этого имени
        try:
            if os.path.exists("sessions"):
                for file in os.listdir("sessions"):
                    if file.startswith(clean_basename):
                        file_path = f"sessions/{file}"
                        if os.path.isfile(file_path) and file_path not in [f"sessions/{clean_basename}{ext}" for ext in
                                                                           extensions]:
                            try:
                                os.remove(file_path)
                                deleted += 1
                                logger.info(f"🗑 Удален дополнительный файл: {file_path}")
                            except Exception as e:
                                logger.error(f"Ошибка при удалении {file_path}: {e}")
        except Exception as e:
            logger.error(f"Ошибка при поиске файлов: {e}")

        if deleted > 0:
            logger.info(f"🗑 Удалено {deleted} файлов для {clean_basename}")

    def add_preset(self, name, content_type='text', message_text=None, media_path=None, delay_min=5, delay_max=10,
                   duration=60, forward_from=None, is_formatted=False, forwarded_data=None, delay_between_cycles=0):
        cursor = self.conn.cursor()
        cursor.execute(
            "INSERT INTO presets (name, content_type, message_text, media_path, delay_min, delay_max, duration, forward_from, is_formatted, forwarded_data, delay_between_cycles) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (name, content_type, message_text, media_path, delay_min, delay_max, duration, forward_from, is_formatted,
             forwarded_data, delay_between_cycles)
        )
        self.conn.commit()
        return cursor.lastrowid

    def get_preset(self, preset_id):
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT id, name, content_type, message_text, media_path, 
                   delay_min, delay_max, duration, forward_from, is_formatted, 
                   forwarded_data, delay_between_cycles, send_mode, parallel_chats, 
                   round_robin_mode, chunk_size, chunk_delay 
            FROM presets WHERE id = ?
        """, (preset_id,))
        return cursor.fetchone()

    def get_presets(self):
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT id, name, content_type, message_text, media_path, 
                   delay_min, delay_max, duration, forward_from, is_formatted, 
                   forwarded_data, delay_between_cycles, send_mode, parallel_chats, 
                   round_robin_mode, chunk_size, chunk_delay 
            FROM presets ORDER BY id DESC
        """)
        return cursor.fetchall()

    def update_preset_name(self, preset_id, name):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET name = ? WHERE id = ?", (name, preset_id))
        self.conn.commit()

    def update_preset_text(self, preset_id, new_text):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET message_text = ? WHERE id = ?", (new_text, preset_id))
        self.conn.commit()

    def update_preset_media(self, preset_id, media_path):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET media_path = ? WHERE id = ?", (media_path, preset_id))
        self.conn.commit()

    def update_preset_cycle_delay(self, preset_id, delay_between_cycles):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET delay_between_cycles = ? WHERE id = ?", (delay_between_cycles, preset_id))
        self.conn.commit()

    def update_preset_delays(self, preset_id, delay_min, delay_max):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET delay_min = ?, delay_max = ? WHERE id = ?",
                       (delay_min, delay_max, preset_id))
        self.conn.commit()

    def update_preset_duration(self, preset_id, new_duration):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET duration = ? WHERE id = ?", (new_duration, preset_id))
        self.conn.commit()

    def update_preset_forwarded_data(self, preset_id, forwarded_data):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET forwarded_data = ? WHERE id = ?", (forwarded_data, preset_id))
        self.conn.commit()

    def update_preset_content_type(self, preset_id, content_type):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET content_type = ? WHERE id = ?", (content_type, preset_id))
        self.conn.commit()

    def update_preset_forward_from(self, preset_id, forward_from):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE presets SET forward_from = ? WHERE id = ?", (forward_from, preset_id))
        self.conn.commit()

    def delete_preset(self, preset_id):
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM presets WHERE id = ?", (preset_id,))
        self.conn.commit()

    def add_chat(self, preset_id, chat_id, chat_title):
        cursor = self.conn.cursor()
        try:
            cursor.execute("SELECT id FROM chats WHERE preset_id = ? AND chat_id = ?", (preset_id, chat_id))
            if cursor.fetchone():
                return False
            cursor.execute("INSERT INTO chats (preset_id, chat_id, chat_title) VALUES (?, ?, ?)",
                           (preset_id, chat_id, chat_title))
            self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error adding chat: {e}")
            return False

    def get_chats(self, preset_id):
        cursor = self.conn.cursor()
        cursor.execute("SELECT id, preset_id, chat_id, chat_title FROM chats WHERE preset_id = ?", (preset_id,))
        return cursor.fetchall()

    def chat_exists(self, preset_id, chat_id):
        cursor = self.conn.cursor()
        cursor.execute("SELECT id FROM chats WHERE preset_id = ? AND chat_id = ?", (preset_id, chat_id))
        return cursor.fetchone() is not None

    def delete_chat(self, chat_id):
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        self.conn.commit()

    def clear_chats(self, preset_id):
        cursor = self.conn.cursor()
        cursor.execute("DELETE FROM chats WHERE preset_id = ?", (preset_id,))
        self.conn.commit()

    def add_history(self, preset_id, account_id, total):
        cursor = self.conn.cursor()
        cursor.execute(
            "INSERT INTO history (preset_id, account_id, start_time, total, status, loops) VALUES (?, ?, ?, ?, 'running', 0)",
            (preset_id, account_id, datetime.now(), total))
        self.conn.commit()
        return cursor.lastrowid

    def update_history(self, history_id, sent, errors, loops=0, status='completed'):
        cursor = self.conn.cursor()
        cursor.execute("UPDATE history SET sent = ?, errors = ?, loops = ?, end_time = ?, status = ? WHERE id = ?",
                       (sent, errors, loops, datetime.now(), status, history_id))
        self.conn.commit()


db = Database()
db.migrate_database()
access_manager = AccessManager()


# ==================== TELEGRAM CLIENT MANAGER ====================
class ClientManager:
    def __init__(self):
        self.clients = {}
        self.pending_qr_logins = {}  # Для хранения QR-сессий
        self.pending_2fa = {}  # Для хранения сессий, ожидающих 2FA
        self.permanent_monitors = {}  # ДОБАВЬТЕ ЭТУ СТРОКУ

    def _normalize_phone(self, phone):
        """Нормализует номер телефона (удаляет +, пробелы, скобки, дефисы)"""
        if not phone:
            return ""
        import re
        return re.sub(r'[^\d]', '', str(phone))

    async def get_client(self, phone, api_id=None, api_hash=None, session_file=None, two_fa=None, proxy_string=None):
        """Получает клиент для аккаунта с поддержкой прокси"""
        # Нормализуем телефон
        phone = self._normalize_phone(phone)

        # Проверяем, есть ли клиент в кэше и активен ли он
        if phone in self.clients:
            client = self.clients[phone]
            try:
                # Проверяем, подключен ли клиент
                if not client.is_connected():
                    logger.info(f"🔄 Клиент {phone} отключен, переподключаем...")
                    await client.connect()

                # Проверяем, авторизован ли клиент
                if await client.is_user_authorized():
                    logger.info(f"✅ Использую кэшированный клиент для {phone}")
                    return client
                else:
                    # Клиент в кэше, но не авторизован - удаляем из кэша
                    logger.warning(f"⚠️ Кэшированный клиент {phone} не авторизован, удаляем из кэша")
                    await client.disconnect()
                    del self.clients[phone]
            except Exception as e:
                logger.error(f"Ошибка при проверке кэшированного клиента {phone}: {e}")
                try:
                    await client.disconnect()
                except:
                    pass
                del self.clients[phone]

        try:
            session_path = f"sessions/{session_file}"
            os.makedirs("sessions", exist_ok=True)

            # ОПРЕДЕЛЯЕМ ТИП АККАУНТА
            is_qr_account = (api_id is None or api_hash is None)

            if is_qr_account:
                # QR-аккаунт: используем стандартные API данные
                api_id = 2040
                api_hash = "b18441a1ff607e10a989891a5462e627"
                logger.info(f"📷 QR аккаунт {phone}: использую стандартные API данные")
            else:
                # API-аккаунт: используем пользовательские данные
                logger.info(f"🔑 API аккаунт {phone}: использую пользовательские API данные (ID: {api_id})")

            # ПАРСИМ ПРОКСИ
            proxy_dict = None
            if proxy_string:
                proxy_dict = ProxyManager.parse_proxy_string(proxy_string)
                if proxy_dict:
                    logger.info(
                        f"🔐 Аккаунт {phone} использует прокси: {proxy_dict.get('addr')}:{proxy_dict.get('port')}")
                else:
                    logger.warning(f"⚠️ Неверный формат прокси для {phone}: {proxy_string[:50]}...")

            # СОЗДАЕМ КЛИЕНТ С ПРОКСИ ИЛИ БЕЗ НЕГО
            if proxy_dict:
                from telethon.network.connection.tcpabridged import ConnectionTcpAbridged
                client = TelegramClient(
                    session_path,
                    api_id,
                    api_hash,
                    connection=ConnectionTcpAbridged,
                    proxy=proxy_dict
                )
            else:
                client = TelegramClient(session_path, api_id, api_hash)

            await client.connect()

            # Проверяем авторизацию
            if not await client.is_user_authorized():
                if two_fa:
                    # Пробуем войти с 2FA
                    try:
                        await client.sign_in(phone=phone, password=two_fa)
                        logger.info(f"✅ Аккаунт {phone} авторизован с 2FA")
                    except Exception as e:
                        logger.error(f"❌ Ошибка авторизации 2FA для {phone}: {e}")
                        await client.disconnect()
                        return None
                elif not is_qr_account:
                    # API-аккаунт не авторизован - пробуем переавторизоваться
                    logger.warning(f"⚠️ API аккаунт {phone} не авторизован. Требуется повторная авторизация")

                    # Отправляем уведомление админу
                    try:
                        await bot.send_message(
                            OWNER_ID,
                            f"⚠️ **API аккаунт требует переавторизации!**\n\n"
                            f"📱 Аккаунт: {phone}\n"
                            f"❌ Сессия устарела\n\n"
                            f"🗑 Аккаунт будет удален. Добавьте его заново."
                        )
                    except Exception as e:
                        logger.error(f"Ошибка отправки уведомления: {e}")

                    await client.disconnect()
                    return None
                else:
                    # QR аккаунт не авторизован
                    logger.error(f"❌ QR аккаунт {phone} не авторизован. Сессия: {session_file}")

                    # Удаляем недействительный QR аккаунт
                    try:
                        await bot.send_message(
                            OWNER_ID,
                            f"⚠️ **QR аккаунт недействителен!**\n\n"
                            f"📱 Аккаунт: {phone}\n"
                            f"❌ Сессия повреждена\n\n"
                            f"🗑 Аккаунт будет удален."
                        )
                    except Exception as e:
                        logger.error(f"Ошибка отправки уведомления: {e}")

                    await client.disconnect()
                    return None

            # Сохраняем клиент в кэш
            self.clients[phone] = client
            logger.info(f"✅ Клиент для {phone} успешно создан и сохранен в кэш")
            return client

        except Exception as e:
            logger.error(f"Error creating client for {phone}: {e}")
            return None

    async def delete_chat_from_telegram(self, account_id: int, chat_id: str):
        """Удаляет чат из аккаунта Telegram (выход из чата)"""
        account = db.get_account(account_id)
        if not account:
            return False, "Аккаунт не найден"

        proxy_string = account[6] if len(account) > 6 else None

        client = await self.get_client(
            account[1], account[2], account[3], account[4],
            account[5] if len(account) > 5 else None,
            proxy_string
        )

        if not client:
            return False, "Не удалось подключиться"

        try:
            # Получаем entity чата
            entity = None
            try:
                entity = await client.get_entity(int(chat_id))
            except:
                try:
                    entity = await client.get_entity(str(chat_id))
                except:
                    try:
                        entity = await client.get_entity(chat_id)
                    except Exception as e:
                        return False, f"Не найден чат: {e}"

            # Выходим из чата (удаляем диалог)
            await client.delete_dialog(entity)

            logger.info(f"✅ Аккаунт {account[1]} вышел из чата {chat_id}")
            return True, "Чат удалён из аккаунта"

        except Exception as e:
            logger.error(f"Ошибка при выходе из чата {chat_id}: {e}")
            return False, str(e)

    async def monitor_chat_after_send(self, client, chat_id: str, account_phone: str, account_username: str,
                                      timeout: int = 30):
        """Мониторит чат в течение timeout секунд после отправки сообщения"""
        try:
            entity = await client.get_entity(int(chat_id) if chat_id.lstrip('-').isdigit() else chat_id)
            start_time = time.time()

            logger.info(f"🔍 Аккаунт {account_phone}: начинаю мониторинг чата {chat_id} на {timeout} сек")
            logger.info(f"🔍 Аккаунт {account_phone}: мой username = @{account_username}")

            # СНАЧАЛА ПРОВЕРЯЕМ ПОСЛЕДНИЕ СООБЩЕНИЯ
            logger.info(f"🔍 Аккаунт {account_phone}: проверяю последние сообщения в чате...")
            recent_messages = await client.get_messages(entity, limit=5)

            for message in recent_messages:
                if message.out:
                    continue

                has_buttons = message.reply_markup is not None
                if not has_buttons:
                    continue

                # Проверяем упоминание
                is_mentioned = False

                if message.mentioned:
                    is_mentioned = True
                    logger.info(f"   ✅ Упоминание через mentioned!")

                if not is_mentioned and message.text and account_username:
                    username_clean = account_username.lstrip('@')
                    if f"@{username_clean}" in message.text:
                        is_mentioned = True
                        logger.info(f"   ✅ Упоминание через @{username_clean} в тексте!")

                if is_mentioned:
                    logger.info(f"🎯🎯🎯 Аккаунт {account_phone}: НАЙДЕНО СООБЩЕНИЕ С УПОМИНАНИЕМ ПРИ СТАРТЕ!")
                    logger.info(f"📝 Текст: {message.text[:200] if message.text else 'Нет текста'}")

                    # ✅ ЗДЕСЬ - передаем chat_id (строку) напрямую
                    success, results = await self.click_all_inline_buttons_in_message(
                        client, chat_id, message.id, account_phone
                    )

                    if success:
                        logger.info(f"✅ Аккаунт {account_phone}: нажаты кнопки: {results}")
                    else:
                        logger.warning(f"⚠️ Аккаунт {account_phone}: не удалось нажать кнопки: {results}")
                    return True

            # Затем продолжаем мониторинг
            while time.time() - start_time < timeout:
                messages = await client.get_messages(entity, limit=10)

                for message in messages:
                    if message.date.timestamp() < start_time:
                        continue

                    if message.out:
                        continue

                    has_buttons = message.reply_markup is not None
                    if not has_buttons:
                        continue

                    is_mentioned = False

                    if message.mentioned:
                        is_mentioned = True

                    if not is_mentioned and message.text and account_username:
                        username_clean = account_username.lstrip('@')
                        if f"@{username_clean}" in message.text:
                            is_mentioned = True

                    if is_mentioned:
                        logger.info(f"🎯🎯🎯 Аккаунт {account_phone}: НАЙДЕНО СООБЩЕНИЕ С УПОМИНАНИЕМ!")

                        # ✅ И ЗДЕСЬ ТОЖЕ - передаем chat_id (строку) напрямую
                        success, results = await self.click_all_inline_buttons_in_message(
                            client, chat_id, message.id, account_phone
                        )

                        if success:
                            logger.info(f"✅ Аккаунт {account_phone}: нажаты кнопки: {results}")
                        else:
                            logger.warning(f"⚠️ Аккаунт {account_phone}: не удалось нажать кнопки: {results}")
                        return True

                await asyncio.sleep(2)

            logger.info(f"⏰ Аккаунт {account_phone}: мониторинг чата {chat_id} завершен (таймаут)")
            return False

        except Exception as e:
            logger.error(f"Ошибка мониторинга чата {chat_id}: {e}")
            return False

    async def check_and_click_buttons_in_chat(self, account_id: int, chat_id: str):
        """Принудительно проверяет чат и нажимает кнопки (для отладки)"""
        try:
            account = db.get_account(account_id)
            if not account:
                return False, "Аккаунт не найден"

            client = await self.get_client(
                account[1], account[2], account[3], account[4],
                account[5] if len(account) > 5 else None
            )

            if not client:
                return False, "Не удалось подключиться"

            entity = await client.get_entity(int(chat_id) if chat_id.lstrip('-').isdigit() else chat_id)

            # Получаем последние 10 сообщений
            messages = await client.get_messages(entity, limit=10)

            for message in messages:
                if message.reply_markup:
                    logger.info(f"Найдены кнопки в сообщении: {message.id}")
                    logger.info(f"Текст: {message.text[:100] if message.text else 'Нет текста'}")

                    # Нажимаем все кнопки
                    success, results = await self.click_all_inline_buttons_in_message(
                        client, chat_id, message.id, account[1]
                    )

                    if success:
                        return True, f"Нажаты кнопки: {results}"

            return False, "Кнопки не найдены"

        except Exception as e:
            logger.error(f"Ошибка: {e}")
            return False, str(e)

    async def send_message(self, client, chat_id, preset, account_phone: str = None, proxy_string: str = None):
        entity = None
        chat_username = None
        chat_title = None

        try:
            # Получаем entity чата
            try:
                entity = await client.get_entity(int(chat_id))
            except:
                try:
                    entity = await client.get_entity(str(chat_id))
                except:
                    try:
                        entity = await client.get_entity(chat_id)
                    except Exception as e:
                        # Сохраняем ошибку если не нашли entity
                        preset_id = preset[0]
                        db.add_chat_error(preset_id, str(chat_id), str(chat_id), str(chat_id),
                                          f"Cannot find entity: {chat_id}")
                        return False, f"Cannot find entity {chat_id}"

            # Получаем username и название чата для записи ошибки
            try:
                if hasattr(entity, 'username') and entity.username:
                    chat_username = f"@{entity.username}"
                elif hasattr(entity, 'title'):
                    chat_username = entity.title
                else:
                    chat_username = str(chat_id)

                if hasattr(entity, 'title'):
                    chat_title = entity.title
                else:
                    chat_title = str(chat_id)
            except:
                chat_username = str(chat_id)
                chat_title = str(chat_id)

            # ========== ПРОВЕРКА IP ЧЕРЕЗ ПРОКСИ ==========
            if proxy_string and AIOHTTP_AVAILABLE and aiohttp and ProxyConnector:
                try:
                    proxy_dict = ProxyManager.parse_proxy_string(proxy_string)
                    if proxy_dict:
                        # Определяем тип прокси
                        proxy_type_map = {socks.SOCKS5: 'socks5://', socks.SOCKS4: 'socks4://', socks.HTTP: 'http://'}
                        proxy_type_str = proxy_type_map.get(proxy_dict.get('proxy_type'), 'socks5://')

                        # Формируем URL прокси
                        if proxy_dict.get('username') and proxy_dict.get('password'):
                            proxy_url = f"{proxy_type_str}{proxy_dict['username']}:{proxy_dict['password']}@{proxy_dict['addr']}:{proxy_dict['port']}"
                        else:
                            proxy_url = f"{proxy_type_str}{proxy_dict['addr']}:{proxy_dict['port']}"

                        # Подключаемся через прокси и получаем IP
                        connector = ProxyConnector.from_url(proxy_url)
                        async with aiohttp.ClientSession(connector=connector) as session:
                            async with session.get('https://api.ipify.org', timeout=5) as resp:
                                if resp.status == 200:
                                    real_ip = await resp.text()
                                    logger.info(f"🔐 Аккаунт {account_phone} → РАССЫЛКА ИДЕТ С IP: {real_ip}")
                                else:
                                    logger.warning(f"⚠️ Не удалось получить IP: статус {resp.status}")
                except Exception as e:
                    logger.warning(f"⚠️ Не удалось определить IP для {account_phone}: {e}")
            elif proxy_string and not AIOHTTP_AVAILABLE:
                logger.warning(f"❌ Аккаунт {account_phone}: aiohttp-socks не установлен, IP прокси не определен")
            else:
                logger.info(f"🌐 Аккаунт {account_phone} → РАССЫЛКА БЕЗ ПРОКСИ")
            # ========== КОНЕЦ ПРОВЕРКИ IP ==========

            content_type = preset[2]
            forwarded_data = preset[10] if len(preset) > 10 else None

            # Обработка пересланного сообщения
            if content_type == 'forwarded' and forwarded_data:
                try:
                    data = json.loads(forwarded_data)
                    if data.get('has_media') and data.get('media_path') and os.path.exists(data['media_path']):
                        await client.send_file(
                            entity,
                            data['media_path'],
                            caption=data.get('text', ''),
                            parse_mode='html'
                        )
                    else:
                        await client.send_message(
                            entity,
                            data.get('text', ''),
                            parse_mode='html'
                        )
                    return True, None
                except FloodWaitError as e:
                    logger.warning(f"⚠️ FloodWaitError для аккаунта {account_phone}: {e.seconds} секунд")
                    return False, f"FloodWaitError: wait {e.seconds}"
                except Exception as e:
                    error_str = str(e)
                    if "A wait of" in error_str and "seconds is required" in error_str:
                        match = re.search(r'wait of (\d+) seconds', error_str)
                        if match:
                            return False, f"FloodWaitError: wait {match.group(1)}"

                    # Записываем ошибку в базу
                    preset_id = preset[0]
                    db.add_chat_error(preset_id, str(chat_id), chat_title, chat_username, error_str)
                    return False, f"Ошибка отправки: {e}"

            message_text = preset[3] if preset[3] else ""
            media_path = preset[4]

            try:
                # ОБЫЧНЫЙ ТЕКСТ
                if content_type == 'text':
                    await client.send_message(entity, message_text, parse_mode='html')
                    return True, None

                # Фото, видео, документ
                elif content_type in ['photo', 'video', 'document']:
                    if media_path and os.path.exists(media_path):
                        await client.send_file(entity, media_path, caption=message_text, parse_mode='html')
                        return True, None
                    else:
                        error_str = "Файл не найден"
                        # Записываем ошибку в базу
                        preset_id = preset[0]
                        db.add_chat_error(preset_id, str(chat_id), chat_title, chat_username, error_str)
                        return False, error_str

                # Пересылка из чата
                elif content_type == 'forward':
                    if preset[8]:
                        try:
                            source_entity = await client.get_entity(preset[8])
                            messages = await client.get_messages(source_entity, limit=1)
                            if messages:
                                await client.forward_messages(entity, messages)
                                return True, None
                            else:
                                error_str = "Нет сообщений для пересылки"
                                preset_id = preset[0]
                                db.add_chat_error(preset_id, str(chat_id), chat_title, chat_username, error_str)
                                return False, error_str
                        except Exception as e:
                            error_str = str(e)
                            if "A wait of" in error_str and "seconds is required" in error_str:
                                match = re.search(r'wait of (\d+) seconds', error_str)
                                if match:
                                    return False, f"FloodWaitError: wait {match.group(1)}"

                            # Записываем ошибку в базу
                            preset_id = preset[0]
                            db.add_chat_error(preset_id, str(chat_id), chat_title, chat_username, error_str)
                            return False, f"Ошибка пересылки: {e}"
                    else:
                        error_str = "Не указан источник пересылки"
                        preset_id = preset[0]
                        db.add_chat_error(preset_id, str(chat_id), chat_title, chat_username, error_str)
                        return False, error_str
                else:
                    error_str = f"Неизвестный тип контента: {content_type}"
                    preset_id = preset[0]
                    db.add_chat_error(preset_id, str(chat_id), chat_title, chat_username, error_str)
                    return False, error_str

            except FloodWaitError as e:
                return False, f"FloodWaitError: wait {e.seconds}"

        except Exception as e:
            error_str = str(e)

            # Записываем ошибку в базу
            preset_id = preset[0]
            db.add_chat_error(preset_id, str(chat_id), chat_title or str(chat_id), chat_username or str(chat_id),
                              error_str)

            if "A wait of" in error_str and "seconds is required" in error_str:
                match = re.search(r'wait of (\d+) seconds', error_str)
                if match:
                    return False, f"FloodWaitError: wait {match.group(1)}"
            return False, error_str

    async def check_mention_in_message(self, client, message, account_username: str) -> bool:
        """Проверяет, есть ли в сообщении упоминание аккаунта"""
        try:
            # Проверяем через @username
            if message.mentioned:
                logger.info(f"Аккаунт был упомянут через mentioned")
                return True

            # Проверяем текст сообщения на @username
            if message.text and account_username:
                username_clean = account_username.lstrip('@')
                if f"@{username_clean}" in message.text:
                    logger.info(f"Аккаунт @{username_clean} найден в тексте сообщения")
                    return True

            # Проверяем reply
            if message.is_reply:
                reply_to = await message.get_reply_message()
                if reply_to and reply_to.from_id and reply_to.from_id.user_id == client.get_me().id:
                    logger.info(f"Аккаунт получил reply на своё сообщение")
                    return True

            # Проверяем entities (mention entities)
            if message.entities:
                from telethon.tl.types import MessageEntityMentionName, MessageEntityMention
                for entity in message.entities:
                    if isinstance(entity, (MessageEntityMentionName, MessageEntityMention)):
                        if hasattr(entity, 'user_id') and entity.user_id == client.get_me().id:
                            logger.info(f"Аккаунт найден в entities")
                            return True
                        elif message.text:
                            mention_text = message.text[entity.offset:entity.offset + entity.length]
                            if mention_text == f"@{account_username.lstrip('@')}" or mention_text == account_username:
                                logger.info(f"Аккаунт @{account_username} найден как mention entity")
                                return True

            return False

        except Exception as e:
            logger.error(f"Ошибка проверки упоминания: {e}")
            return False

    async def click_all_inline_buttons_in_message(self, client, chat_id, message_id: int, account_phone: str) -> Tuple[
        bool, List[str]]:
        """Нажимает на ВСЕ инлайн кнопки в сообщении (только callback кнопки, не URL)"""
        try:
            # Получение entity
            entity = None
            try:
                entity = await client.get_entity(int(chat_id))
            except:
                try:
                    entity = await client.get_entity(str(chat_id))
                except:
                    try:
                        entity = await client.get_entity(chat_id)
                    except Exception as e:
                        logger.error(f"Не удалось получить entity для {chat_id}: {e}")
                        return False, [f"Cannot find entity: {chat_id}"]

            message = await client.get_messages(entity, ids=message_id)

            if not message or not message.reply_markup:
                return False, ["Нет кнопок в сообщении"]

            pressed_buttons = []
            errors = []

            # Перебираем все кнопки
            for row in message.reply_markup.rows:
                for button in row.buttons:
                    # Проверяем, что это callback кнопка
                    if hasattr(button, 'callback_data') and button.callback_data:
                        try:
                            logger.info(f"Аккаунт {account_phone}: нажимаю callback кнопку '{button.text}'")

                            await client(functions.messages.GetBotCallbackAnswerRequest(
                                peer=entity,
                                msg_id=message_id,
                                data=button.callback_data
                            ))

                            pressed_buttons.append(f"✅ {button.text}")
                            logger.info(f"Аккаунт {account_phone}: успешно нажал кнопку '{button.text}'")
                            await asyncio.sleep(0.5)

                        except Exception as e:
                            error_msg = str(e)
                            logger.error(f"Аккаунт {account_phone}: ошибка при нажатии '{button.text}': {error_msg}")
                            errors.append(f"❌ {button.text}: {error_msg[:50]}")

                    elif hasattr(button, 'url') and button.url:
                        logger.info(f"Аккаунт {account_phone}: обрабатываю URL кнопку '{button.text}': {button.url}")

                        # ✅ ОБРАБОТКА ПРИГЛАСИТЕЛЬНЫХ ССЫЛОК (invite links)
                        # Примеры:
                        # https://t.me/+2l5ibZyYu-1mNjIy
                        # https://t.me/joinchat/ABCDEFG
                        invite_match = re.search(r't\.me/(\+[a-zA-Z0-9_-]+)', button.url)
                        if not invite_match:
                            invite_match = re.search(r't\.me/joinchat/([a-zA-Z0-9_-]+)', button.url)

                        if invite_match:
                            invite_hash = invite_match.group(1)
                            # Убираем знак + если он есть (Telethon не любит + в начале)
                            if invite_hash.startswith('+'):
                                invite_hash = invite_hash[1:]  # Убираем +

                            logger.info(
                                f"Аккаунт {account_phone}: обнаружена пригласительная ссылка, хэш: {invite_hash}")

                            try:
                                # Вступаем по пригласительной ссылке
                                await client(functions.messages.ImportChatInviteRequest(invite_hash))
                                pressed_buttons.append(f"✅ Вступил по ссылке")
                                logger.info(f"Аккаунт {account_phone}: успешно вступил по пригласительной ссылке")
                                await asyncio.sleep(1)
                            except Exception as e:
                                error_msg = str(e)
                                if "already a participant" in error_msg.lower() or "USER_ALREADY_PARTICIPANT" in error_msg:
                                    pressed_buttons.append(f"✅ Уже участник")
                                    logger.info(f"Аккаунт {account_phone}: уже участник")
                                else:
                                    errors.append(f"❌ Не удалось вступить: {error_msg[:50]}")
                                    logger.error(f"Аккаунт {account_phone}: ошибка при вступлении: {error_msg}")
                            continue

                        # Обычная ссылка на канал: https://t.me/username
                        match = re.search(r't\.me/([a-zA-Z0-9_]+)', button.url)
                        if match and not match.group(1).startswith('+'):
                            channel_username = match.group(1)
                            logger.info(f"Аккаунт {account_phone}: пытаюсь подписаться на {channel_username}")

                            try:
                                channel_entity = await client.get_entity(channel_username)

                                try:
                                    await client(functions.channels.JoinChannelRequest(channel_entity))
                                except AttributeError:
                                    try:
                                        await client.join_channel(channel_entity)
                                    except AttributeError:
                                        try:
                                            await client.join_chat(channel_entity)
                                        except:
                                            await client(functions.messages.ImportChatInviteRequest(channel_username))

                                pressed_buttons.append(f"✅ Подписался на {channel_username}")
                                logger.info(f"Аккаунт {account_phone}: подписался на {channel_username}")
                                await asyncio.sleep(1)

                            except Exception as e:
                                error_msg = str(e)
                                if "already a participant" in error_msg.lower() or "USER_ALREADY_PARTICIPANT" in error_msg:
                                    pressed_buttons.append(f"✅ Уже подписан на {channel_username}")
                                    logger.info(f"Аккаунт {account_phone}: уже подписан на {channel_username}")
                                else:
                                    errors.append(f"❌ {channel_username}: {error_msg[:50]}")
                                    logger.error(f"Аккаунт {account_phone}: не удалось подписаться: {error_msg}")
                        else:
                            logger.info(f"Аккаунт {account_phone}: пропускаю URL кнопку: {button.url}")
                            continue

            if pressed_buttons:
                return True, pressed_buttons
            else:
                return False, errors if errors else ["Нет callback кнопок для нажатия"]

        except Exception as e:
            logger.error(f"Ошибка при нажатии кнопок: {e}")
            return False, [str(e)]

    async def monitor_mentions_and_click_buttons(self, client, chat_id: int, account_phone: str,
                                                 account_username: str) -> bool:
        """Мониторит сообщения с упоминанием аккаунта и нажимает все кнопки в них"""
        try:
            entity = await client.get_entity(chat_id)

            # Получаем последние 10 сообщений
            messages = await client.get_messages(entity, limit=10)

            for message in messages:
                if not message or not message.reply_markup:
                    continue

                # Проверяем, есть ли упоминание аккаунта
                is_mentioned = await self.check_mention_in_message(client, message, account_username)

                if is_mentioned:
                    logger.info(f"Аккаунт {account_phone}: найдено сообщение с упоминанием в чате {chat_id}")

                    # Нажимаем на все кнопки в этом сообщении
                    success, results = await self.click_all_inline_buttons_in_message(
                        client, chat_id, message.id, account_phone
                    )

                    if success:
                        logger.info(f"✅ Аккаунт {account_phone}: нажаты кнопки: {results}")
                        return True
                    else:
                        logger.warning(f"⚠️ Аккаунт {account_phone}: не удалось нажать кнопки: {results}")
                        return False

            return False

        except Exception as e:
            logger.error(f"Ошибка мониторинга упоминаний для {account_phone}: {e}")
            return False

    async def get_account_username(self, account_id: int) -> Optional[str]:
        """Получает username аккаунта"""
        try:
            account = db.get_account(account_id)
            if not account:
                return None

            client = await self.get_client(
                account[1], account[2], account[3], account[4],
                account[5] if len(account) > 5 else None
            )

            if not client:
                return None

            me = await client.get_me()
            return me.username if me.username else None

        except Exception as e:
            logger.error(f"Ошибка получения username: {e}")
            return None

    async def check_qr_status(self, qr_login, client, user_id: int, session_file: str):
        """Проверяет статус QR авторизации с поддержкой 2FA"""
        try:
            # Ждем сканирования QR (таймаут 120 секунд)
            result = await qr_login.wait(120)

            # Проверяем, что вернулось
            if result is None:
                # QR еще не отсканирован
                return "waiting", None, None, None, None

            # Если результат - строка с URL (нужен пароль 2FA)
            if isinstance(result, str):
                if "password" in result.lower() or "2fa" in result.lower():
                    # Сохраняем информацию для 2FA
                    self.pending_2fa[user_id] = {
                        "client": client,
                        "qr_login": qr_login,
                        "session_file": session_file
                    }
                    return "need_password", None, None, None, None
                else:
                    return "error", None, None, None, None

            # Если успешная авторизация
            me = await client.get_me()
            phone = me.phone
            first_name = me.first_name
            username = me.username or "нет"

            # Сохраняем аккаунт в БД
            account_id = db.add_account_qr(phone, session_file, first_name, username)

            await client.disconnect()

            return "success", account_id, phone, first_name, username

        except asyncio.TimeoutError:
            return "timeout", None, None, None, None
        except Exception as e:
            error_str = str(e).lower()
            # Если ошибка связана с 2FA
            if "two-steps verification" in error_str or "password is required" in error_str:
                # Сохраняем информацию для 2FA
                self.pending_2fa[user_id] = {
                    "client": client,
                    "qr_login": qr_login,
                    "session_file": session_file
                }
                return "need_password", None, None, None, None
            logger.error(f"Ошибка проверки QR: {e}")
            return "error", None, None, None, None

    async def check_account_simple(self, account_id, phone):
        """Реальная проверка аккаунта через get_me()"""
        try:
            # Получаем аккаунт из БД
            account = db.get_account(account_id)
            if not account:
                return False, "Аккаунт не найден"

            # ПРОВЕРКА: не в FloodWait ли аккаунт (из активной рассылки)
            is_in_flood_wait = False
            if broadcast_manager.is_account_in_broadcast(account_id):
                for preset_id, accounts in broadcast_manager.active.items():
                    if account_id in accounts:
                        info = accounts[account_id]
                        if info.get('status') == 'flood_wait':
                            is_in_flood_wait = True
                            wait_until = info.get('flood_wait_until', 0)
                            wait_left = int(wait_until - time.time())
                            if wait_left > 0:
                                logger.info(f"⏭ Аккаунт {phone} в FloodWait (еще {wait_left} сек), пропускаем проверку")
                                return True, f"Flood wait - еще {wait_left} сек"
                            else:
                                # FloodWait уже прошел
                                broadcast_manager.clear_flood_wait(preset_id, account_id)
                        break

            # Проверяем, есть ли клиент в кэше
            if phone in self.clients:
                client = self.clients[phone]

                # Проверяем, подключен ли клиент
                if not client.is_connected():
                    logger.info(f"🔄 Клиент {phone} отключен, переподключаем...")
                    try:
                        await client.connect()
                    except Exception as e:
                        logger.warning(f"⚠️ Не удалось переподключить клиент {phone}: {e}")
                        del self.clients[phone]
                        # Продолжаем проверку без кэша

                # Если клиент еще в кэше, проверяем через get_me
                if phone in self.clients:
                    client = self.clients[phone]
                    try:
                        # РЕАЛЬНАЯ ПРОВЕРКА - вызываем get_me
                        me = await client.get_me()
                        if me and me.phone:
                            expected = self._normalize_phone(phone)
                            actual = self._normalize_phone(me.phone)
                            if expected == actual:
                                logger.info(f"✅ Аккаунт {phone} действителен (ID: {me.id})")
                                return True, "Аккаунт действителен"
                            else:
                                logger.warning(f"⚠️ Аккаунт {phone}: номер не совпадает")
                                return False, "Номер телефона не совпадает"
                        else:
                            return False, "Не удалось получить информацию"

                    except Exception as e:
                        error_msg = str(e).lower()
                        logger.error(f"❌ Ошибка get_me для {phone}: {e}")

                        # Обработка FLOOD WAIT
                        if "flood" in error_msg or "too many requests" in error_msg:
                            wait_time = 60
                            match = re.search(r'wait (\d+)', error_msg)
                            if match:
                                wait_time = int(match.group(1))
                            elif "a wait of" in error_msg:
                                match = re.search(r'wait of (\d+)', error_msg)
                                if match:
                                    wait_time = int(match.group(1))

                            logger.warning(f"⚠️ Аккаунт {phone} во FloodWait при проверке, ожидание {wait_time} сек")

                            if broadcast_manager.is_account_in_broadcast(account_id):
                                for preset_id, accounts in broadcast_manager.active.items():
                                    if account_id in accounts:
                                        broadcast_manager.set_flood_wait(preset_id, account_id, wait_time, str(e))
                                        break

                            return True, f"Flood wait - {wait_time} сек"

                        elif "auth key" in error_msg or "unauthorized" in error_msg or "not authorized" in error_msg:
                            logger.warning(f"⚠️ Аккаунт {phone} не авторизован (сессия устарела)")
                            try:
                                await client.disconnect()
                            except:
                                pass
                            del self.clients[phone]
                            return False, "Сессия устарела, требуется переавторизация"

                        elif "disconnected" in error_msg:
                            logger.warning(f"⚠️ Аккаунт {phone}: клиент отключен")
                            del self.clients[phone]
                            return True, "Клиент отключен, будет пересоздан"

                        else:
                            return False, f"Ошибка проверки: {e}"

            # Если клиента нет в кэше, создаем временный для проверки
            logger.info(f"🔍 Создаем временный клиент для проверки {phone}")
            try:
                api_id = account[2]
                api_hash = account[3]
                session_file = account[4]
                two_fa = account[5] if len(account) > 5 else None
                proxy_string = account[6] if len(account) > 6 else None

                session_path = f"sessions/{session_file}"
                if not os.path.exists(session_path):
                    return False, "Файл сессии не найден"

                is_qr = (api_id is None or api_hash is None)
                if is_qr:
                    api_id = 2040
                    api_hash = "b18441a1ff607e10a989891a5462e627"

                # ПАРСИМ ПРОКСИ
                proxy_dict = ProxyManager.parse_proxy_string(proxy_string) if proxy_string else None

                # СОЗДАЕМ КЛИЕНТ С ПРОКСИ ИЛИ БЕЗ
                if proxy_dict:
                    from telethon.network.connection.tcpabridged import ConnectionTcpAbridged
                    temp_client = TelegramClient(
                        session_path, api_id, api_hash,
                        connection=ConnectionTcpAbridged,
                        proxy=proxy_dict
                    )
                else:
                    temp_client = TelegramClient(session_path, api_id, api_hash)

                await temp_client.connect()

                try:
                    if await temp_client.is_user_authorized():
                        me = await temp_client.get_me()

                        if me and me.phone:
                            expected = self._normalize_phone(phone)
                            actual = self._normalize_phone(me.phone)
                            if expected == actual:
                                logger.info(f"✅ Аккаунт {phone} действителен (временная проверка)")
                                return True, "Аккаунт действителен"
                            else:
                                return False, f"Номер не совпадает: {phone} vs {me.phone}"
                        else:
                            return False, "Не удалось получить информацию"
                    else:
                        return False, "Аккаунт не авторизован (сессия устарела)"

                except Exception as e:
                    error_msg = str(e).lower()

                    if "flood" in error_msg or "too many requests" in error_msg:
                        wait_time = 60
                        match = re.search(r'wait (\d+)', error_msg)
                        if match:
                            wait_time = int(match.group(1))
                        logger.warning(f"⚠️ Аккаунт {phone} во FloodWait при временной проверке")
                        return True, f"Flood wait - {wait_time} сек"

                    elif "auth key" in error_msg or "unauthorized" in error_msg:
                        return False, "Сессия устарела"
                    else:
                        return False, f"Ошибка: {e}"
                finally:
                    try:
                        await temp_client.disconnect()
                    except:
                        pass

            except Exception as e:
                error_msg = str(e).lower()
                logger.error(f"Ошибка временной проверки {phone}: {e}")
                if "flood" in error_msg:
                    return True, "Flood wait - аккаунт временно ограничен"
                elif "auth key" in error_msg or "unauthorized" in error_msg:
                    return False, "Сессия устарела"
                return False, f"Ошибка: {e}"

        except Exception as e:
            logger.error(f"Ошибка проверки аккаунта {phone}: {e}")
            return False, str(e)

    async def stop_permanent_monitor(self, account_id: int, preset_id: int):
        """Останавливает постоянный мониторинг"""
        task_key = f"{account_id}_{preset_id}"
        if hasattr(self, 'permanent_monitors') and task_key in self.permanent_monitors:
            try:
                monitor = self.permanent_monitors[task_key]
                await monitor['client'].disconnect()
                monitor['task'].cancel()
                del self.permanent_monitors[task_key]
                logger.info(f"✅ Постоянный мониторинг остановлен для аккаунта {account_id}")
            except Exception as e:
                logger.error(f"Ошибка остановки монитора: {e}")

    async def check_all_accounts(self):
        """Проверяет аккаунты и удаляет недействительные"""
        accounts = db.get_accounts()
        if not accounts:
            return 0

        invalid_accounts = []

        for acc in accounts:
            account_id = acc[0]
            phone = acc[1]
            session_file = acc[4]

            # Пропускаем активные в рассылке
            if broadcast_manager.is_account_in_broadcast(account_id):
                logger.info(f"⏭ Аккаунт {phone} активен в рассылке, пропускаем")
                continue

            # Проверяем файл сессии
            session_path = f"sessions/{session_file}"
            if not os.path.exists(session_path):
                logger.warning(f"⚠️ Аккаунт {phone}: файл сессии не найден")
                invalid_accounts.append((account_id, phone, session_file, "Файл сессии не найден"))
                continue

            # РЕАЛЬНАЯ ПРОВЕРКА
            logger.info(f"🔍 Проверка аккаунта {phone}...")
            is_valid, reason = await self.check_account_simple(account_id, phone)

            if not is_valid:
                logger.warning(f"⚠️ Аккаунт {phone} недействителен: {reason}")
                invalid_accounts.append((account_id, phone, session_file, reason))
            else:
                logger.info(f"✅ Аккаунт {phone} действителен")

        # Удаляем недействительные
        for account_id, phone, session_file, reason in invalid_accounts:
            logger.info(f"🗑 Удаление аккаунта {phone}: {reason}")
            self._delete_account_session_files(session_file, phone)
            db.delete_account(account_id)

            if phone in self.clients:
                try:
                    await self.clients[phone].disconnect()
                    del self.clients[phone]
                except:
                    pass

            if NOTIFY_ON_DELETE:
                try:
                    await bot.send_message(
                        OWNER_ID,
                        f"⚠️ **Удален аккаунт**\n\n📱 {phone}\n❌ {reason}"
                    )
                except:
                    pass

        if invalid_accounts:
            logger.info(f"✅ Удалено {len(invalid_accounts)} аккаунтов")

        return len(invalid_accounts)

    def _delete_account_session_files(self, session_file, phone):
        """Удаляет файлы сессии"""
        if not session_file:
            return

        # Удаляем основной файл
        self._safe_delete_file(f"sessions/{session_file}")

        # Удаляем дополнительные файлы
        base_name = session_file.replace('.session', '')
        extensions = ['.session', '.session-journal', '.session.lock', '.sqlite', '.sqlite-journal', '.sqlite-wal',
                      '.sqlite-shm']

        for ext in extensions:
            self._safe_delete_file(f"sessions/{base_name}{ext}")

        if phone:
            phone_clean = phone.replace('+', '')
            for ext in extensions:
                self._safe_delete_file(f"sessions/{phone_clean}{ext}")

    def _safe_delete_file(self, file_path):
        """Безопасно удаляет файл"""
        try:
            if os.path.exists(file_path):
                os.remove(file_path)
                logger.info(f"🗑 Удален: {file_path}")
        except Exception as e:
            logger.error(f"Ошибка удаления {file_path}: {e}")

    async def periodic_account_check(self):
        """Периодическая проверка"""
        while True:
            try:
                await asyncio.sleep(ACCOUNT_CHECK_INTERVAL)
                logger.info("🔄 Запуск периодической проверки...")
                deleted = await self.check_all_accounts()
                if deleted > 0:
                    logger.info(f"🗑 Удалено {deleted} аккаунтов")
                else:
                    logger.info("✅ Все аккаунты действительны")
            except Exception as e:
                logger.error(f"Ошибка: {e}")
                await asyncio.sleep(60)

    async def close_client(self, phone):
        if phone in self.clients:
            await self.clients[phone].disconnect()
            del self.clients[phone]


    async def generate_qr_code(self, client) -> tuple:
        """Генерирует QR код для авторизации"""
        try:
            qr_login = await client.qr_login()
            qr = segno.make(qr_login.url, error='h')
            bio = BytesIO()
            qr.save(bio, kind='png', scale=10, border=2)
            bio.seek(0)
            return bio.getvalue(), qr_login
        except Exception as e:
            logger.error(f"Ошибка генерации QR: {e}")
            raise

    async def complete_qr_2fa(self, user_id: int, password: str):
        """Завершает QR-авторизацию с 2FA"""
        if user_id not in self.pending_2fa:
            return False, "Сессия не найдена", None, None, None, None

        data = self.pending_2fa[user_id]
        client = data["client"]
        session_file = data["session_file"]

        try:
            # Отправляем пароль
            await client.sign_in(password=password)

            # Получаем информацию об аккаунте
            me = await client.get_me()
            phone = me.phone
            first_name = me.first_name
            username = me.username or "нет"

            # Сохраняем аккаунт в БД
            account_id = db.add_account_qr(phone, session_file, first_name, username)

            await client.disconnect()

            # Очищаем данные
            if user_id in self.pending_2fa:
                del self.pending_2fa[user_id]

            return True, account_id, phone, first_name, username

        except Exception as e:
            logger.error(f"Ошибка завершения 2FA: {e}")
            return False, str(e), None, None, None

    async def parse_chats(self, account_id):
        account = db.get_account(account_id)
        if not account:
            return None
        client = await self.get_client(account[1], account[2], account[3], account[4],
                                       account[5] if len(account) > 5 else None,
                                       account[6] if len(account) > 6 else None)
        if not client:
            logger.error(f"Не удалось получить клиент для аккаунта {account[1]}")

            # Удаляем аккаунт
            try:
                await bot.send_message(
                    OWNER_ID,
                    f"⚠️ **Аккаунт будет удален!**\n\n"
                    f"📱 Аккаунт: {account[1]}\n"
                    f"❌ Причина: не удалось получить клиент при парсинге чатов"
                )
            except:
                pass

            db.delete_account(account_id)
            if account[1] in self.clients:
                await self.close_client(account[1])

            return None

        try:
            dialogs = await client.get_dialogs()
            chats = []
            for dialog in dialogs:
                if dialog.is_group or dialog.is_channel:
                    chat_id = str(dialog.entity.id)
                    if hasattr(dialog.entity, 'megagroup') and dialog.entity.megagroup:
                        chat_id = f"-100{chat_id}"
                    chats.append({'id': chat_id, 'title': dialog.name})
            return chats
        except Exception as e:
            logger.error(f"Error parsing chats: {e}")
            return None

    async def parse_folders(self, account_id, force_refresh=False):
        """Парсит папки с возможностью принудительного обновления"""
        account = db.get_account(account_id)
        if not account:
            return None

        # Получаем прокси
        proxy_string = account[6] if len(account) > 6 else None

        client = await self.get_client(
            account[1], account[2], account[3], account[4],
            account[5] if len(account) > 5 else None,
            proxy_string
        )
        if not client:
            logger.error(f"Не удалось получить клиент для аккаунта {account[1]}")
            db.delete_account(account_id)
            if account[1] in self.clients:
                await self.close_client(account[1])
            return None

        try:
            # Если нужно принудительное обновление - вызываем с флагом
            if force_refresh:
                # Сбрасываем кэш папок (если есть такой метод)
                try:
                    await client(functions.messages.GetDialogFiltersRequest(
                        # Нет прямого способа сбросить кэш, но можно подождать
                    ))
                except:
                    pass
                # Небольшая пауза для обновления кэша
                await asyncio.sleep(2)

            result = await client(functions.messages.GetDialogFiltersRequest())
            folders = []
            filters = []

            if hasattr(result, 'filters'):
                filters = result.filters
            elif isinstance(result, list):
                filters = result

            for folder in filters:
                if hasattr(folder, 'title') and folder.title:
                    folder_title = folder.title
                    if hasattr(folder_title, 'text'):
                        folder_title = folder_title.text
                    elif hasattr(folder_title, '__str__'):
                        folder_title = str(folder_title)

                    folder_info = {'title': folder_title, 'chats': []}
                    peers = getattr(folder, 'include_peers', [])

                    for peer in peers:
                        try:
                            entity = await client.get_entity(peer)
                            chat_id = str(entity.id)
                            if hasattr(entity, 'megagroup') and entity.megagroup:
                                chat_id = f"-100{chat_id}"
                            folder_info['chats'].append({
                                'id': chat_id,
                                'title': getattr(entity, 'title', getattr(entity, 'first_name', 'Unknown'))
                            })
                        except Exception as e:
                            logger.warning(f"Не удалось получить entity для {peer}: {e}")
                            continue

                    if folder_info['chats']:
                        folders.append(folder_info)

            logger.info(f"📁 Найдено папок: {len(folders)}, всего чатов: {sum(len(f['chats']) for f in folders)}")
            return folders

        except Exception as e:
            logger.error(f"Error parsing folders: {e}")
            return None



    async def resolve_username(self, account_id, username):
        account = db.get_account(account_id)
        if not account:
            return None
        client = await self.get_client(account[1], account[2], account[3], account[4], account[5] if len(account) > 5 else None, account[6] if len(account) > 6 else None)
        if not client:
            logger.error(f"Не удалось получить клиент для аккаунта {account[1]}")

            # Удаляем аккаунт
            try:
                await bot.send_message(
                    OWNER_ID,
                    f"⚠️ **Аккаунт будет удален!**\n\n"
                    f"📱 Аккаунт: {account[1]}\n"
                    f"❌ Причина: не удалось получить клиент при поиске username"
                )
            except:
                pass

            db.delete_account(account_id)
            if account[1] in self.clients:
                await self.close_client(account[1])

            return None

        try:
            entity = await client.get_entity(username)
            chat_id = str(entity.id)
            if hasattr(entity, 'megagroup') and entity.megagroup:
                chat_id = f"-100{chat_id}"
            return {'id': chat_id, 'title': getattr(entity, 'title', getattr(entity, 'first_name', 'Unknown'))}
        except Exception as e:
            logger.error(f"Error resolving username {username}: {e}")
            return None

    async def start_permanent_monitor(self, account_id: int, preset_id: int, chat_ids: List[str]):
        """Запускает постоянный мониторинг всех чатов на упоминания"""
        account = db.get_account(account_id)
        if not account:
            logger.error(f"❌ Аккаунт {account_id} не найден для мониторинга")
            return

        # ✅ ПОЛУЧАЕМ ПРОКСИ ИЗ БАЗЫ ДАННЫХ
        proxy_string = account[6] if len(account) > 6 else None
        logger.info(
            f"🔐 Мониторинг для аккаунта {account[1]} использует прокси: {proxy_string[:50] if proxy_string else 'Нет прокси'}")

        # ✅ ПЕРЕДАЁМ ПРОКСИ В get_client
        client = await self.get_client(
            account[1], account[2], account[3], account[4],
            account[5] if len(account) > 5 else None,
            proxy_string  # ← ДОБАВЛЯЕМ ПРОКСИ!
        )

        if not client:
            logger.error(f"❌ Не удалось получить клиент для аккаунта {account[1]}")
            return

        # Получаем username аккаунта
        try:
            me = await client.get_me()
            account_username = me.username if me.username else None
        except Exception as e:
            logger.error(f"❌ Ошибка получения username для {account[1]}: {e}")
            account_username = None

        if not account_username:
            logger.warning(f"⚠️ Аккаунт {account[1]} не имеет username, не могу отслеживать упоминания")
            # Можно попробовать использовать user_id
            try:
                me = await client.get_me()
                account_username = str(me.id)
                logger.info(f"📌 Будем использовать ID пользователя: {account_username}")
            except:
                return

        logger.info(f"✅ Запущен постоянный мониторинг для @{account_username} в {len(chat_ids)} чатах")

        from telethon import events

        @client.on(events.NewMessage)
        async def handle_mention(event):
            try:
                chat_id_str = str(event.chat_id)

                # Проверяем, что чат в списке отслеживаемых
                if chat_id_str not in chat_ids:
                    return

                # Проверяем, что рассылка еще активна
                if not broadcast_manager.is_active(preset_id, account_id):
                    logger.debug(f"Рассылка для аккаунта {account_id} не активна, пропускаю")
                    return

                # Проверяем упоминание
                is_mentioned = False

                if event.message.mentioned:
                    is_mentioned = True
                    logger.info(f"🔔 Аккаунт @{account_username} упомянут в чате {chat_id_str}")

                if not is_mentioned and event.message.text and account_username:
                    if f"@{account_username}" in event.message.text:
                        is_mentioned = True
                        logger.info(f"🔔 Аккаунт @{account_username} упомянут в тексте в чате {chat_id_str}")

                # Если есть упоминание И инлайн-кнопки
                if is_mentioned and event.message.reply_markup:
                    logger.info(f"🎯 Аккаунт {account[1]}: найдено сообщение с упоминанием и кнопками!")
                    logger.info(f"📝 Текст: {event.message.text[:200] if event.message.text else 'Нет текста'}")

                    # Проверяем, не в FloodWait ли аккаунт
                    if broadcast_manager.is_flood_wait(preset_id, account_id):
                        logger.warning(f"⚠️ Аккаунт в FloodWait, пропускаю нажатие кнопок")
                        return

                    # Нажимаем на все кнопки
                    success, results = await self.click_all_inline_buttons_in_message(
                        client, chat_id_str, event.message.id, account[1]
                    )

                    if success:
                        logger.info(f"✅ Аккаунт {account[1]}: нажаты кнопки: {results}")
                    else:
                        logger.warning(f"⚠️ Аккаунт {account[1]}: не удалось нажать кнопки: {results}")

            except Exception as e:
                logger.error(f"Ошибка в обработчике упоминаний: {e}")

        # Сохраняем задачу мониторинга
        if not hasattr(self, 'permanent_monitors'):
            self.permanent_monitors = {}

        # Останавливаем старый мониторинг если есть
        task_key = f"{account_id}_{preset_id}"
        if task_key in self.permanent_monitors:
            try:
                old_monitor = self.permanent_monitors[task_key]
                await old_monitor['client'].disconnect()
                old_monitor['task'].cancel()
            except:
                pass

        self.permanent_monitors[task_key] = {
            'client': client,
            'username': account_username,
            'task': asyncio.create_task(client.run_until_disconnected())
        }
        logger.info(
            f"✅ Постоянный мониторинг запущен для аккаунта {account[1]} (@{account_username}) с прокси: {proxy_string[:50] if proxy_string else 'Нет прокси'}")

    async def save_forwarded_message(self, message: Message, preset_id: int):
        try:
            # Конвертируем formatted текст в HTML
            formatted_text = message.text or message.caption or ''

            # Если есть entities, конвертируем в HTML
            if message.entities:
                from telethon.utils import get_display_name
                formatted_text = message.text or message.caption or ''
                # Telethon умеет конвертировать entities в HTML
                # Просто сохраняем как есть, Telethon сам обработает при отправке

            forwarded_data = {
                'text': message.text or message.caption or '',
                'has_media': False,
                'media_type': None,
                'media_path': None,
                'formatted_text': message.text or message.caption or ''  # Сохраняем оригинал
            }

            # ... остальной код сохранения медиа ...

            db.update_preset_forwarded_data(preset_id, json.dumps(forwarded_data))
            return True, forwarded_data
        except Exception as e:
            return False, str(e)

    async def run_broadcast(self, preset_id, account_id):
        """Обновленная рассылка с поддержкой новых настроек и ВСТРОЕННЫМ мониторингом"""
        logger.info(f"🔵 [ЗАПУСК] run_broadcast вызван: preset={preset_id}, account={account_id}")

        preset = db.get_preset(preset_id)
        account = db.get_account(account_id)
        chats = db.get_chats(preset_id)

        if not preset or not account or not chats:
            logger.error(f"❌ Ошибка - нет данных для рассылки")
            return

        proxy_string = account[6] if len(account) > 6 else None
        logger.info(f"🔍🔍🔍 ПРОВЕРКА ПРОКСИ: account[6] = {proxy_string}")
        logger.info(f"🔍🔍🔍 Длина account = {len(account)}")
        logger.info(f"🔍🔍🔍 Все поля account: {account}")

        client = await self.get_client(
            account[1], account[2], account[3], account[4],
            account[5] if len(account) > 5 else None,
            proxy_string
        )
        if not client:
            logger.error(f"❌ Не удалось получить клиент для аккаунта {account[1]}")
            return

        # Получаем username
        account_username = None
        try:
            me = await client.get_me()
            account_username = me.username if me.username else None
            logger.info(f"Аккаунт {account[1]}: username = @{account_username if account_username else 'отсутствует'}")
        except:
            pass

        # ========== ВСТРОЕННЫЙ ОБРАБОТЧИК УПОМИНАНИЙ (НА ТОМ ЖЕ КЛИЕНТЕ) ==========
        from telethon import events

        chat_ids_for_monitor = [str(chat[2]) for chat in chats]

        @client.on(events.NewMessage)
        async def handle_mention(event):
            try:
                chat_id_str = str(event.chat_id)

                # Проверяем, что чат в списке отслеживаемых
                if chat_id_str not in chat_ids_for_monitor:
                    return

                # Проверяем, что рассылка еще активна
                if not broadcast_manager.is_active(preset_id, account_id):
                    return

                # Проверяем упоминание
                is_mentioned = False

                if event.message.mentioned:
                    is_mentioned = True
                    logger.info(f"🔔 Аккаунт @{account_username} упомянут в чате {chat_id_str}")

                if not is_mentioned and event.message.text and account_username:
                    username_clean = account_username.lstrip('@')
                    if f"@{username_clean}" in event.message.text:
                        is_mentioned = True
                        logger.info(f"🔔 Аккаунт @{account_username} упомянут в тексте в чате {chat_id_str}")

                # Если есть упоминание И инлайн-кнопки
                if is_mentioned and event.message.reply_markup:
                    logger.info(f"🎯 Аккаунт {account[1]}: найдено сообщение с упоминанием и кнопками!")

                    # Проверяем, не в FloodWait ли аккаунт
                    if broadcast_manager.is_flood_wait(preset_id, account_id):
                        logger.warning(f"⚠️ Аккаунт в FloodWait, пропускаю нажатие кнопок")
                        return

                    # Нажимаем на все кнопки
                    success, results = await self.click_all_inline_buttons_in_message(
                        client, chat_id_str, event.message.id, account[1]
                    )

                    if success:
                        logger.info(f"✅ Аккаунт {account[1]}: нажаты кнопки: {results}")
                    else:
                        logger.warning(f"⚠️ Аккаунт {account[1]}: не удалось нажать кнопки: {results}")

            except Exception as e:
                logger.error(f"Ошибка в обработчике упоминаний: {e}")

        logger.info(
            f"✅ Встроенный обработчик упоминаний добавлен для аккаунта {account[1]} в {len(chat_ids_for_monitor)} чатах")
        # ========== КОНЕЦ ВСТРОЕННОГО ОБРАБОТЧИКА ==========

        # Получаем расширенные настройки
        send_mode = preset[12] if len(preset) > 12 and preset[12] else 'sequential'
        parallel_chats = preset[13] if len(preset) > 13 and preset[13] else 1
        round_robin_mode = preset[14] if len(preset) > 14 else 0
        chunk_size = preset[15] if len(preset) > 15 and preset[15] else 1
        chunk_delay = preset[16] if len(preset) > 16 and preset[16] else 0

        delay_min = preset[5] if preset[5] is not None else 5
        delay_max = preset[6] if preset[6] is not None else 10
        duration = preset[7] if preset[7] is not None else 60
        delay_between_cycles = preset[11] if len(preset) > 11 and preset[11] is not None else 0

        mode_text = "ПАРАЛЛЕЛЬНЫЙ" if send_mode == 'parallel' else "ПОСЛЕДОВАТЕЛЬНЫЙ"

        logger.info(
            f"🚀 Запуск рассылки для аккаунта {account[1]}: "
            f"тип={preset[2]}, режим={mode_text}, "
            f"задержка={delay_min}-{delay_max}с, длительность={duration}мин, "
            f"чатов={len(chats)}")

        # ✅ СОЗДАЕМ ЗАПИСЬ В АКТИВНЫХ РАССЫЛКАХ
        history_id = db.add_history(preset_id, account_id, len(chats))
        # Получаем список ID чатов для отслеживания
        chat_ids_list = [str(chat[2]) for chat in chats]
        broadcast_manager.start(preset_id, account_id, len(chats), chat_ids_list)
        broadcast_manager.set_duration(preset_id, account_id, duration)

        logger.info(f"✅ Рассылка добавлена в active: preset={preset_id}, account={account_id}")
        logger.info(f"📊 Статус после start: {broadcast_manager.get_info(preset_id, account_id)}")
        logger.info(f"📊 Все активные: {broadcast_manager.get_all_active()}")

        start_time = time.time()
        duration_seconds = duration * 60
        total_sent = 0
        total_errors = 0
        loops = 0
        current_index = 0
        chats_in_current_chunk = 0
        consecutive_errors = 0

        try:
            while True:
                info = broadcast_manager.get_info(preset_id, account_id)
                if not info:
                    logger.error(f"❌ Информация о рассылке не найдена! preset={preset_id}, account={account_id}")
                    break

                if info.get('status') == 'stopped':
                    logger.info(f"⏹ Рассылка для аккаунта {account[1]} остановлена")
                    break

                elapsed = time.time() - start_time
                if elapsed > duration_seconds:
                    logger.info(f"⏰ Время вышло для аккаунта {account[1]} после {loops} циклов")
                    break

                if broadcast_manager.is_flood_wait(preset_id, account_id):
                    wait_info = broadcast_manager.get_info(preset_id, account_id)
                    wait_until = wait_info.get('flood_wait_until', 0)
                    wait_seconds = int(wait_until - time.time())
                    if wait_seconds > 0:
                        logger.info(f"⏳ Аккаунт {account[1]} в FloodWait, ждем {wait_seconds} сек...")
                        await asyncio.sleep(min(wait_seconds + 1, 10))
                        continue

                if consecutive_errors >= 10:
                    logger.error(
                        f"❌ Аккаунт {account[1]}: {consecutive_errors} последовательных ошибок! Рассылка остановлена")
                    broadcast_manager.stop(preset_id, account_id)
                    break

                if send_mode == 'parallel' and parallel_chats > 1:
                    remaining_chats = len(chats) - current_index

                    if remaining_chats <= 0:
                        loops += 1
                        broadcast_manager.increment_loop(preset_id, account_id)
                        current_index = 0
                        chats_in_current_chunk = 0

                        if delay_between_cycles > 0:
                            logger.info(
                                f"🔄 Аккаунт {account[1]} завершил цикл {loops}, ожидание {delay_between_cycles} сек...")
                            await asyncio.sleep(delay_between_cycles)
                        else:
                            logger.info(f"🔄 Аккаунт {account[1]} завершил цикл {loops}")
                        continue

                    if chunk_size > 0:
                        remaining_in_chunk = chunk_size - chats_in_current_chunk
                    else:
                        remaining_in_chunk = parallel_chats

                    if chunk_size > 0 and remaining_in_chunk > 0 and remaining_in_chunk < parallel_chats:
                        actual_wave_size = min(remaining_in_chunk, remaining_chats)
                        is_partial_wave = True
                        logger.info(
                            f"📊 Аккаунт {account[1]}: блок почти заполнен ({chats_in_current_chunk}/{chunk_size}), отправляю {actual_wave_size} чат(ов)")
                    else:
                        actual_wave_size = min(parallel_chats, remaining_chats)
                        is_partial_wave = False

                    if actual_wave_size <= 0:
                        continue

                    wave_chats = []
                    for i in range(actual_wave_size):
                        idx = current_index + i
                        if idx < len(chats):
                            wave_chats.append(chats[idx])

                    if not wave_chats:
                        continue

                    logger.info(f"⚡ Аккаунт {account[1]}: волна, отправка {len(wave_chats)} чатов")

                    tasks = []
                    for chat in wave_chats:
                        task = self._send_message_safe(client, chat[2], preset, account[1])
                        tasks.append(task)

                    results = await asyncio.gather(*tasks, return_exceptions=True)

                    wave_sent = 0
                    wave_errors = 0
                    flood_wait_detected = False

                    for idx, result in enumerate(results):
                        if isinstance(result, Exception):
                            error_msg = str(result)
                            if "FloodWait" in error_msg or "flood" in error_msg.lower():
                                match = re.search(r'wait (\d+)', error_msg)
                                wait_time = int(match.group(1)) if match else 60
                                broadcast_manager.set_flood_wait(preset_id, account_id, wait_time, error_msg)
                                flood_wait_detected = True
                                logger.warning(f"⚠️ Аккаунт {account[1]} → FloodWait на {wait_time} сек")
                                break
                            else:
                                wave_errors += 1
                                total_errors += 1
                                consecutive_errors += 1
                                logger.error(f"❌ Аккаунт {account[1]} → {wave_chats[idx][3]}: {error_msg}")
                        else:
                            if result:
                                wave_sent += 1
                                total_sent += 1
                                consecutive_errors = 0
                                logger.info(f"✅ Аккаунт {account[1]} → {wave_chats[idx][3]} - отправлено")
                            else:
                                wave_errors += 1
                                total_errors += 1
                                consecutive_errors += 1

                    if flood_wait_detected:
                        logger.info(f"⏳ Аккаунт {account[1]} в FloodWait, сохраняем позицию {current_index}")
                        continue

                    broadcast_manager.update(preset_id, account_id, sent=wave_sent, errors=wave_errors,
                                             current_index=current_index + actual_wave_size - 1)

                    old_chunk_count = chats_in_current_chunk
                    chats_in_current_chunk += actual_wave_size
                    current_index += actual_wave_size

                    if chunk_size > 0 and chunk_delay > 0:
                        if old_chunk_count < chunk_size and chats_in_current_chunk >= chunk_size:
                            logger.info(
                                f"📦 Аккаунт {account[1]}: блок {chunk_size} чатов завершен, пауза {chunk_delay} сек")
                            await asyncio.sleep(chunk_delay)
                            chats_in_current_chunk = 0
                            continue
                        elif not is_partial_wave and actual_wave_size == parallel_chats:
                            if delay_min > 0:
                                delay = random.randint(delay_min, delay_max)
                                await asyncio.sleep(delay)
                    elif delay_min > 0:
                        delay = random.randint(delay_min, delay_max)
                        await asyncio.sleep(delay)

                else:
                    if current_index >= len(chats):
                        loops += 1
                        broadcast_manager.increment_loop(preset_id, account_id)
                        current_index = 0
                        chats_in_current_chunk = 0

                        if delay_between_cycles > 0:
                            logger.info(
                                f"🔄 Аккаунт {account[1]} завершил цикл {loops}, ожидание {delay_between_cycles} сек...")
                            await asyncio.sleep(delay_between_cycles)
                        else:
                            logger.info(f"🔄 Аккаунт {account[1]} завершил цикл {loops}")
                        continue

                    chat = chats[current_index]
                    chat_id = chat[2]
                    chat_title = chat[3]

                    logger.info(f"📤 Аккаунт {account[1]} → {chat_title} ({current_index + 1}/{len(chats)})")

                    success, error = await self.send_message(client, chat_id, preset, account[1], proxy_string)

                    if success:
                        total_sent += 1
                        consecutive_errors = 0
                        broadcast_manager.update(preset_id, account_id, sent=1, current_index=current_index)
                        logger.info(f"✅ Аккаунт {account[1]} → {chat_title} - отправлено")
                        chats_in_current_chunk += 1
                        current_index += 1
                    else:
                        if error and ("FloodWait" in error or "flood" in error.lower()):
                            match = re.search(r'wait (\d+)', error)
                            wait_time = int(match.group(1)) if match else 60
                            broadcast_manager.set_flood_wait(preset_id, account_id, wait_time, error)
                            logger.warning(
                                f"⚠️ Аккаунт {account[1]} → FloodWait на {wait_time} сек, позиция {current_index}")
                            continue
                        else:
                            total_errors += 1
                            consecutive_errors += 1
                            broadcast_manager.update(preset_id, account_id, errors=1, current_index=current_index)
                            logger.error(f"❌ Аккаунт {account[1]} → {chat_title}: {error}")
                            current_index += 1

                    if chunk_size > 0 and chunk_delay > 0 and chats_in_current_chunk >= chunk_size:
                        logger.info(
                            f"📦 Аккаунт {account[1]}: отправлен блок {chunk_size} чатов, пауза {chunk_delay} сек")
                        await asyncio.sleep(chunk_delay)
                        chats_in_current_chunk = 0
                    elif delay_min > 0 and not broadcast_manager.is_flood_wait(preset_id, account_id):
                        delay = random.randint(delay_min, delay_max)
                        await asyncio.sleep(delay)

        except Exception as e:
            logger.error(f"❌ Ошибка в рассылке для аккаунта {account[1]}: {e}")
            import traceback
            traceback.print_exc()
        finally:
            info = broadcast_manager.get_info(preset_id, account_id)
            if info:
                logger.info(f"📊 FINALLY: статус рассылки = {info.get('status')}")
                if info.get('status') == 'stopped':
                    db.update_history(history_id, total_sent, total_errors, loops, 'stopped')
                else:
                    db.update_history(history_id, total_sent, total_errors, loops, 'completed')
            else:
                logger.error(f"❌ FINALLY: информация о рассылке не найдена!")

            broadcast_manager.remove(preset_id, account_id)
            logger.info(
                f"📊 Рассылка для аккаунта {account[1]} завершена. Отправлено: {total_sent}, Ошибок: {total_errors}, Циклов: {loops}")

    async def update_active_broadcast_chats(self, preset_id: int, account_id: int):
        """Обновляет список чатов в активной рассылке после удаления"""
        if not broadcast_manager.is_active(preset_id, account_id):
            return

        # Получаем актуальный список чатов из БД
        current_chats = db.get_chats(preset_id)
        current_chat_ids = [str(chat[2]) for chat in current_chats]

        # Получаем информацию об активной рассылке
        broadcast_info = broadcast_manager.get_info(preset_id, account_id)
        if not broadcast_info:
            return

        # Получаем старый список чатов (нужно где-то хранить)
        # Для этого добавим поле 'total_chats_list' в broadcast_manager
        if 'total_chats_list' not in broadcast_info:
            return

        old_chat_ids = broadcast_info.get('total_chats_list', [])

        # Находим удалённые чаты
        removed_chats = [chat_id for chat_id in old_chat_ids if chat_id not in current_chat_ids]

        if not removed_chats:
            return

        logger.info(f"🔄 Обновление активной рассылки: удалено {len(removed_chats)} чатов")

        # Корректируем current_index
        current_index = broadcast_info.get('current_index', 0)
        new_index = current_index

        # Считаем, сколько удалённых чатов было до текущей позиции
        removed_before_current = 0
        for i, chat_id in enumerate(old_chat_ids):
            if i >= current_index:
                break
            if chat_id in removed_chats:
                removed_before_current += 1

        new_index = current_index - removed_before_current
        if new_index < 0:
            new_index = 0

        # Обновляем информацию в broadcast_manager
        broadcast_info['total'] = len(current_chats)
        broadcast_info['total_chats_list'] = current_chat_ids
        broadcast_info['current_index'] = new_index

        # Обновляем историю в БД
        cursor = db.conn.cursor()
        cursor.execute("UPDATE history SET total = ? WHERE preset_id = ? AND account_id = ? AND status = 'running'",
                       (len(current_chats), preset_id, account_id))
        db.conn.commit()

        logger.info(
            f"✅ Активная рассылка обновлена: было {len(old_chat_ids)} чатов, стало {len(current_chats)} чатов, позиция {new_index}")

        # Отправляем уведомление админу
        await bot.send_message(
            OWNER_ID,
            f"🔄 **Активная рассылка обновлена**\n\n"
            f"📁 Пресет: ID {preset_id}\n"
            f"👤 Аккаунт: {account_id}\n"
            f"📊 Было чатов: {len(old_chat_ids)}\n"
            f"📊 Стало чатов: {len(current_chats)}\n"
            f"🗑 Удалено чатов: {len(removed_chats)}\n"
            f"📍 Текущая позиция: {new_index + 1}/{len(current_chats)}"
        )

    async def _send_message_safe(self, client, chat_id, preset, account_phone, proxy_string=None):
        """Безопасная отправка сообщения для параллельного режима"""
        try:
            success, error = await self.send_message(client, chat_id, preset, account_phone, proxy_string)
            if success:
                return True
            else:
                raise Exception(error)
        except Exception as e:
            raise e

    async def run_broadcast_round_robin(self, preset_id, account_ids: List[int]):
        """Круговая рассылка с несколькими аккаунтами (с встроенным мониторингом)"""
        logger.info(f"🔵 [КРУГОВАЯ РАССЫЛКА] preset={preset_id}, аккаунты={account_ids}")

        preset = db.get_preset(preset_id)
        if not preset:
            logger.error(f"❌ Пресет {preset_id} не найден")
            return

        chats = db.get_chats(preset_id)
        if not chats:
            logger.error(f"❌ Нет чатов в пресете {preset_id}")
            return

        # Получаем настройки
        send_mode = preset[12] if len(preset) > 12 and preset[12] else 'sequential'
        parallel_chats = preset[13] if len(preset) > 13 and preset[13] else 1
        chunk_size = preset[15] if len(preset) > 15 and preset[15] else 1
        chunk_delay = preset[16] if len(preset) > 16 and preset[16] else 0
        delay_min = preset[5] if preset[5] is not None else 5
        delay_max = preset[6] if preset[6] is not None else 10
        duration = preset[7] if preset[7] is not None else 60
        delay_between_cycles = preset[11] if len(preset) > 11 and preset[11] else 0

        # Подготавливаем аккаунты
        accounts = []
        for acc_id in account_ids:
            account = db.get_account(acc_id)
            if account:
                # ✅ ПОЛУЧАЕМ ПРОКСИ
                proxy_string = account[6] if len(account) > 6 else None

                client = await self.get_client(
                    account[1], account[2], account[3], account[4],
                    account[5] if len(account) > 5 else None,
                    proxy_string
                )
                if client:
                    # Получаем username для мониторинга
                    account_username = None
                    try:
                        me = await client.get_me()
                        account_username = me.username if me.username else None
                        logger.info(
                            f"Аккаунт {account[1]}: username = @{account_username if account_username else 'отсутствует'}")
                    except:
                        pass

                    history_id = db.add_history(preset_id, acc_id, len(chats))
                    broadcast_manager.start(preset_id, acc_id, len(chats))
                    broadcast_manager.set_duration(preset_id, acc_id, duration)

                    accounts.append({
                        'id': acc_id,
                        'phone': account[1],
                        'client': client,
                        'username': account_username,
                        'sent': 0,
                        'errors': 0,
                        'current_index': 0,
                        'history_id': history_id,
                        'proxy_string': proxy_string
                    })
                    logger.info(f"✅ Аккаунт {account[1]} добавлен в круговую рассылку")

        if not accounts:
            logger.error("Нет доступных аккаунтов")
            return

        total_chats = len(chats)
        start_time = time.time()
        duration_seconds = duration * 60

        # Распределяем чаты между аккаунтами по кругу и ДОБАВЛЯЕМ ОБРАБОТЧИКИ
        for acc_index, acc in enumerate(accounts):
            acc['assigned_chats'] = []
            for chat_index in range(acc_index, total_chats, len(accounts)):
                acc['assigned_chats'].append(chats[chat_index])
            logger.info(f"📋 Аккаунт {acc['phone']} получил {len(acc['assigned_chats'])} чатов")

            # ========== ВСТРОЕННЫЙ ОБРАБОТЧИК УПОМИНАНИЙ (НА ТОМ ЖЕ КЛИЕНТЕ) ==========
            from telethon import events

            chat_ids_for_monitor = [str(chat[2]) for chat in acc['assigned_chats']]
            account_username = acc['username']
            account_id_local = acc['id']
            account_phone_local = acc['phone']
            preset_id_local = preset_id
            client_local = acc['client']

            @client_local.on(events.NewMessage)
            async def handle_mention_in_round_robin(event):
                try:
                    chat_id_str = str(event.chat_id)

                    # Проверяем, что чат в списке отслеживаемых
                    if chat_id_str not in chat_ids_for_monitor:
                        return

                    # Проверяем, что рассылка еще активна
                    if not broadcast_manager.is_active(preset_id_local, account_id_local):
                        return

                    # Проверяем упоминание
                    is_mentioned = False

                    if event.message.mentioned:
                        is_mentioned = True
                        logger.info(f"🔔 Аккаунт @{account_username} упомянут в чате {chat_id_str}")

                    if not is_mentioned and event.message.text and account_username:
                        username_clean = account_username.lstrip('@') if account_username else None
                        if username_clean and f"@{username_clean}" in event.message.text:
                            is_mentioned = True
                            logger.info(f"🔔 Аккаунт @{account_username} упомянут в тексте в чате {chat_id_str}")

                    # Если есть упоминание И инлайн-кнопки
                    if is_mentioned and event.message.reply_markup:
                        logger.info(f"🎯 Аккаунт {account_phone_local}: найдено сообщение с упоминанием и кнопками!")

                        # Проверяем, не в FloodWait ли аккаунт
                        if broadcast_manager.is_flood_wait(preset_id_local, account_id_local):
                            logger.warning(f"⚠️ Аккаунт в FloodWait, пропускаю нажатие кнопок")
                            return

                        # Нажимаем на все кнопки
                        success, results = await self.click_all_inline_buttons_in_message(
                            event.client, chat_id_str, event.message.id, account_phone_local
                        )

                        if success:
                            logger.info(f"✅ Аккаунт {account_phone_local}: нажаты кнопки: {results}")
                        else:
                            logger.warning(f"⚠️ Аккаунт {account_phone_local}: не удалось нажать кнопки: {results}")

                except Exception as e:
                    logger.error(f"Ошибка в обработчике упоминаний для {account_phone_local}: {e}")

            logger.info(
                f"✅ Встроенный обработчик упоминаний добавлен для аккаунта {acc['phone']} в {len(chat_ids_for_monitor)} чатах")

        # Запускаем аккаунты параллельно
        tasks = []
        for acc in accounts:
            if send_mode == 'parallel':
                task = asyncio.create_task(
                    self._process_account_parallel_round_robin_with_status(
                        acc, acc['assigned_chats'], preset, preset_id,
                        parallel_chats, delay_min, delay_max, duration_seconds,
                        chunk_size, chunk_delay, start_time
                    )
                )
            else:
                task = asyncio.create_task(
                    self._process_account_sequential_round_robin_with_status(
                        acc, acc['assigned_chats'], preset, preset_id,
                        delay_min, delay_max, duration_seconds,
                        chunk_size, chunk_delay, start_time
                    )
                )
            tasks.append(task)

        await asyncio.gather(*tasks, return_exceptions=True)

        # Статистика
        total_sent = sum(acc['sent'] for acc in accounts)
        total_errors = sum(acc['errors'] for acc in accounts)
        logger.info(f"📊 Круговая рассылка завершена. Отправлено: {total_sent}, Ошибок: {total_errors}")

    async def _process_account_sequential_round_robin_with_status(self, acc, assigned_chats, preset, preset_id,
                                                                  delay_min, delay_max, duration_seconds,
                                                                  chunk_size, chunk_delay, start_time):
        """Последовательная обработка для круговой рассылки с обновлением статуса"""
        if not assigned_chats:
            return

        # ✅ ПОЛУЧАЕМ delay_between_cycles ИЗ ПРЕСЕТА
        preset_data = db.get_preset(preset_id)
        delay_between_cycles = preset_data[11] if preset_data and len(preset_data) > 11 and preset_data[11] else 0

        total_assigned = len(assigned_chats)
        chat_index = 0
        local_sent = 0
        local_errors = 0
        chats_in_chunk = 0
        loops = 0

        try:
            while chat_index < total_assigned and time.time() - start_time < duration_seconds:

                # Проверяем, не остановлена ли рассылка
                if not broadcast_manager.is_active(preset_id, acc['id']):
                    logger.info(f"⏹ Рассылка для аккаунта {acc['phone']} остановлена")
                    break

                chat = assigned_chats[chat_index]
                chat_index += 1

                success, error = await self.send_message(acc['client'], chat[2], preset, acc['phone'])

                if success:
                    local_sent += 1
                    # Обновляем статистику в broadcast_manager
                    broadcast_manager.update(preset_id, acc['id'], sent=1)
                    logger.info(f"✅ {acc['phone']} → {chat[3]} ({chat_index}/{total_assigned})")
                else:
                    local_errors += 1
                    broadcast_manager.update(preset_id, acc['id'], errors=1)
                    logger.error(f"❌ {acc['phone']} → {chat[3]}: {error}")

                chats_in_chunk += 1

                # Проверка на завершение цикла
                if chat_index >= total_assigned:
                    loops += 1
                    broadcast_manager.increment_loop(preset_id, acc['id'])
                    chat_index = 0
                    chats_in_chunk = 0
                    logger.info(f"🔄 Аккаунт {acc['phone']} завершил цикл {loops}")

                    if delay_between_cycles > 0:
                        await asyncio.sleep(delay_between_cycles)

                # Блочная задержка
                if chunk_size > 0 and chunk_delay > 0 and chats_in_chunk >= chunk_size:
                    logger.info(f"📦 {acc['phone']}: блок завершен, пауза {chunk_delay} сек")
                    await asyncio.sleep(chunk_delay)
                    chats_in_chunk = 0
                elif delay_min > 0:
                    await asyncio.sleep(random.randint(delay_min, delay_max))

        except Exception as e:
            logger.error(f"Ошибка в рассылке аккаунта {acc['phone']}: {e}")
        finally:
            acc['sent'] = local_sent
            acc['errors'] = local_errors
            # Обновляем историю
            db.update_history(acc['history_id'], local_sent, local_errors, loops, 'completed')
            # Удаляем из активных
            broadcast_manager.remove(preset_id, acc['id'])
            logger.info(f"📊 {acc['phone']}: отправлено {local_sent}/{total_assigned}, ошибок {local_errors}")

    async def _process_account_parallel_round_robin_with_status(self, acc, assigned_chats, preset, preset_id,
                                                                parallel_chats, delay_min, delay_max, duration_seconds,
                                                                chunk_size, chunk_delay, start_time):
        """Параллельная обработка для круговой рассылки с обновлением статуса"""
        if not assigned_chats:
            return

        # ✅ ПОЛУЧАЕМ delay_between_cycles ИЗ ПРЕСЕТА
        preset_data = db.get_preset(preset_id)
        delay_between_cycles = preset_data[11] if preset_data and len(preset_data) > 11 and preset_data[11] else 0

        total_assigned = len(assigned_chats)
        chat_index = 0
        local_sent = 0
        local_errors = 0
        chats_in_chunk = 0
        loops = 0

        try:
            while chat_index < total_assigned and time.time() - start_time < duration_seconds:

                # Проверяем, не остановлена ли рассылка
                if not broadcast_manager.is_active(preset_id, acc['id']):
                    logger.info(f"⏹ Рассылка для аккаунта {acc['phone']} остановлена")
                    break

                remaining = total_assigned - chat_index
                wave_size = min(parallel_chats, remaining)
                wave_chats = assigned_chats[chat_index:chat_index + wave_size]
                chat_index += wave_size

                # Параллельная отправка
                tasks = []
                for chat in wave_chats:
                    task = self._send_message_safe(acc['client'], chat[2], preset, acc['phone'])
                    tasks.append(task)

                results = await asyncio.gather(*tasks, return_exceptions=True)

                wave_sent = 0
                wave_errors = 0
                for idx, result in enumerate(results):
                    if isinstance(result, Exception):
                        wave_errors += 1
                        logger.error(f"❌ {acc['phone']} → {wave_chats[idx][3]}: {result}")
                    else:
                        wave_sent += 1
                        logger.info(f"✅ {acc['phone']} → {wave_chats[idx][3]}")

                local_sent += wave_sent
                local_errors += wave_errors
                broadcast_manager.update(preset_id, acc['id'], sent=wave_sent, errors=wave_errors)

                chats_in_chunk += wave_size

                # Проверка на завершение цикла
                if chat_index >= total_assigned:
                    loops += 1
                    broadcast_manager.increment_loop(preset_id, acc['id'])
                    chat_index = 0
                    chats_in_chunk = 0
                    logger.info(f"🔄 Аккаунт {acc['phone']} завершил цикл {loops}")

                    if delay_between_cycles > 0:
                        await asyncio.sleep(delay_between_cycles)

                # Блочная задержка
                if chunk_size > 0 and chunk_delay > 0 and chats_in_chunk >= chunk_size:
                    logger.info(f"📦 {acc['phone']}: блок завершен, пауза {chunk_delay} сек")
                    await asyncio.sleep(chunk_delay)
                    chats_in_chunk = 0
                elif delay_min > 0:
                    await asyncio.sleep(random.randint(delay_min, delay_max))

        except Exception as e:
            logger.error(f"Ошибка в рассылке аккаунта {acc['phone']}: {e}")
        finally:
            acc['sent'] = local_sent
            acc['errors'] = local_errors
            db.update_history(acc['history_id'], local_sent, local_errors, loops, 'completed')
            broadcast_manager.remove(preset_id, acc['id'])
            logger.info(f"📊 {acc['phone']}: отправлено {local_sent}/{total_assigned}, ошибок {local_errors}")

    async def _process_account_sequential_round_robin(self, acc, assigned_chats, preset,
                                                      delay_min, delay_max, duration_seconds,
                                                      chunk_size, chunk_delay, start_time):
        """Последовательная обработка для круговой рассылки"""
        if not assigned_chats:
            return

        total_assigned = len(assigned_chats)
        chat_index = 0
        local_sent = 0
        local_errors = 0
        chats_in_chunk = 0

        while chat_index < total_assigned and time.time() - start_time < duration_seconds:

            chat = assigned_chats[chat_index]
            chat_index += 1

            success, error = await self.send_message(acc['client'], chat[2], preset, acc['phone'])

            if success:
                local_sent += 1
                logger.info(f"✅ {acc['phone']} → {chat[3]} ({chat_index}/{total_assigned})")
            else:
                local_errors += 1
                logger.error(f"❌ {acc['phone']} → {chat[3]}: {error}")

            chats_in_chunk += 1

            # Блочная задержка
            if chunk_size > 0 and chunk_delay > 0 and chats_in_chunk >= chunk_size:
                logger.info(f"📦 {acc['phone']}: блок завершен, пауза {chunk_delay} сек")
                await asyncio.sleep(chunk_delay)
                chats_in_chunk = 0
            elif delay_min > 0:
                await asyncio.sleep(random.randint(delay_min, delay_max))

        acc['sent'] = local_sent
        acc['errors'] = local_errors
        logger.info(f"📊 {acc['phone']}: отправлено {local_sent}/{total_assigned}, ошибок {local_errors}")

    async def _process_account_parallel_round_robin(self, acc, assigned_chats, preset,
                                                    parallel_chats, delay_min, delay_max, duration_seconds,
                                                    chunk_size, chunk_delay, start_time):
        """Параллельная обработка для круговой рассылки"""
        if not assigned_chats:
            return

        total_assigned = len(assigned_chats)
        chat_index = 0
        local_sent = 0
        local_errors = 0
        chats_in_chunk = 0

        while chat_index < total_assigned and time.time() - start_time < duration_seconds:

            remaining = total_assigned - chat_index
            wave_size = min(parallel_chats, remaining)
            wave_chats = assigned_chats[chat_index:chat_index + wave_size]
            chat_index += wave_size

            # Параллельная отправка
            tasks = []
            for chat in wave_chats:
                task = self._send_message_safe(acc['client'], chat[2], preset, acc['phone'])
                tasks.append(task)

            results = await asyncio.gather(*tasks, return_exceptions=True)

            for idx, result in enumerate(results):
                if isinstance(result, Exception):
                    local_errors += 1
                    logger.error(f"❌ {acc['phone']} → {wave_chats[idx][3]}: {result}")
                else:
                    local_sent += 1
                    logger.info(f"✅ {acc['phone']} → {wave_chats[idx][3]}")

            chats_in_chunk += wave_size

            # Блочная задержка
            if chunk_size > 0 and chunk_delay > 0 and chats_in_chunk >= chunk_size:
                logger.info(f"📦 {acc['phone']}: блок завершен, пауза {chunk_delay} сек")
                await asyncio.sleep(chunk_delay)
                chats_in_chunk = 0
            elif delay_min > 0:
                await asyncio.sleep(random.randint(delay_min, delay_max))

        acc['sent'] = local_sent
        acc['errors'] = local_errors
        logger.info(f"📊 {acc['phone']}: отправлено {local_sent}/{total_assigned}, ошибок {local_errors}")




client_manager = ClientManager()


# ==================== КЛАВИАТУРЫ ====================

def add_account_method_keyboard():
    """Клавиатура выбора способа добавления аккаунта"""
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="📷 QR-код (без API)", callback_data="add_method_qr"),
        InlineKeyboardButton(text="📱 По номеру телефона", callback_data="add_method_phone")
    )
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_add_method"))
    return kb.as_markup()


def preset_menu_keyboard(preset_id):
    """Клавиатура меню пресета с кнопкой круговой рассылки"""
    # Получаем статус круговой рассылки
    round_robin_enabled = db.get_preset_round_robin(preset_id)
    rr_button_text = "🔄 ✅ Круговая рассылка (Вкл)" if round_robin_enabled else "🔄 ❌ Круговая рассылка (Выкл)"

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✏️ Изменить название", callback_data=f"edit_name_{preset_id}"),
        InlineKeyboardButton(text="🔄 Изменить тип", callback_data=f"change_type_{preset_id}")
    )
    kb.row(
        InlineKeyboardButton(text="⏱ Задержка", callback_data=f"edit_delay_{preset_id}"),
        InlineKeyboardButton(text="⏳ Длительность", callback_data=f"edit_duration_{preset_id}"),
        InlineKeyboardButton(text="🔄 Задержка между циклами", callback_data=f"edit_cycle_delay_{preset_id}")
    )
    kb.row(
        InlineKeyboardButton(text="⚙️ Расширенные настройки", callback_data=f"advanced_settings_{preset_id}")
    )
    kb.row(
        InlineKeyboardButton(text=rr_button_text, callback_data=f"toggle_round_robin_{preset_id}")  # НОВАЯ КНОПКА
    )
    kb.row(
        InlineKeyboardButton(text="📋 Чаты", callback_data=f"view_chats_{preset_id}"),
        InlineKeyboardButton(text="➕ Добавить чат", callback_data=f"add_chat_menu_{preset_id}")
    )
    kb.row(
        InlineKeyboardButton(text="📂 Из папки", callback_data=f"from_folder_{preset_id}"),
        InlineKeyboardButton(text="🔄 Обновить пересланное", callback_data=f"update_forwarded_{preset_id}")
    )
    kb.row(
        InlineKeyboardButton(text="🚀 Запустить", callback_data=f"run_preset_{preset_id}"),
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"delete_preset_{preset_id}")
    )
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_presets"))
    return kb.as_markup()


def main_keyboard():
    kb = [
        [KeyboardButton(text="➕ Добавить аккаунт"), KeyboardButton(text="👤 Аккаунты")],
        [KeyboardButton(text="📦 Пресеты"), KeyboardButton(text="🚀 Активные рассылки")],
        [KeyboardButton(text="📊 Статус"), KeyboardButton(text="📈 Статистика")],
        [KeyboardButton(text="⚠️ Ошибки чатов")]  # ← НОВАЯ КНОПКА
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


def cancel_keyboard():
    kb = [[KeyboardButton(text="❌ Отмена")]]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


def content_type_keyboard():
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="📝 Текст", callback_data="content_text"),
        InlineKeyboardButton(text="🖼 Фото", callback_data="content_photo")
    )
    kb.row(
        InlineKeyboardButton(text="🎬 Видео", callback_data="content_video"),
        InlineKeyboardButton(text="📄 Документ", callback_data="content_document")
    )
    kb.row(
        InlineKeyboardButton(text="🔄 Переслать из чата", callback_data="content_forward"),
        InlineKeyboardButton(text="📎 Переслать боту", callback_data="content_forwarded")
    )
    return kb.as_markup()


# ==================== КОМАНДЫ ДЛЯ УПРАВЛЕНИЯ АДМИНИСТРАТОРАМИ ====================

# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ДЛЯ QR ====================

async def check_qr_auth(user_id: int, chat_id: int):
    """Фоновая проверка статуса QR авторизации"""
    await asyncio.sleep(2)

    if user_id not in client_manager.pending_qr_logins:
        return

    data = client_manager.pending_qr_logins[user_id]
    client = data["client"]
    qr_login = data["qr_login"]
    session_file = data["session_file"]

    try:
        # Ждем авторизацию (таймаут 120 секунд)
        result, account_id, phone, first_name, username = await client_manager.check_qr_status(
            qr_login, client, user_id, session_file
        )

        if result == "success":
            # Успешная авторизация
            await bot.send_message(
                chat_id,
                f"✅ **Аккаунт успешно добавлен!**\n\n"
                f"📱 **Номер:** `{phone}`\n"
                f"👤 **Имя:** {first_name}\n"
                f"🔗 **Username:** @{username}\n"
                f"🆔 **ID:** {account_id}\n\n"
                f"🎉 Аккаунт готов к использованию!",
                parse_mode=None,
                reply_markup=main_keyboard()
            )
            # Очищаем данные
            if user_id in client_manager.pending_qr_logins:
                del client_manager.pending_qr_logins[user_id]

        elif result == "need_password":
            # Требуется пароль 2FA - данные уже сохранены в pending_2fa
            await bot.send_message(
                chat_id,
                "🔐 **Требуется пароль двухфакторной аутентификации**\n\n"
                "На этом аккаунте включена 2FA.\n"
                "Введите пароль (или нажмите 'Отмена'):",
                reply_markup=cancel_keyboard()
            )
            return

        elif result == "waiting":
            # Продолжаем ждать (запускаем проверку снова через 5 секунд)
            asyncio.create_task(check_qr_auth(user_id, chat_id))
            return

        elif result == "timeout":
            # Таймаут
            await bot.send_message(
                chat_id,
                "⏰ **Время ожидания истекло!**\n\n"
                "QR код устарел. Пожалуйста, попробуйте снова.\n\n"
                "💡 **Совет:** Убедитесь, что:\n"
                "• У вас установлен Telegram на телефоне\n"
                "• Вы сканируете код в Настройках → Устройства\n"
                "• Код сканируется в течение 2 минут",
                reply_markup=main_keyboard()
            )
            # Очищаем данные
            if user_id in client_manager.pending_qr_logins:
                try:
                    await client.disconnect()
                except:
                    pass
                del client_manager.pending_qr_logins[user_id]

        else:
            # Ошибка
            await bot.send_message(
                chat_id,
                f"❌ **Ошибка авторизации:** {result}\n\nПопробуйте снова.",
                reply_markup=main_keyboard()
            )
            # Очищаем данные
            if user_id in client_manager.pending_qr_logins:
                try:
                    await client.disconnect()
                except:
                    pass
                del client_manager.pending_qr_logins[user_id]

    except Exception as e:
        logger.error(f"Ошибка при проверке QR: {e}")
        await bot.send_message(
            chat_id,
            f"❌ **Ошибка авторизации:** {str(e)[:200]}\n\nПопробуйте снова.",
            reply_markup=main_keyboard()
        )
        if user_id in client_manager.pending_qr_logins:
            try:
                await client_manager.pending_qr_logins[user_id]["client"].disconnect()
            except:
                pass
            del client_manager.pending_qr_logins[user_id]


# ==================== ИЗМЕНЕНИЕ НАЗВАНИЯ ПРЕСЕТА ====================
@dp.callback_query(lambda c: c.data.startswith("edit_name_"))
async def edit_preset_name(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    preset = db.get_preset(preset_id)

    if not preset:
        await query.message.edit_text("❌ Пресет не найден")
        return

    await state.update_data(edit_preset_id=preset_id)
    await query.message.edit_text(
        f"✏️ **Изменение названия пресета**\n\n"
        f"Текущее название: {preset[1]}\n\n"
        f"Введите новое название:"
    )
    await state.set_state(PresetEdit.waiting_for_new_name)


@dp.message(PresetEdit.waiting_for_new_name)
async def process_new_preset_name(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    new_name = message.text.strip()
    if not new_name:
        await message.answer("❌ Название не может быть пустым!")
        return

    data = await state.get_data()
    preset_id = data['edit_preset_id']

    db.update_preset_name(preset_id, new_name)
    await state.clear()

    await message.answer(f"✅ **Название пресета изменено!**\n\nНовое название: {new_name}")

    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(message, preset)


# ==================== ИЗМЕНЕНИЕ ТИПА КОНТЕНТА ====================
@dp.callback_query(lambda c: c.data.startswith("change_type_"))
async def change_preset_type(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    await state.update_data(edit_preset_id=preset_id)

    # Получаем текущий тип контента
    preset = db.get_preset(preset_id)
    current_type = preset[2] if preset else 'text'

    type_names = {
        'text': '📝 Текст',
        'photo': '🖼 Фото',
        'video': '🎬 Видео',
        'document': '📄 Документ',
        'forward': '🔄 Переслать из чата',
        'forwarded': '📎 Переслать боту'
    }

    await query.message.edit_text(
        f"📦 **Изменение типа контента**\n\n"
        f"Текущий тип: {type_names.get(current_type, current_type)}\n\n"
        f"**Выберите новый тип контента:**\n\n"
        f"• 📝 Текст - простое текстовое сообщение\n"
        f"• 🖼 Фото - отправка фото с подписью\n"
        f"• 🎬 Видео - отправка видео с подписью\n"
        f"• 📄 Документ - отправка документа\n"
        f"• 🔄 Переслать из чата - пересылка последнего сообщения из другого чата\n"
        f"• 📎 Переслать боту - перешлите любое сообщение боту для рассылки",
        reply_markup=content_type_keyboard()
    )
    await state.set_state(PresetEdit.waiting_for_new_content_type)


@dp.callback_query(lambda c: c.data.startswith("content_"), PresetEdit.waiting_for_new_content_type)
async def edit_preset_content_type(query: CallbackQuery, state: FSMContext):
    content_type = query.data.split("_")[1]
    data = await state.get_data()
    preset_id = data['edit_preset_id']
    await state.update_data(new_content_type=content_type, edit_preset_id=preset_id)

    # Словарь для отображения типов
    type_names = {
        'text': 'текст',
        'photo': 'фото',
        'video': 'видео',
        'document': 'документ',
        'forward': 'пересылку из чата',
        'forwarded': 'пересланное сообщение'
    }

    if content_type == 'forward':
        await query.message.edit_text(
            "🔄 **Введите username или ID чата, из которого будет пересылаться сообщение:**\n\n"
            "Например: @channel_name или -1001234567890\n\n"
            "Будет переслано последнее сообщение из этого чата\n\n"
            "❗️ Убедитесь, что аккаунт имеет доступ к этому чату"
        )
        await state.set_state(PresetEdit.waiting_for_forward_from)

    elif content_type == 'forwarded':
        await query.message.edit_text(
            "📎 **Перешлите сообщение, которое нужно рассылать:**\n\n"
            "Просто перешлите любое сообщение (текст, фото, видео) в этот чат\n\n"
            "Сообщение будет сохранено и использовано для рассылки"
        )
        await state.set_state(PresetEdit.waiting_for_forwarded)

    elif content_type in ['photo', 'video', 'document']:
        await query.message.edit_text(
            f"📎 **Отправьте {type_names[content_type]} файл:**\n\n"
            "Просто отправьте файл в этот чат\n\n"
            "Также можно добавить подпись к файлу"
        )
        await state.set_state(PresetEdit.waiting_for_media_or_text)

    else:  # text
        await query.message.edit_text(
            "📝 **Введите новый текст сообщения:**\n\n"
            "Поддерживается форматирование:\n"
            "**жирный** __курсив__ ~~зачеркнутый~~ `моноширинный`\n"
            "Ссылки автоматически определяются\n\n"
            "❗️ Старое содержимое будет заменено"
        )
        await state.set_state(PresetEdit.waiting_for_media_or_text)

    await query.answer()


# Универсальный обработчик для текста и медиа

@dp.message(PresetCreation.duration)
async def preset_duration(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        duration = int(message.text) if message.text.strip() else 60
        await state.update_data(duration=duration)

        await message.answer(
            "⏱ **Задержка между циклами (в секундах):**\n\n"
            "Введите задержку между завершением одного полного цикла рассылки\n"
            "и началом следующего.\n"
            "0 - без задержки (по умолчанию)\n\n"
            "Введите число:"
        )
        await state.set_state(PresetCreation.delay_between_cycles)
    except ValueError:
        await message.answer("❌ Введите число")


@dp.message(PresetCreation.delay_between_cycles)
async def preset_cycle_delay(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        delay_between_cycles = int(message.text) if message.text.strip() else 0
        data = await state.get_data()

        if 'preset_id' in data:
            preset_id = data['preset_id']
            db.update_preset_delays(preset_id, data['delay_min'], data['delay_max'])
            db.update_preset_duration(preset_id, data['duration'])
            db.update_preset_cycle_delay(preset_id, delay_between_cycles)
            if 'name' in data:
                db.update_preset_name(preset_id, data['name'])
        else:
            preset_id = db.add_preset(
                name=data['name'],
                content_type=data.get('content_type', 'text'),
                message_text=data.get('message_text', ''),
                media_path=data.get('media_path'),
                delay_min=data['delay_min'],
                delay_max=data['delay_max'],
                duration=data['duration'],
                forward_from=data.get('forward_from'),
                is_formatted=data.get('is_formatted', False),
                forwarded_data=data.get('forwarded_data'),
                delay_between_cycles=delay_between_cycles
            )

        await state.clear()

        await message.answer(
            f"✅ **Пресет создан!**\n\n"
            f"Название: {data['name']}\n"
            f"Тип: {data.get('content_type', 'text')}\n"
            f"Задержка: {data.get('delay_min', 5)}-{data.get('delay_max', 10)} сек\n"
            f"Длительность: {data['duration']} мин\n"
            f"Задержка между циклами: {delay_between_cycles} сек\n",
            reply_markup=main_keyboard()
        )
    except ValueError:
        await message.answer("❌ Введите число")


@dp.message(PresetEdit.waiting_for_media_or_text)
async def process_media_or_text(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    preset_id = data.get('edit_preset_id')
    new_content_type = data.get('new_content_type')

    if not preset_id:
        await message.answer("❌ Ошибка: пресет не найден")
        await state.clear()
        return

    type_names = {
        'text': 'текст',
        'photo': 'фото',
        'video': 'видео',
        'document': 'документ',
        'forward': 'пересылку',
        'forwarded': 'пересланное сообщение'
    }

    # Если это текст
    if message.text and not message.photo and not message.video and not message.document:
        db.update_preset_content_type(preset_id, new_content_type)
        db.update_preset_text(preset_id, message.text)
        db.update_preset_media(preset_id, None)
        db.update_preset_forwarded_data(preset_id, None)
        db.update_preset_forward_from(preset_id, None)
        await state.clear()
        await message.answer(
            f"✅ **Пресет обновлен!**\n\n"
            f"Тип контента: {type_names.get(new_content_type, new_content_type)}\n"
            f"Текст: {message.text[:100]}..."
        )

    # Если это медиа
    elif message.photo or message.video or message.document:
        if message.photo:
            file = message.photo[-1]
            file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}.jpg"
            media_type = 'photo'
        elif message.video:
            file = message.video
            file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}.mp4"
            media_type = 'video'
        else:
            file = message.document
            file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}_{file.file_name}"
            media_type = 'document'

        os.makedirs("media", exist_ok=True)
        await bot.download(file, file_path)

        db.update_preset_content_type(preset_id, new_content_type)
        db.update_preset_media(preset_id, file_path)
        db.update_preset_text(preset_id, message.caption or "")
        db.update_preset_forwarded_data(preset_id, None)
        db.update_preset_forward_from(preset_id, None)
        await state.clear()
        await message.answer(
            f"✅ **Пресет обновлен!**\n\n"
            f"Тип контента: {type_names.get(media_type, media_type)}\n"
            f"Медиа сохранено\n"
            f"{'📝 Подпись: ' + message.caption[:100] + '...' if message.caption else '📝 Без подписи'}"
        )
    else:
        await message.answer("❌ Отправьте текст, фото, видео или документ")
        return

    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(message, preset)


# qr auto

@dp.message(F.text, lambda m: m.from_user.id in client_manager.pending_2fa)
async def process_qr_2fa(message: Message, state: FSMContext):
    """Обработка ввода пароля 2FA для QR-входа"""
    user_id = message.from_user.id

    if user_id not in client_manager.pending_2fa:
        return

    password = message.text.strip()
    if password == "❌ Отмена":
        # Очищаем данные
        if user_id in client_manager.pending_2fa:
            try:
                await client_manager.pending_2fa[user_id]["client"].disconnect()
            except:
                pass
            del client_manager.pending_2fa[user_id]
        if user_id in client_manager.pending_qr_logins:
            del client_manager.pending_qr_logins[user_id]
        await message.answer("❌ Отменено", reply_markup=main_keyboard())
        return

    await message.answer("🔄 **Проверка пароля...**")

    try:
        # Завершаем авторизацию с паролем
        success, result, phone, first_name, username = await client_manager.complete_qr_2fa(
            user_id, password
        )

        if success:
            # Успешная авторизация
            await message.answer(
                f"✅ **Аккаунт успешно добавлен!**\n\n"
                f"📱 **Номер:** `{phone}`\n"
                f"👤 **Имя:** {first_name}\n"
                f"🔗 **Username:** @{username}\n"
                f"🆔 **ID:** {result}\n\n"
                f"🎉 Аккаунт готов к использованию!",
                parse_mode=None,
                reply_markup=main_keyboard()
            )
            # Очищаем pending_qr_logins если есть
            if user_id in client_manager.pending_qr_logins:
                del client_manager.pending_qr_logins[user_id]
        else:
            # Ошибка
            await message.answer(
                f"❌ **Неверный пароль!**\n\nОшибка: {result}\n\nПопробуйте снова или нажмите 'Отмена'.",
                reply_markup=cancel_keyboard()
            )

    except Exception as e:
        logger.error(f"Ошибка ввода 2FA: {e}")
        await message.answer(
            f"❌ **Ошибка:** {str(e)[:200]}\n\nПопробуйте снова или нажмите 'Отмена'.",
            reply_markup=cancel_keyboard()
        )


# Обработчик для forward_from (пересылка из чата)
@dp.message(PresetEdit.waiting_for_forward_from)
async def edit_preset_forward_from(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    preset_id = data['edit_preset_id']
    forward_from = message.text.strip()
    new_content_type = data.get('new_content_type', 'forward')

    db.update_preset_content_type(preset_id, new_content_type)
    db.update_preset_forward_from(preset_id, forward_from)
    db.update_preset_text(preset_id, None)
    db.update_preset_media(preset_id, None)
    db.update_preset_forwarded_data(preset_id, None)

    await state.clear()
    await message.answer(
        f"✅ **Пресет обновлен!**\n\n"
        f"Тип контента: Пересылка из чата\n"
        f"Источник: {forward_from}\n\n"
        f"❗️ Будет пересылаться последнее сообщение из указанного чата"
    )

    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(message, preset)


# Обработчик для forwarded (пересланное сообщение)
@dp.message(PresetEdit.waiting_for_forwarded)
async def process_new_forwarded(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    preset_id = data.get('edit_preset_id')
    new_content_type = data.get('new_content_type')

    if new_content_type:
        db.update_preset_content_type(preset_id, new_content_type)

    success, forwarded_data = await client_manager.save_forwarded_message(message, preset_id)

    if not success:
        await message.answer(f"❌ Ошибка сохранения сообщения: {forwarded_data}")
        await state.clear()
        return

    db.update_preset_text(preset_id, None)
    db.update_preset_media(preset_id, None)
    db.update_preset_forward_from(preset_id, None)

    await state.clear()

    media_info = "📎 Есть медиа" if forwarded_data['has_media'] else "📎 Без медиа"
    text_preview = forwarded_data['text'][:100] + "..." if forwarded_data['text'] else "Нет текста"

    await message.answer(
        f"✅ **Пресет обновлен!**\n\n"
        f"Тип контента: Пересланное сообщение\n"
        f"📝 Текст: {text_preview}\n"
        f"{media_info}"
    )

    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(message, preset)


# ===================================================================================
@dp.message(Command("getid"))
async def get_id(message: Message):
    await message.answer(
        f"🆔 **Ваш Telegram ID:** `{message.from_user.id}`\n\n👤 **Имя:** {message.from_user.first_name}\n🔗 **Username:** @{message.from_user.username if message.from_user.username else 'нет'}",
        parse_mode=None)


@dp.message(Command("add_admin"))
async def add_admin(message: Message):
    user_id = message.from_user.id
    if access_manager.get_role(user_id) != "owner":
        await message.answer("❌ Только владелец может добавлять администраторов!")
        return
    args = message.text.split(maxsplit=2)
    if len(args) < 3:
        await message.answer("❌ **Формат:**\n/add_admin <user_id> <имя>\n\nПример: /add_admin 123456789 Друг")
        return
    try:
        new_user_id = int(args[1])
        name = args[2]
        success, msg = access_manager.add_admin(new_user_id, name, user_id)
        if success:
            await message.answer(f"✅ **Администратор добавлен!**\n\n🆔 ID: `{new_user_id}`\n👤 Имя: {name}")
            try:
                await bot.send_message(new_user_id,
                                       f"🎉 **Вас добавили в администраторы бота!**\n\n👤 Добавил: {access_manager.get_name(user_id)}")
            except:
                pass
        else:
            await message.answer(f"❌ {msg}")
    except ValueError:
        await message.answer("❌ Неверный формат ID.")


@dp.message(Command("remove_admin"))
async def remove_admin(message: Message):
    user_id = message.from_user.id
    if access_manager.get_role(user_id) != "owner":
        await message.answer("❌ Только владелец может удалять администраторов!")
        return
    args = message.text.split()
    if len(args) < 2:
        await message.answer("❌ Формат: /remove_admin <user_id>")
        return
    try:
        remove_user_id = int(args[1])
        if remove_user_id == user_id:
            await message.answer("❌ Нельзя удалить самого себя!")
            return
        success, msg = access_manager.remove_admin(remove_user_id)
        if success:
            await message.answer(f"✅ {msg}")
            try:
                await bot.send_message(remove_user_id,
                                       f"⚠️ **Вас удалили из администраторов бота!**\n\n👤 Удалил: {access_manager.get_name(user_id)}")
            except:
                pass
        else:
            await message.answer(f"❌ {msg}")
    except ValueError:
        await message.answer("❌ Неверный формат ID.")


@dp.message(Command("admins"))
async def list_admins(message: Message):
    user_id = message.from_user.id
    if not access_manager.is_allowed(user_id):
        await message.answer("❌ Нет доступа!")
        return
    admins = access_manager.get_admins_list()
    if not admins:
        await message.answer("📋 Список администраторов пуст.")
        return
    text = "👥 **Список администраторов:**\n\n"
    for admin in admins:
        role_emoji = "👑" if admin["role"] == "owner" else "👤"
        added_by = access_manager.get_name(admin["added_by"]) if admin["added_by"] else "-"
        added_at = admin["added_at"].strftime('%d.%m.%Y') if admin["added_at"] else "-"
        text += f"{role_emoji} **{admin['name']}**\n   🆔 ID: `{admin['id']}`\n   📅 Добавлен: {added_at}\n   👤 Добавил: {added_by}\n\n"
    await message.answer(text, parse_mode=None)


# ==================== СТАРТ ====================
@dp.message(Command("start"))
async def cmd_start(message: Message):
    user_data = user_manager.get_user(message.from_user.id)
    if not user_data:
        user_data = user_manager.create_or_update(
            message.from_user.id,
            message.from_user.first_name,
            message.from_user.username
        )

    # Проверяем подписку
    is_verified, _ = await subscription_checker.verify_user(user_data, force_check=True)

    # Если админ - показываем меню
    if user_data.is_admin or user_data.role == 'owner':
        role_text = "владелец" if user_data.role == "owner" else "администратор"
        await message.answer(
            f"🚀 **Бот для рассылок**\n\n👋 Привет, {user_data.first_name}!\n🔑 Роль: {role_text}",
            parse_mode=None,
            reply_markup=main_keyboard()
        )
        return

    # Если не подписан - показываем только кнопки подписки, БЕЗ МЕНЮ
    if not is_verified:
        text = "🔒 **Для доступа подпишитесь:**\n\n"
        for channel in REQUIRED_CHANNELS:
            text += f"• [{channel}](https://t.me/{channel.lstrip('@')})\n"
        text += "\n✅ После подписки нажмите **Проверить подписку**"
        await message.answer(
            text,
            parse_mode=None,
            reply_markup=subscription_checker.get_subscription_keyboard(),
            disable_web_page_preview=True
        )
        return

    # Если подписан - показываем меню
    await message.answer(
        f"🚀 **Бот для рассылок**\n\n👋 Привет, {user_data.first_name}!\n✅ Подписка подтверждена",
        parse_mode=None,
        reply_markup=main_keyboard()
    )


# ==================== ДОБАВЛЕНИЕ АККАУНТА ====================

@dp.callback_query(lambda c: c.data.startswith("edit_cycle_delay_"))
async def edit_cycle_delay(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[3])
    await state.update_data(edit_id=preset_id)
    await query.message.edit_text(
        "⏱ **Введите задержку между циклами (в секундах):**\n\n"
        "0 - без задержки\n\n"
        "Введите число:"
    )
    await state.set_state(PresetEdit.waiting_for_cycle_delay)


@dp.message(PresetEdit.waiting_for_cycle_delay)
async def process_cycle_delay(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        delay = int(message.text)
        if delay < 0:
            await message.answer("❌ Задержка не может быть отрицательной!")
            return

        data = await state.get_data()
        db.update_preset_cycle_delay(data['edit_id'], delay)
        await state.clear()

        preset = db.get_preset(data['edit_id'])
        if preset:
            await preset_menu_display(message, preset)
    except ValueError:
        await message.answer("❌ Введите число")


# ==================== ДОБАВЛЕНИЕ АККАУНТА (ВЫБОР СПОСОБА) ====================

@dp.message(F.text == "➕ Добавить аккаунт")
async def add_account_start(message: Message, state: FSMContext):
    """Начало добавления аккаунта - показываем выбор способа"""
    await state.clear()
    await message.answer(
        "📱 **Выберите способ добавления аккаунта:**\n\n"
        "• 📷 **QR-код** - быстро, без ввода API и номера\n"
        "• 📱 **По номеру** - классический способ (нужен API ID/Hash)",
        reply_markup=add_account_method_keyboard()
    )


@dp.message(AccountAuth.phone)
async def process_phone(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    phone = message.text.strip()
    if not re.match(r'^\+?\d{10,15}$', phone):
        await message.answer("❌ Неверный формат номера")
        return

    existing = db.get_account_by_phone(phone)
    if existing:
        await message.answer(
            "❌ **Аккаунт с таким номером уже существует!**\n\n"
            "Пожалуйста, используйте другой номер или удалите существующий аккаунт.")
        return

    data = await state.get_data()
    session_file = f"{phone.replace('+', '')}.session"
    proxy_string = data.get('proxy_string')  # Получаем прокси из state

    # Парсим прокси
    proxy_dict = ProxyManager.parse_proxy_string(proxy_string) if proxy_string else None

    # Создаем клиент С ПРОКСИ для авторизации
    from telethon.network.connection.tcpabridged import ConnectionTcpAbridged

    if proxy_dict:
        logger.info(f"🔐 Авторизация {phone} через прокси: {proxy_dict.get('addr')}:{proxy_dict.get('port')}")
        client = TelegramClient(
            f"sessions/{session_file}",
            data['api_id'],
            data['api_hash'],
            connection=ConnectionTcpAbridged,
            proxy=proxy_dict
        )
    else:
        logger.info(f"🌐 Авторизация {phone} без прокси")
        client = TelegramClient(f"sessions/{session_file}", data['api_id'], data['api_hash'])

    await client.connect()

    try:
        await client.send_code_request(phone)
        await state.update_data(
            phone=phone,
            session_file=session_file,
            client=client,
            proxy_string=proxy_string
        )
        await message.answer("Введите код из Telegram:")
        await state.set_state(AccountAuth.code)
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")
        await state.clear()


@dp.callback_query(lambda c: c.data == "add_method_phone")
async def add_account_phone_method(query: CallbackQuery, state: FSMContext):
    """Обработка выбора входа по номеру телефона"""
    await query.answer()

    # Получаем прокси из состояния (сохраненный ранее)
    data = await state.get_data()
    proxy_string = data.get('auth_proxy') or data.get('proxy_string')

    # Удаляем сообщение с выбором метода
    await query.message.delete()

    # Сохраняем прокси для следующего шага
    await state.update_data(proxy_string=proxy_string)
    await state.set_state(AccountAuth.api_id)

    # Формируем сообщение с информацией о прокси
    proxy_info = ""
    if proxy_string:
        # Извлекаем хост прокси для отображения
        proxy_host = proxy_string.split('@')[-1].split(':')[0] if '@' in proxy_string else "установлен"
        proxy_info = f"🔐 **Прокси:** {proxy_host}\n\n"
    else:
        proxy_info = "🌐 **Прокси не используется**\n\n"

    # Отправляем сообщение с запросом API ID
    await query.message.answer(
        f"📱 **Добавление аккаунта по номеру телефона**\n\n"
        f"{proxy_info}"
        f"Вам понадобятся API ID и API Hash\n"
        f"📌 Получить их можно на: https://my.telegram.org/apps\n\n"
        f"**Введите API ID (число):**",
        reply_markup=cancel_keyboard()
    )


@dp.message(Command("test_proxy_send"))
async def test_proxy_send(message: Message):
    """Отправляет тестовое сообщение через прокси для проверки"""
    user_id = message.from_user.id
    if not access_manager.is_allowed(user_id):
        await message.answer("❌ Нет доступа!")
        return

    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer(
            "❌ Формат: /test_proxy_send <текст>\nПример: /test_proxy_send Привет, это тест через прокси")
        return

    test_text = args[1]

    accounts = db.get_accounts()
    if not accounts:
        await message.answer("📭 Нет аккаунтов")
        return

    kb = InlineKeyboardBuilder()
    for acc in accounts:
        proxy_icon = "🔐" if acc[6] else "🌐"
        kb.row(InlineKeyboardButton(
            text=f"{proxy_icon} {acc[1]}",
            callback_data=f"test_send_{acc[0]}_{message.chat.id}_{test_text[:50]}"
        ))

    await message.answer(
        f"📤 **Выберите аккаунт для отправки тестового сообщения:**\n\n"
        f"📝 Текст: {test_text[:100]}\n\n"
        f"🔐 - с прокси\n🌐 - без прокси",
        reply_markup=kb.as_markup()
    )


@dp.callback_query(lambda c: c.data.startswith("test_send_"))
async def execute_test_send(query: CallbackQuery):
    await query.answer("🔄 Отправляю...")

    parts = query.data.split("_")
    account_id = int(parts[2])
    target_chat_id = int(parts[3])
    test_text = "_".join(parts[4:]) if len(parts) > 4 else "Тестовое сообщение"

    account = db.get_account(account_id)
    if not account:
        await query.message.edit_text("❌ Аккаунт не найден")
        return

    proxy_string = account[6] if len(account) > 6 else None

    status_msg = await query.message.edit_text(
        f"🔄 **Отправка тестового сообщения...**\n\n"
        f"📱 Аккаунт: {account[1]}\n"
        f"{'🔐 Прокси: ' + (proxy_string.split('@')[-1].split(':')[0] if '@' in proxy_string else 'установлен') if proxy_string else '🌐 Прямое подключение'}\n"
        f"📝 Текст: {test_text[:50]}\n\n"
        f"⏳ Подключаюсь..."
    )

    start_time = time.time()

    client = await client_manager.get_client(
        account[1], account[2], account[3], account[4],
        account[5] if len(account) > 5 else None,
        proxy_string
    )

    if not client:
        await status_msg.edit_text(f"❌ Не удалось подключиться к аккаунту {account[1]}")
        return

    try:
        # Отправляем сообщение
        entity = await client.get_entity(target_chat_id)
        await client.send_message(entity,
                                  f"🧪 **Тест прокси**\n\n{test_text}\n\n⏱ Время отправки: {datetime.now().strftime('%H:%M:%S')}")

        elapsed = time.time() - start_time

        # Получаем IP, который видит Telegram
        from telethon.tl.functions.account import GetAuthorizationsRequest
        auths = await client(GetAuthorizationsRequest())
        current_ip = "Неизвестно"
        for auth in auths.authorizations:
            if auth.current:
                current_ip = auth.ip
                break

        result_text = f"✅ **Сообщение отправлено!**\n\n"
        result_text += f"📱 Аккаунт: {account[1]}\n"
        result_text += f"⏱ Время отправки: {elapsed:.2f} сек\n"

        if proxy_string:
            proxy_ip = proxy_string.split('@')[-1].split(':')[0] if '@' in proxy_string else "установлен"
            result_text += f"🔐 Прокси: {proxy_ip}\n"
            result_text += f"📡 Telegram видит IP: {current_ip}\n\n"

            if current_ip == proxy_ip or current_ip in proxy_string:
                result_text += f"✅ **Прокси РАБОТАЕТ!** Telegram видит IP прокси."
            else:
                result_text += f"⚠️ **Прокси НЕ РАБОТАЕТ!**\n"
                result_text += f"   Telegram видит IP: {current_ip}\n"
                result_text += f"   А должен видеть: {proxy_ip}"
        else:
            result_text += f"🌐 Прокси не используется\n"
            result_text += f"📡 Telegram видит ваш реальный IP: {current_ip}"

        await status_msg.edit_text(result_text, parse_mode=None)

    except Exception as e:
        await status_msg.edit_text(f"❌ Ошибка: {str(e)[:300]}")

@dp.callback_query(lambda c: c.data == "add_method_qr")
async def add_account_qr_method(query: CallbackQuery, state: FSMContext):
    """Обработка выбора QR-кода"""
    await query.answer()
    await state.clear()

    # Удаляем сообщение с выбором метода
    await query.message.delete()

    # Отправляем сообщение о начале генерации QR
    status_msg = await query.message.answer(
        "📱 **Добавление аккаунта через QR код**\n\n"
        "1️⃣ Я сгенерирую QR код\n"
        "2️⃣ Откройте Telegram на телефоне\n"
        "3️⃣ Перейдите в Настройки → Устройства → Сканировать QR код\n"
        "4️⃣ Отсканируйте код\n\n"
        "⚠️ **Важно:** У вас должен быть установлен Telegram на телефоне\n\n"
        "🔄 Генерирую QR код...",
        reply_markup=cancel_keyboard()
    )

    try:
        # Создаем клиент для QR авторизации
        client, session_file = await client_manager.create_qr_client(query.from_user.id)

        # Генерируем QR код
        qr_image, qr_login = await client_manager.generate_qr_code(client)

        # Отправляем QR код пользователю
        photo = BufferedInputFile(qr_image, filename="qr.png")
        await query.message.answer_photo(
            photo,
            caption="📱 **Отсканируйте QR код в приложении Telegram**\n\n"
                    "1. Откройте Telegram на телефоне\n"
                    "2. Настройки → Устройства\n"
                    "3. Нажмите 'Сканировать QR код'\n"
                    "4. Наведите камеру на этот код\n\n"
                    "⏳ **После сканирования аккаунт автоматически добавится**\n"
                    "🕐 Время ожидания: 2 минуты\n\n"
                    "❌ Для отмены нажмите 'Отмена'"
        )

        # Сохраняем информацию для проверки
        client_manager.pending_qr_logins[query.from_user.id] = {
            "client": client,
            "qr_login": qr_login,
            "session_file": session_file,
            "message_id": status_msg.message_id
        }

        # Запускаем проверку статуса в фоне
        asyncio.create_task(check_qr_auth(query.from_user.id, query.message.chat.id))

    except Exception as e:
        logger.error(f"Ошибка при создании QR: {e}")
        await query.message.answer(f"❌ Ошибка: {e}\n\nПопробуйте позже.", reply_markup=main_keyboard())
        await state.clear()


@dp.callback_query(lambda c: c.data == "cancel_add_method")
async def cancel_add_method(query: CallbackQuery, state: FSMContext):
    """Отмена добавления аккаунта"""
    await query.answer("❌ Отменено")
    await state.clear()
    await query.message.delete()
    await query.message.answer("Выберите действие:", reply_markup=main_keyboard())


@dp.message(Command("test_proxy_direct"))
async def test_proxy_direct(message: Message):
    """Прямое тестирование прокси через socket"""
    user_id = message.from_user.id
    if not access_manager.is_allowed(user_id):
        await message.answer("❌ Нет доступа!")
        return

    accounts = db.get_accounts()
    if not accounts:
        await message.answer("📭 Нет аккаунтов")
        return

    kb = InlineKeyboardBuilder()
    for acc in accounts:
        if acc[6]:
            kb.row(InlineKeyboardButton(text=f"🔐 {acc[1]}", callback_data=f"test_proxy_socket_{acc[0]}"))

    await message.answer("🔧 **Выберите аккаунт для тестирования прокси:**", reply_markup=kb.as_markup())


@dp.message(F.text == "⚠️ Ошибки чатов")
async def show_chat_errors(message: Message):
    """Показывает все ошибки чатов"""
    errors = db.get_chat_errors(unresolved_only=True)

    if not errors:
        await message.answer("✅ **Нет нерешённых ошибок**\n\nВсе чаты работают нормально.")
        return

    # Группируем ошибки по пресетам
    errors_by_preset = {}
    for error in errors:
        error_id, preset_id, chat_id, chat_title, chat_username, error_text, error_time = error
        if preset_id not in errors_by_preset:
            preset = db.get_preset(preset_id)
            preset_name = preset[1] if preset else f"Пресет {preset_id}"
            errors_by_preset[preset_id] = {
                'name': preset_name,
                'errors': []
            }
        errors_by_preset[preset_id]['errors'].append({
            'id': error_id,
            'chat_id': chat_id,
            'chat_title': chat_title,
            'chat_username': chat_username,
            'error': error_text[:150] + "..." if len(error_text) > 150 else error_text,
            'time': error_time
        })

    text = "⚠️ **Ошибки чатов**\n\n"
    for preset_id, data in errors_by_preset.items():
        text += f"📁 **{data['name']}**\n"
        for err in data['errors']:
            text += f"  • **{err['chat_title']}**\n"
            if err['chat_username'] and err['chat_username'] != err['chat_title']:
                text += f"    👤 {err['chat_username']}\n"
            text += f"    ❌ {err['error']}\n"
            text += f"    🕐 {err['time'].strftime('%d.%m.%Y %H:%M:%S')}\n\n"

    # Создаём клавиатуру для управления ошибками
    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="🗑 Очистить все ошибки", callback_data="clear_all_errors"))
    kb.row(InlineKeyboardButton(text="📋 Посмотреть чаты с ошибками", callback_data="show_error_chats"))

    await message.answer(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data == "show_error_chats")
async def show_error_chats(query: CallbackQuery):
    """Показывает чаты с ошибками для управления"""
    errors = db.get_chat_errors(unresolved_only=True)

    if not errors:
        await query.answer("Нет ошибок", show_alert=True)
        return

    # Получаем уникальные чаты с ошибками
    unique_chats = {}
    for error in errors:
        error_id, preset_id, chat_id, chat_title, chat_username, error_text, error_time = error
        key = f"{preset_id}_{chat_id}"
        if key not in unique_chats:
            unique_chats[key] = {
                'preset_id': preset_id,
                'chat_id': chat_id,
                'chat_title': chat_title,
                'chat_username': chat_username,
                'error': error_text[:100],
                'error_id': error_id
            }

    text = "⚠️ **Чаты с ошибками**\n\n"
    kb = InlineKeyboardBuilder()

    for key, chat in unique_chats.items():
        text += f"📁 Пресет: {chat['chat_title']}\n"
        if chat['chat_username']:
            text += f"👤 {chat['chat_username']}\n"
        text += f"❌ {chat['error']}\n\n"

        kb.row(InlineKeyboardButton(
            text=f"❌ Удалить {chat['chat_title'][:20]}",
            callback_data=f"delete_error_chat_{chat['preset_id']}_{chat['chat_id']}"
        ))

    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_errors"))

    await query.message.edit_text(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("delete_error_chat_"))
async def delete_error_chat(query: CallbackQuery):
    """Удаляет чат из пресета с опцией удаления из Telegram"""
    # Формат: delete_error_chat_{preset_id}_{chat_id}
    data_parts = query.data.split("_")
    # data_parts = ['delete', 'error', 'chat', '123', '-1001234567890']

    preset_id = int(data_parts[3])  # Берем 4-й элемент (индекс 3)
    chat_id = data_parts[4]  # Берем 5-й элемент (индекс 4)

    # Предлагаем выбор: удалить только из пресета или из Telegram тоже
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="📋 Только из пресета",
                             callback_data=f"confirm_delete_preset_only_{preset_id}_{chat_id}"),
        InlineKeyboardButton(text="🗑 Из пресета и из Telegram",
                             callback_data=f"confirm_delete_both_{preset_id}_{chat_id}")
    )
    kb.row(InlineKeyboardButton(text="❌ Отмена", callback_data="back_to_errors"))

    await query.message.edit_text(
        f"⚠️ **Удаление чата**\n\n"
        f"Чат: {chat_id}\n\n"
        f"Выберите действие:",
        reply_markup=kb.as_markup()
    )


@dp.callback_query(lambda c: c.data.startswith("confirm_delete_preset_only_"))
async def confirm_delete_preset_only(query: CallbackQuery):
    """Удаляет чат только из пресета"""
    # ✅ ПРАВИЛЬНЫЙ ПАРСИНГ - берем ВСЕ ЧАСТИ после префикса
    # Формат: confirm_delete_preset_only_{preset_id}_{chat_id}
    data_parts = query.data.split("_")
    # data_parts = ['confirm', 'delete', 'preset', 'only', '123', '-1001234567890']

    preset_id = int(data_parts[4])  # Берем 5-й элемент (индекс 4)
    chat_id = data_parts[5]  # Берем 6-й элемент (индекс 5)

    # Находим чат в БД
    chat = db.get_chat_by_id(preset_id, chat_id)
    if chat:
        db.delete_chat(chat[0])
        db.delete_chat_errors(chat_id, preset_id)
        await query.answer(f"✅ Чат удалён из пресета", show_alert=True)
    else:
        db.delete_chat_errors(chat_id, preset_id)
        await query.answer(f"✅ Ошибки очищены", show_alert=True)

    # Обновляем активные рассылки
    accounts = db.get_accounts()
    for acc in accounts:
        if broadcast_manager.is_active(preset_id, acc[0]):
            await client_manager.update_active_broadcast_chats(preset_id, acc[0])

    await show_error_chats(query)


@dp.callback_query(lambda c: c.data.startswith("confirm_delete_both_"))
async def confirm_delete_both(query: CallbackQuery):
    """Удаляет чат из пресета и из Telegram"""
    # Формат: confirm_delete_both_{preset_id}_{chat_id}
    data_parts = query.data.split("_")
    # data_parts = ['confirm', 'delete', 'both', '123', '-1001234567890']

    preset_id = int(data_parts[3])  # Берем 4-й элемент (индекс 3)
    chat_id = data_parts[4]  # Берем 5-й элемент (индекс 4)

    # Находим чат в БД
    chat = db.get_chat_by_id(preset_id, chat_id)

    if chat:
        # Спрашиваем, с какого аккаунта удалять
        accounts = db.get_accounts()
        if not accounts:
            await query.answer("Нет аккаунтов для удаления чата", show_alert=True)
            return

        kb = InlineKeyboardBuilder()
        for acc in accounts:
            proxy_icon = "🔐" if acc[6] else "🌐"
            kb.row(InlineKeyboardButton(
                text=f"{proxy_icon} {acc[1]}",
                callback_data=f"execute_delete_from_telegram_{preset_id}_{chat_id}_{acc[0]}"
            ))
        kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"delete_error_chat_{preset_id}_{chat_id}"))

        await query.message.edit_text(
            f"🗑 **Выберите аккаунт для удаления чата из Telegram**\n\n"
            f"Чат: {chat[3]}\n\n"
            f"⚠️ Внимание! Это действие удалит чат из аккаунта!",
            reply_markup=kb.as_markup()
        )
    else:
        await query.answer("Чат не найден", show_alert=True)


@dp.callback_query(lambda c: c.data.startswith("execute_delete_from_telegram_"))
async def execute_delete_from_telegram(query: CallbackQuery):
    """Выполняет удаление чата из Telegram"""
    # Формат: execute_delete_from_telegram_{preset_id}_{chat_id}_{account_id}
    data_parts = query.data.split("_")
    # data_parts = ['execute', 'delete', 'from', 'telegram', '123', '-1001234567890', '456']

    preset_id = int(data_parts[4])  # Берем 5-й элемент (индекс 4)
    chat_id = data_parts[5]  # Берем 6-й элемент (индекс 5)
    account_id = int(data_parts[6])  # Берем 7-й элемент (индекс 6)

    await query.answer("🔄 Удаляю чат из Telegram...")

    # Удаляем из Telegram
    success, result = await client_manager.delete_chat_from_telegram(account_id, chat_id)

    if success:
        # Удаляем из БД
        chat = db.get_chat_by_id(preset_id, chat_id)
        if chat:
            db.delete_chat(chat[0])
            db.delete_chat_errors(chat_id, preset_id)

        # Обновляем активные рассылки
        for acc in db.get_accounts():
            if broadcast_manager.is_active(preset_id, acc[0]):
                await client_manager.update_active_broadcast_chats(preset_id, acc[0])

        await query.answer(f"✅ Чат удалён из аккаунта и из пресета", show_alert=True)
    else:
        await query.answer(f"❌ Ошибка: {result[:50]}", show_alert=True)

    await show_error_chats(query)

@dp.callback_query(lambda c: c.data.startswith("confirm_delete_both_"))
async def confirm_delete_both(query: CallbackQuery):
    """Удаляет чат из пресета и из Telegram"""
    parts = query.data.split("_")
    preset_id = int(parts[3])
    chat_id = parts[4]

    # Находим чат в БД
    chat = db.get_chat_by_id(preset_id, chat_id)

    if chat:
        # Спрашиваем, с какого аккаунта удалять
        accounts = db.get_accounts()
        if not accounts:
            await query.answer("Нет аккаунтов для удаления чата", show_alert=True)
            return

        kb = InlineKeyboardBuilder()
        for acc in accounts:
            proxy_icon = "🔐" if acc[6] else "🌐"
            kb.row(InlineKeyboardButton(
                text=f"{proxy_icon} {acc[1]}",
                callback_data=f"execute_delete_from_telegram_{preset_id}_{chat_id}_{acc[0]}"
            ))
        kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"delete_error_chat_{preset_id}_{chat_id}"))

        await query.message.edit_text(
            f"🗑 **Выберите аккаунт для удаления чата из Telegram**\n\n"
            f"Чат: {chat[3]}\n\n"
            f"⚠️ Внимание! Это действие удалит чат из аккаунта!",
            reply_markup=kb.as_markup()
        )
    else:
        await query.answer("Чат не найден", show_alert=True)





@dp.callback_query(lambda c: c.data == "clear_all_errors")
async def clear_all_errors(query: CallbackQuery):
    """Очищает все ошибки"""
    # Получаем все ошибки и удаляем
    errors = db.get_chat_errors(unresolved_only=True)
    for error in errors:
        db.resolve_chat_error(error[0])

    await query.answer("✅ Все ошибки очищены", show_alert=True)
    await query.message.edit_text("✅ **Все ошибки очищены**\n\nНет нерешённых ошибок.")


@dp.callback_query(lambda c: c.data == "back_to_errors")
async def back_to_errors(query: CallbackQuery):
    """Возврат к списку ошибок"""
    await show_chat_errors(query.message)

@dp.callback_query(lambda c: c.data.startswith("test_proxy_socket_"))
async def test_proxy_socket(query: CallbackQuery):
    await query.answer("🔄 Тестирую прокси...")

    account_id = int(query.data.split("_")[3])
    account = db.get_account(account_id)

    if not account:
        await query.message.edit_text("❌ Аккаунт не найден")
        return

    proxy_string = account[6] if len(account) > 6 else None

    if not proxy_string:
        await query.message.edit_text("❌ У аккаунта нет прокси")
        return

    status_msg = await query.message.edit_text(
        f"🔄 **Тестирование прокси...**\n\n"
        f"📱 Аккаунт: {account[1]}\n"
        f"🔗 Прокси: {proxy_string[:100]}...\n\n"
        f"⏳ Проверяю подключение..."
    )

    # Прямой тест прокси через socket
    import socket
    import socks as socks_lib

    try:
        proxy_dict = ProxyManager.parse_proxy_string(proxy_string)
        if not proxy_dict:
            await status_msg.edit_text("❌ Не удалось распарсить прокси")
            return

        # Создаем сокет через прокси
        s = socks_lib.socksocket()
        s.set_proxy(
            proxy_dict['proxy_type'],
            proxy_dict['addr'],
            proxy_dict['port'],
            username=proxy_dict.get('username'),
            password=proxy_dict.get('password')
        )

        # Пытаемся подключиться к Telegram
        s.settimeout(10)
        s.connect(("149.154.167.91", 443))

        result_text = f"✅ **Прокси работает!**\n\n"
        result_text += f"📱 Аккаунт: {account[1]}\n"
        result_text += f"🔗 Прокси: {proxy_dict['addr']}:{proxy_dict['port']}\n"
        result_text += f"✅ Подключение к Telegram через прокси установлено\n\n"
        result_text += f"⚠️ **Важно:** Прокси работает, но Telegram может не принимать подключения с этого IP.\n"
        result_text += f"   Возможно, IP прокси забанен Telegram или требует MTProto протокол."

        s.close()
        await status_msg.edit_text(result_text)

    except Exception as e:
        await status_msg.edit_text(f"❌ **Прокси НЕ РАБОТАЕТ!**\n\nОшибка: {str(e)}")
# ==================== QR АВТОРИЗАЦИЯ ====================
@dp.message(Command("check_ip"))
async def check_account_ip(message: Message):
    """Проверяет IP адрес аккаунта (какой видит Telegram)"""
    user_id = message.from_user.id
    if not access_manager.is_allowed(user_id):
        await message.answer("❌ Нет доступа!")
        return

    accounts = db.get_accounts()
    if not accounts:
        await message.answer("📭 Нет аккаунтов")
        return

    kb = InlineKeyboardBuilder()
    for acc in accounts:
        proxy_icon = "🔐" if acc[6] else "🌐"
        kb.row(InlineKeyboardButton(text=f"{proxy_icon} {acc[1]}", callback_data=f"check_real_ip_{acc[0]}"))

    await message.answer("🌐 **Выберите аккаунт для проверки IP:**\n\n🔐 - с прокси\n🌐 - без прокси",
                         reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("check_real_ip_"))
async def check_real_ip_callback(query: CallbackQuery):
    await query.answer("🔄 Проверяю IP...")

    account_id = int(query.data.split("_")[3])
    account = db.get_account(account_id)

    if not account:
        await query.message.edit_text("❌ Аккаунт не найден")
        return

    proxy_string = account[6] if len(account) > 6 else None

    status_msg = await query.message.edit_text(
        f"🔄 **Проверка IP...**\n\n"
        f"📱 Аккаунт: {account[1]}\n"
        f"{'🔐 Прокси установлен' if proxy_string else '🌐 Прокси не установлен'}\n\n"
        f"⏳ Подключаюсь..."
    )

    client = await client_manager.get_client(
        account[1], account[2], account[3], account[4],
        account[5] if len(account) > 5 else None,
        proxy_string
    )

    if not client:
        await status_msg.edit_text(f"❌ Не удалось подключиться")
        return

    try:
        # Получаем информацию о сессии
        me = await client.get_me()

        # Получаем активные сессии через Telegram API
        from telethon.tl.functions.account import GetAuthorizationsRequest
        auths = await client(GetAuthorizationsRequest())

        # Ищем текущую сессию
        current_ip = "Неизвестно"
        current_device = "Неизвестно"

        for auth in auths.authorizations:
            if auth.current:
                current_ip = auth.ip
                current_device = f"{auth.device_model} - {auth.app_name}"
                break

        result_text = f"🌐 **Результат проверки:**\n\n"
        result_text += f"📱 Аккаунт: {account[1]}\n"
        result_text += f"👤 Username: @{me.username if me.username else 'нет'}\n\n"

        result_text += f"📡 **IP в Telegram:** `{current_ip}`\n"
        result_text += f"💻 **Устройство:** {current_device}\n\n"

        if proxy_string:
            proxy_ip = proxy_string.split('@')[-1].split(':')[0] if '@' in proxy_string else "неизвестно"
            result_text += f"🔐 **Прокси сервер:** {proxy_ip}\n\n"

            if current_ip == proxy_ip:
                result_text += f"✅ **Отлично!** Telegram видит IP прокси!\n"
                result_text += f"   Ваш реальный IP скрыт."
            else:
                result_text += f"⚠️ **Внимание!** Telegram видит IP: {current_ip}\n"
                result_text += f"   А прокси должен давать IP: {proxy_ip}\n"
                result_text += f"   Возможно, прокси не работает или настроен неправильно."
        else:
            result_text += f"🌐 **Прокси не используется**\n"
            result_text += f"   Telegram видит ваш реальный IP!"

        await status_msg.edit_text(result_text, parse_mode=None)

    except Exception as e:
        await status_msg.edit_text(f"❌ Ошибка: {str(e)[:200]}")

# ==================== АВТОРИЗАЦИЯ ПО НОМЕРУ (ОСТАЛСЯ БЕЗ ИЗМЕНЕНИЙ) ====================

@dp.message(AccountAuth.api_id)
async def process_api_id(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return
    try:
        api_id = int(message.text)
        await state.update_data(api_id=api_id)
        await message.answer("Введите API HASH:")
        await state.set_state(AccountAuth.api_hash)
    except:
        await message.answer("❌ Нужно число!")


@dp.message(AccountAuth.api_hash)
async def process_api_hash(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return
    await state.update_data(api_hash=message.text)
    await message.answer("Введите номер телефона (например +79123456789):")
    await state.set_state(AccountAuth.phone)


@dp.message(AccountAuth.phone)
async def process_phone(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    phone = message.text.strip()
    if not re.match(r'^\+?\d{10,15}$', phone):
        await message.answer("❌ Неверный формат номера")
        return

    existing = db.get_account_by_phone(phone)
    if existing:
        await message.answer(
            "❌ **Аккаунт с таким номером уже существует!**\n\nПожалуйста, используйте другой номер или удалите существующий аккаунт.")
        return

    data = await state.get_data()
    session_file = f"{phone.replace('+', '')}.session"

    client = TelegramClient(f"sessions/{session_file}", data['api_id'], data['api_hash'])
    await client.connect()

    try:
        await client.send_code_request(phone)
        await state.update_data(phone=phone, session_file=session_file, client=client)
        await message.answer("Введите код из Telegram:")
        await state.set_state(AccountAuth.code)
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")
        await state.clear()


@dp.message(AccountAuth.code)
async def process_code(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    client = data['client']

    try:
        await client.sign_in(phone=data['phone'], code=message.text.strip())
        result = db.add_account(data['phone'], data['api_id'], data['api_hash'], data['session_file'])
        if result is None:
            await message.answer("❌ **Аккаунт уже существует!**")
        else:
            await message.answer("✅ Аккаунт добавлен!", reply_markup=main_keyboard())
        await client.disconnect()
        await state.clear()
    except SessionPasswordNeededError:
        await message.answer("🔐 Введите пароль 2FA:")
        await state.set_state(AccountAuth.two_fa)
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")
        await state.clear()


@dp.message(AccountAuth.two_fa)
async def process_2fa(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    client = data['client']

    try:
        await client.sign_in(password=message.text)
        result = db.add_account(data['phone'], data['api_id'], data['api_hash'], data['session_file'], message.text)
        if result is None:
            await message.answer("❌ **Аккаунт уже существует!**")
        else:
            await message.answer("✅ Аккаунт добавлен!", reply_markup=main_keyboard())
        await client.disconnect()
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")
        await state.clear()


# ==================== УПРАВЛЕНИЕ АККАУНТАМИ ====================

@dp.message(Command("clean_sessions"))
async def clean_sessions_command(message: Message):
    """Очищает orphan сессии"""
    user_id = message.from_user.id
    if access_manager.get_role(user_id) != "owner":
        await message.answer("❌ Только владелец может использовать эту команду!")
        return

    await message.answer("🧹 **Очистка сессий...**\n\nПожалуйста, подождите.")

    deleted, kept = db.cleanup_orphan_sessions()

    await message.answer(
        f"✅ **Очистка завершена!**\n\n"
        f"🗑 Удалено: {deleted} файлов\n"
        f"✅ Оставлено: {kept} файлов\n\n"
        f"Все неиспользуемые сессии удалены."
    )


@dp.message(Command("show_accounts"))
async def show_accounts_command(message: Message):
    """Показывает все аккаунты с их типом"""
    user_id = message.from_user.id
    if access_manager.get_role(user_id) != "owner":
        await message.answer("❌ Только владелец может использовать эту команду!")
        return

    cursor = db.conn.cursor()
    cursor.execute("SELECT id, phone, api_id, api_hash, session_file FROM accounts")
    accounts = cursor.fetchall()

    if not accounts:
        await message.answer("📭 Нет аккаунтов")
        return

    text = "📊 **Аккаунты в базе данных:**\n\n"
    for acc in accounts:
        acc_id, phone, api_id, api_hash, session_file = acc
        acc_type = "📷 QR" if api_id is None or api_hash is None else "🔑 API"
        text += f"{acc_type} | ID: {acc_id} | {phone}\n"
        text += f"   Session: {session_file}\n"
        if api_id:
            text += f"   API ID: {api_id}\n"
        text += "---\n"

    await message.answer(text, parse_mode=None)


@dp.message(F.text == "👤 Аккаунты")
async def list_accounts(message: Message):
    accounts = db.get_accounts()
    if not accounts:
        await message.answer("Нет аккаунтов")
        return

    text = "👤 **Аккаунты:**\n\n"
    kb = InlineKeyboardBuilder()

    for acc in accounts:
        # Определяем тип аккаунта
        acc_type = "📷 QR" if acc[2] is None or acc[3] is None else "🔑 API"
        text += f"{acc_type} {acc[1]}\n"
        kb.row(InlineKeyboardButton(text=f"{acc_type} {acc[1]}", callback_data=f"acc_{acc[0]}"))

    await message.answer(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("acc_"))
async def account_details(query: CallbackQuery):
    await query.answer()

    acc_id = int(query.data.split("_")[1])
    acc = db.get_account(acc_id)

    if not acc:
        await query.message.edit_text("Не найден")
        return

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="❌ Удалить", callback_data=f"delacc_{acc_id}"),
        InlineKeyboardButton(text="📁 Чаты", callback_data=f"chats_{acc_id}"),
        InlineKeyboardButton(text="📂 Папки", callback_data=f"folders_{acc_id}")
    )
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data="back_accounts"))

    kb.row(
        InlineKeyboardButton(text="🔐 Прокси", callback_data=f"proxy_{acc_id}_menu")
    )
    await query.message.edit_text(f"📱 **Аккаунт**\n\nНомер: {acc[1]}\nID: {acc[0]}", parse_mode=None,
                                  reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("delacc_") and not c.data.startswith("delacc_yes_"))
async def delete_account_confirm(query: CallbackQuery):
    await query.answer()

    acc_id = int(query.data.split("_")[1])

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Да", callback_data=f"delacc_yes_{acc_id}"),
        InlineKeyboardButton(text="❌ Нет", callback_data=f"acc_{acc_id}")
    )

    await query.message.edit_text("❓ **Удалить аккаунт?**", parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("delacc_yes_"))
async def delete_account(query: CallbackQuery):
    await query.answer("✅ Удалено")

    acc_id = int(query.data.split("_")[2])
    db.delete_account(acc_id)
    await list_accounts(query.message)


@dp.callback_query(lambda c: c.data == "back_accounts")
async def back_to_accounts(query: CallbackQuery):
    await query.answer()
    await list_accounts(query.message)


@dp.callback_query(lambda c: c.data.startswith("proxy_"))
async def manage_proxy(query: CallbackQuery, state: FSMContext):
    await query.answer()
    parts = query.data.split("_")
    account_id = int(parts[1])
    action = parts[2] if len(parts) > 2 else "menu"

    account = db.get_account(account_id)
    if not account:
        await query.message.edit_text("❌ Аккаунт не найден")
        return

    cursor = db.conn.cursor()
    cursor.execute("SELECT proxy FROM accounts WHERE id = ?", (account_id,))
    result = cursor.fetchone()
    current_proxy = result[0] if result else None

    if action == "menu":
        kb = InlineKeyboardBuilder()
        if current_proxy:
            proxy_preview = current_proxy[:50] + "..." if len(current_proxy) > 50 else current_proxy
            kb.row(InlineKeyboardButton(text="🔄 Изменить прокси", callback_data=f"proxy_{account_id}_change"))
            kb.row(InlineKeyboardButton(text="🗑 Удалить прокси", callback_data=f"proxy_{account_id}_delete"))
            await query.message.edit_text(
                f"🔐 **Настройки прокси**\n\n📱 Аккаунт: {account[1]}\n🌐 Текущий прокси: `{proxy_preview}`",
                parse_mode=None, reply_markup=kb.as_markup()
            )
        else:
            kb.row(InlineKeyboardButton(text="➕ Добавить прокси", callback_data=f"proxy_{account_id}_add"))
            await query.message.edit_text(
                f"🔐 **Настройки прокси**\n\n📱 Аккаунт: {account[1]}\n🌐 Прокси не установлен",
                parse_mode=None, reply_markup=kb.as_markup()
            )

    elif action == "add" or action == "change":
        await state.set_state(PresetEdit.waiting_for_proxy)  # ✅ используем объект, не строку
        await state.update_data(proxy_account_id=account_id)
        await query.message.edit_text(
            f"📝 **Введите прокси для аккаунта {account[1]}**\n\n"
            f"Форматы:\n• socks5://user:pass@host:port\n• socks5://host:port\n• socks4://host:port\n\n"
            f"Пример: `socks5://user:pass@127.0.0.1:1080`\n\nВведите прокси или 'Отмена':",
            parse_mode=None
        )
        # Отправляем отдельное сообщение с клавиатурой для отмены
        await query.message.answer("Нажмите 'Отмена' для выхода:", reply_markup=cancel_keyboard())

    elif action == "delete":
        cursor.execute("UPDATE accounts SET proxy = NULL WHERE id = ?", (account_id,))
        db.conn.commit()
        if account[1] in client_manager.clients:
            try:
                await client_manager.clients[account[1]].disconnect()
            except:
                pass
            del client_manager.clients[account[1]]
        await query.answer("✅ Прокси удален")
        await account_details(query)

@dp.message(PresetEdit.waiting_for_proxy, F.text)
async def process_proxy_input(message: Message, state: FSMContext):
    current_state = await state.get_state()
    logger.info(f"Текущее состояние: {current_state}")
    logger.info(f"Ожидаемое состояние: {PresetEdit.waiting_for_proxy}")
    logger.info(f"Совпадают: {current_state == PresetEdit.waiting_for_proxy}")
    logger.info(f"✅ ПРОКСИ ОБРАБОТЧИК ВЫЗВАН! Текст: {message.text}")

    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    account_id = data.get('proxy_account_id')

    if not account_id:
        await state.clear()
        await message.answer("❌ Ошибка: аккаунт не найден", reply_markup=main_keyboard())
        return

    proxy_string = message.text.strip()
    proxy_dict = ProxyManager.parse_proxy_string(proxy_string)

    if not proxy_dict:
        await message.answer("❌ Неверный формат прокси! Попробуйте снова:", reply_markup=cancel_keyboard())
        return

    cursor = db.conn.cursor()
    cursor.execute("UPDATE accounts SET proxy = ? WHERE id = ?", (proxy_string, account_id))
    db.conn.commit()

    account = db.get_account(account_id)
    if account and account[1] in client_manager.clients:
        try:
            await client_manager.clients[account[1]].disconnect()
        except:
            pass
        del client_manager.clients[account[1]]

    await state.clear()
    await message.answer(f"✅ Прокси сохранен для аккаунта {account[1]}", reply_markup=main_keyboard())

# ==================== ПАРСИНГ ЧАТОВ ====================

@dp.message(Command("checkproxyusage"))
async def check_proxy_usage(message: Message):
    """Проверяет какие аккаунты используют прокси"""
    user_id = message.from_user.id
    if access_manager.get_role(user_id) != "owner":
        await message.answer("❌ Только владелец может использовать эту команду!")
        return

    cursor = db.conn.cursor()
    cursor.execute("SELECT id, phone, proxy FROM accounts")
    accounts = cursor.fetchall()

    if not accounts:
        await message.answer("📭 Нет аккаунтов")
        return

    with_proxy = []
    without_proxy = []

    for acc_id, phone, proxy in accounts:
        if proxy:
            # Маскируем пароль в прокси для безопасности
            display_proxy = proxy
            if '@' in proxy:
                parts = proxy.split('@')
                if ':' in parts[0]:
                    proto_user = parts[0]
                    if '://' in proto_user:
                        proto, userpass = proto_user.split('://', 1)
                        if ':' in userpass:
                            user, _ = userpass.split(':', 1)
                            display_proxy = f"{proto}://{user}:***@{parts[1]}"
            with_proxy.append((phone, display_proxy, acc_id))
        else:
            without_proxy.append((phone, acc_id))

    text = "🔐 **Использование прокси аккаунтами**\n\n"

    if with_proxy:
        text += f"✅ **С прокси ({len(with_proxy)}):**\n"
        for phone, proxy, acc_id in with_proxy[:15]:
            text += f"  📱 {phone}\n     🔗 `{proxy}`\n"
        if len(with_proxy) > 15:
            text += f"  ... и еще {len(with_proxy) - 15}\n"
    else:
        text += "✅ Аккаунтов с прокси: 0\n"

    text += "\n"

    if without_proxy:
        text += f"❌ **Без прокси ({len(without_proxy)}):**\n"
        for phone, acc_id in without_proxy[:15]:
            text += f"  📱 {phone}\n"
        if len(without_proxy) > 15:
            text += f"  ... и еще {len(without_proxy) - 15}\n"
    else:
        text += "❌ Аккаунтов без прокси: 0\n"

    text += f"\n📊 **Всего аккаунтов:** {len(accounts)}"

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="🔄 Проверить все прокси", callback_data="check_all_proxies"))

    await message.answer(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data == "check_all_proxies")
async def check_all_proxies_callback(query: CallbackQuery):
    """Проверяет работоспособность всех прокси"""
    await query.answer("🔄 Проверка прокси...")

    cursor = db.conn.cursor()
    cursor.execute("SELECT id, phone, proxy FROM accounts WHERE proxy IS NOT NULL")
    accounts = cursor.fetchall()

    if not accounts:
        await query.message.edit_text("📭 Нет аккаунтов с прокси")
        return

    await query.message.edit_text("🔄 **Проверка прокси...**\n\nПожалуйста, подождите.")

    working = []
    broken = []

    for acc_id, phone, proxy_string in accounts:
        proxy_dict = ProxyManager.parse_proxy_string(proxy_string)
        if not proxy_dict:
            broken.append((phone, proxy_string, "Неверный формат"))
            continue

        # Тестируем прокси
        try:
            from telethon.network.connection.tcpabridged import ConnectionTcpAbridged
            test_session = f"test_proxy_{acc_id}_{int(time.time())}.session"
            test_path = f"sessions/{test_session}"

            client = TelegramClient(
                test_path,
                2040,
                "b18441a1ff607e10a989891a5462e627",
                connection=ConnectionTcpAbridged,
                proxy=proxy_dict
            )
            await client.connect()
            await client.get_me()
            await client.disconnect()

            # Удаляем тестовую сессию
            for ext in ['.session', '.session-journal']:
                try:
                    os.remove(f"sessions/{test_session}{ext}")
                except:
                    pass

            working.append(phone)
        except Exception as e:
            broken.append((phone, proxy_string, str(e)[:50]))

    # Формируем результат
    text = "🔍 **Результаты проверки прокси:**\n\n"

    if working:
        text += f"✅ **Работают ({len(working)}):**\n"
        for phone in working[:15]:
            text += f"  • {phone}\n"
        if len(working) > 15:
            text += f"  ... и еще {len(working) - 15}\n"
    else:
        text += "✅ Работающих прокси: 0\n"

    text += "\n"

    if broken:
        text += f"❌ **Не работают ({len(broken)}):**\n"
        for phone, proxy, error in broken[:15]:
            # Маскируем пароль
            display_proxy = proxy
            if '@' in proxy:
                parts = proxy.split('@')
                if ':' in parts[0]:
                    proto_user = parts[0]
                    if '://' in proto_user:
                        proto, userpass = proto_user.split('://', 1)
                        if ':' in userpass:
                            user, _ = userpass.split(':', 1)
                            display_proxy = f"{proto}://{user}:***@{parts[1]}"
            text += f"  • {phone}\n    🔗 {display_proxy}\n    ⚠️ {error}\n"
        if len(broken) > 15:
            text += f"  ... и еще {len(broken) - 15}\n"
    else:
        text += "❌ Неисправных прокси: 0\n"

    text += f"\n📊 **Проверено аккаунтов:** {len(accounts)}"

    await query.message.edit_text(text, parse_mode=None)

@dp.callback_query(lambda c: c.data.startswith("chats_"))
async def parse_chats(query: CallbackQuery):
    await query.answer()

    acc_id = int(query.data.split("_")[1])
    await query.message.edit_text("🔄 Парсинг чатов...")

    chats = await client_manager.parse_chats(acc_id)

    if not chats:
        await query.message.edit_text("❌ Нет чатов", reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data=f"acc_{acc_id}")]]))
        return

    text = f"📊 **Найдено чатов: {len(chats)}**\n\n"
    for chat in chats[:10]:
        text += f"• {chat['title'][:30]}...\n"

    await query.message.edit_text(text, parse_mode=None, reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data=f"acc_{acc_id}")]]))


# ==================== ПРОВЕРКА ПОДПИСКИ (CALLBACK) ====================
@dp.callback_query(lambda c: c.data == "check_subscription")
async def check_subscription_callback(query: CallbackQuery):
    """Обработчик кнопки проверки подписки"""
    await query.answer("🔍 Проверяю подписку...")

    user_id = query.from_user.id
    user_data = user_manager.get_user(user_id)

    if not user_data:
        user_data = user_manager.create_or_update(
            user_id,
            query.from_user.first_name,
            query.from_user.username
        )

    # Принудительная проверка
    is_verified, subscription_status = await subscription_checker.verify_user(user_data, force_check=True)

    if is_verified:
        # Успешно - показываем инлайн-кнопку для перехода в меню
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="🚀 Перейти в меню", callback_data="go_to_menu"))

        try:
            await query.message.edit_text(
                "✅ **Подписка подтверждена!**\n\n"
                "🎉 Теперь у вас есть полный доступ к боту.\n\n"
                "Нажмите кнопку ниже для перехода в главное меню:",
                reply_markup=kb.as_markup()
            )
        except TelegramBadRequest as e:
            if "message is not modified" in str(e):
                # Сообщение уже такое, ничего не делаем
                pass
            else:
                raise e
    else:
        # Не подписан
        text = "⚠️ **Вы не подписаны на все каналы!**\n\n"
        for channel, status in subscription_status.items():
            if status:
                text += f"✅ {channel} - подписаны\n"
            else:
                text += f"❌ {channel} - **НЕ подписаны**\n"
        text += "\n📢 **Подпишитесь на все каналы и нажмите кнопку проверки:**"

        try:
            await query.message.edit_text(
                text,
                parse_mode=None,
                reply_markup=subscription_checker.get_subscription_keyboard(),
                disable_web_page_preview=True
            )
        except TelegramBadRequest as e:
            if "message is not modified" in str(e):
                # Сообщение уже такое, ничего не делаем
                pass
            else:
                raise e


@dp.callback_query(lambda c: c.data == "go_to_menu")
async def go_to_menu_callback(query: CallbackQuery):
    """Обработчик кнопки перехода в меню"""
    await query.answer()

    # Удаляем сообщение с подтверждением
    try:
        await query.message.delete()
    except:
        pass

    # Отправляем главное меню
    await query.message.answer(
        "🚀 **Главное меню**\n\nВыберите действие:",
        reply_markup=main_keyboard()
    )


# ==================== ПАРСИНГ ПАПОК ====================
@dp.callback_query(lambda c: c.data.startswith("folders_"))
async def parse_folders(query: CallbackQuery):
    await query.answer()

    acc_id = int(query.data.split("_")[1])
    await query.message.edit_text("🔄 Парсинг папок...")

    folders = await client_manager.parse_folders(acc_id)

    if not folders:
        await query.message.edit_text("❌ Нет папок", reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data=f"acc_{acc_id}")]]))
        return

    text = f"📂 **Найдено папок: {len(folders)}**\n\n"
    for folder in folders:
        text += f"• {folder['title']} ({len(folder['chats'])} чатов)\n"

    await query.message.edit_text(text, parse_mode=None, reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data=f"acc_{acc_id}")]]))


# ==================== УПРАВЛЕНИЕ ПРЕСЕТАМИ ====================
@dp.message(F.text == "📦 Пресеты")
async def list_presets(message: Message):
    presets = db.get_presets()
    if not presets:
        kb = InlineKeyboardBuilder()
        kb.row(InlineKeyboardButton(text="➕ Создать пресет", callback_data="new_preset"))
        await message.answer("📦 **Нет пресетов**\n\nСоздайте первый пресет:", parse_mode=None,
                             reply_markup=kb.as_markup())
        return

    text = "📦 **Пресеты:**\n\n"
    kb = InlineKeyboardBuilder()

    for p in presets:
        chats = db.get_chats(p[0])
        content_emoji = {'text': '📝', 'photo': '🖼', 'video': '🎬', 'document': '📄', 'forward': '🔄',
                         'forwarded': '📎'}.get(p[2], '📝')
        delay_min = p[5] if p[5] is not None else 5
        delay_max = p[6] if p[6] is not None else 10
        duration = p[7] if p[7] is not None else 60

        text += f"{content_emoji} **{p[1]}**\n"
        text += f"   Чатов: {len(chats)} | Задержка: {delay_min}-{delay_max}с | Длит: {duration}мин\n\n"
        kb.row(InlineKeyboardButton(text=f"{content_emoji} {p[1]}", callback_data=f"preset_menu_{p[0]}"))

    kb.row(InlineKeyboardButton(text="➕ Создать пресет", callback_data="new_preset"))
    await message.answer(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data == "new_preset")
async def new_preset(query: CallbackQuery, state: FSMContext):
    await query.answer()
    await query.message.edit_text("📝 **Введите название пресета:**")
    await state.set_state(PresetCreation.name)


@dp.message(PresetCreation.name)
async def preset_name(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    await state.update_data(name=message.text)

    await message.answer(
        "📦 **Выберите тип контента:**\n\n"
        "• 📝 Текст - простое текстовое сообщение\n"
        "• 🖼 Фото - отправка фото с подписью\n"
        "• 🎬 Видео - отправка видео с подписью\n"
        "• 📄 Документ - отправка документа\n"
        "• 🔄 Переслать из чата - пересылка последнего сообщения из другого чата\n"
        "• 📎 Переслать боту - перешлите любое сообщение боту для рассылки",
        reply_markup=content_type_keyboard()
    )
    await state.set_state(PresetCreation.content_type)



@dp.callback_query(lambda c: c.data.startswith("start_selected_"))
async def start_selected_broadcast(query: CallbackQuery, state: FSMContext):
    """Запуск круговой рассылки с выбранными аккаунтами"""
    data = await state.get_data()
    selected_accounts = data.get('selected_accounts', [])
    preset_id = data.get('preset_id')

    if not selected_accounts:
        await query.answer("❌ Не выбран ни один аккаунт!", show_alert=True)
        return

    # Проверяем, что аккаунты не заняты
    available_accounts = []
    for acc_id in selected_accounts:
        if not broadcast_manager.is_active(preset_id, acc_id):
            available_accounts.append(acc_id)

    if not available_accounts:
        await query.answer("❌ Все выбранные аккаунты уже заняты!", show_alert=True)
        return

    if len(available_accounts) < len(selected_accounts):
        await query.answer(
            f"⚠️ {len(selected_accounts) - len(available_accounts)} аккаунтов заняты, запускаю {len(available_accounts)}",
            show_alert=True)

    await query.answer(f"🚀 Запуск круговой рассылки на {len(available_accounts)} аккаунтах...", show_alert=False)

    # Запускаем круговую рассылку
    asyncio.create_task(client_manager.run_broadcast_round_robin(preset_id, available_accounts))

    await state.clear()
    await query.message.edit_text(
        f"✅ **Круговая рассылка запущена!**\n\n"
        f"📁 Пресет: ID {preset_id}\n"
        f"👥 Аккаунтов: {len(available_accounts)}\n"
        f"🔄 Режим: {'Параллельный' if db.get_preset(preset_id)[12] == 'parallel' else 'Последовательный'}\n\n"
        f"📌 **Особенности:**\n"
        f"• Чаты распределены между аккаунтами по кругу\n"
        f"• Каждый аккаунт работает независимо\n"
        f"• Аккаунты сохраняют свои позиции\n\n"
        f"Статус можно посмотреть в разделе 'Активные рассылки'",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Активные рассылки", callback_data="refresh_active")],
            [InlineKeyboardButton(text="🔙 Назад к пресету", callback_data=f"preset_menu_{preset_id}")]
        ])
    )


@dp.callback_query(lambda c: c.data.startswith("select_all_acc_"))
async def select_all_accounts(query: CallbackQuery, state: FSMContext):
    """Выбрать все доступные аккаунты"""
    preset_id = int(query.data.split("_")[3])
    accounts = db.get_accounts()
    available_accounts = [acc[0] for acc in accounts if not broadcast_manager.is_active(preset_id, acc[0])]

    await state.update_data(selected_accounts=available_accounts, preset_id=preset_id)
    await query.answer(f"✅ Выбрано {len(available_accounts)} аккаунтов")

    # Обновляем клавиатуру
    preset = db.get_preset(preset_id)
    chats = db.get_chats(preset_id)

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="✅ ВЫБРАТЬ ВСЕ", callback_data=f"select_all_acc_{preset_id}"))

    for acc in accounts:
        if not broadcast_manager.is_active(preset_id, acc[0]):
            if acc[0] in available_accounts:
                kb.row(InlineKeyboardButton(text=f"🟢 {acc[1]}", callback_data=f"toggle_acc_{preset_id}_{acc[0]}"))
            else:
                kb.row(InlineKeyboardButton(text=f"⚪ {acc[1]}", callback_data=f"toggle_acc_{preset_id}_{acc[0]}"))

    kb.row(InlineKeyboardButton(text="🚀 ЗАПУСТИТЬ ВЫБРАННЫЕ", callback_data=f"start_selected_{preset_id}"))
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

    text = f"👥 **Выбрано аккаунтов: {len(available_accounts)}**\n\n"
    text += f"📁 Пресет: {preset[1]}\n"
    text += f"📊 Чатов: {len(chats)}\n\n"
    text += f"🟢 - выбран, ⚪ - не выбран\n"
    text += f"Нажмите на аккаунт для выбора/отмены"

    await query.message.edit_text(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("toggle_acc_"))
async def toggle_account(query: CallbackQuery, state: FSMContext):
    """Переключение выбора аккаунта"""
    parts = query.data.split("_")
    preset_id = int(parts[2])
    account_id = int(parts[3])

    data = await state.get_data()
    selected = data.get('selected_accounts', [])

    if account_id in selected:
        selected.remove(account_id)
        await query.answer(f"❌ Аккаунт {account_id} убран")
    else:
        selected.append(account_id)
        await query.answer(f"✅ Аккаунт {account_id} выбран")

    await state.update_data(selected_accounts=selected, preset_id=preset_id)

    # Обновляем клавиатуру
    accounts = db.get_accounts()
    preset = db.get_preset(preset_id)
    chats = db.get_chats(preset_id)

    kb = InlineKeyboardBuilder()
    kb.row(InlineKeyboardButton(text="✅ ВЫБРАТЬ ВСЕ", callback_data=f"select_all_acc_{preset_id}"))

    for acc in accounts:
        if not broadcast_manager.is_active(preset_id, acc[0]):
            if acc[0] in selected:
                kb.row(InlineKeyboardButton(text=f"🟢 {acc[1]}", callback_data=f"toggle_acc_{preset_id}_{acc[0]}"))
            else:
                kb.row(InlineKeyboardButton(text=f"⚪ {acc[1]}", callback_data=f"toggle_acc_{preset_id}_{acc[0]}"))

    kb.row(InlineKeyboardButton(text="🚀 ЗАПУСТИТЬ ВЫБРАННЫЕ", callback_data=f"start_selected_{preset_id}"))
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

    text = f"👥 **Выбрано аккаунтов: {len(selected)}**\n\n"
    text += f"📁 Пресет: {preset[1]}\n"
    text += f"📊 Чатов: {len(chats)}\n\n"
    text += f"🟢 - выбран, ⚪ - не выбран\n"
    text += f"Нажмите на аккаунт для выбора/отмены"

    await query.message.edit_text(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("advanced_settings_"))
async def advanced_settings(query: CallbackQuery, state: FSMContext):
    """Расширенные настройки пресета"""
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    preset = db.get_preset(preset_id)

    if not preset:
        await query.message.edit_text("❌ Пресет не найден")
        return

    # Получаем текущие настройки
    send_mode = preset[12] if len(preset) > 12 and preset[12] else 'sequential'
    parallel_chats = preset[13] if len(preset) > 13 and preset[13] else 1
    chunk_size = preset[15] if len(preset) > 15 and preset[15] else 1
    chunk_delay = preset[16] if len(preset) > 16 and preset[16] else 0

    mode_text = "⚡ Параллельный (несколько чатов сразу)" if send_mode == 'parallel' else "⏩ Последовательный (чат за чатом)"

    text = f"⚙️ **Расширенные настройки пресета**\n\n"
    text += f"📁 {preset[1]}\n\n"
    text += f"🔄 Режим отправки: {mode_text}\n"
    text += f"⚡ Параллельных чатов: {parallel_chats}\n"
    text += f"📦 Чатов в блоке: {chunk_size}\n"
    text += f"⏱ Задержка блока: {chunk_delay} сек\n\n"
    text += f"💡 **Пояснения:**\n"
    text += f"• **Параллельный режим** - аккаунт отправляет в N чатов ОДНОВРЕМЕННО\n"
    text += f"• **Блок чатов** - пауза после отправки в N чатов (суммарно по всем аккаунтам)\n"
    text += f"• **Круговая рассылка** - включается отдельной кнопкой в меню\n"

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="🔄 Режим отправки", callback_data=f"edit_send_mode_{preset_id}"),
        InlineKeyboardButton(text="⚡ Параллельных чатов", callback_data=f"edit_parallel_chats_{preset_id}")
    )
    kb.row(
        InlineKeyboardButton(text="📦 Чатов в блоке", callback_data=f"edit_chunk_size_{preset_id}"),
        InlineKeyboardButton(text="⏱ Задержка блока", callback_data=f"edit_chunk_delay_{preset_id}")
    )
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

    await query.message.edit_text(text, parse_mode=None, reply_markup=kb.as_markup())


# ==================== РАСШИРЕННЫЕ НАСТРОЙКИ ====================

# ==================== РАСШИРЕННЫЕ НАСТРОЙКИ ====================

@dp.callback_query(lambda c: c.data.startswith("advanced_settings_"))
async def advanced_settings(query: CallbackQuery, state: FSMContext = None):
    """Расширенные настройки пресета"""
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    preset = db.get_preset(preset_id)

    if not preset:
        await query.message.edit_text("❌ Пресет не найден")
        return

    # Получаем текущие настройки
    send_mode = preset[12] if len(preset) > 12 and preset[12] else 'sequential'
    parallel_chats = preset[13] if len(preset) > 13 and preset[13] else 1
    chunk_size = preset[15] if len(preset) > 15 and preset[15] else 1
    chunk_delay = preset[16] if len(preset) > 16 and preset[16] else 0

    mode_text = "⚡ Параллельный (несколько чатов сразу)" if send_mode == 'parallel' else "⏩ Последовательный (чат за чатом)"

    text = f"⚙️ **Расширенные настройки пресета**\n\n"
    text += f"📁 {preset[1]}\n\n"
    text += f"🔄 Режим отправки: {mode_text}\n"
    text += f"⚡ Параллельных чатов: {parallel_chats}\n"
    text += f"📦 Чатов в блоке: {chunk_size}\n"
    text += f"⏱ Задержка блока: {chunk_delay} сек\n\n"
    text += f"💡 **Пояснения:**\n"
    text += f"• **Параллельный режим** - аккаунт отправляет в N чатов ОДНОВРЕМЕННО\n"
    text += f"• **Блок чатов** - пауза после отправки в N чатов (суммарно по всем аккаунтам)\n"
    text += f"• **Круговая рассылка** - включается отдельной кнопкой в меню\n"

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="🔄 Режим отправки", callback_data=f"edit_send_mode_{preset_id}"),
        InlineKeyboardButton(text="⚡ Параллельных чатов", callback_data=f"edit_parallel_chats_{preset_id}")
    )
    kb.row(
        InlineKeyboardButton(text="📦 Чатов в блоке", callback_data=f"edit_chunk_size_{preset_id}"),
        InlineKeyboardButton(text="⏱ Задержка блока", callback_data=f"edit_chunk_delay_{preset_id}")
    )
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

    await query.message.edit_text(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("edit_send_mode_"))
async def edit_send_mode_callback(query: CallbackQuery, state: FSMContext):
    """Изменение режима отправки"""
    await query.answer()
    preset_id = int(query.data.split("_")[3])
    await state.update_data(edit_preset_id=preset_id)

    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="⏩ Последовательный", callback_data=f"set_send_mode_{preset_id}_sequential"),
        InlineKeyboardButton(text="⚡ Параллельный", callback_data=f"set_send_mode_{preset_id}_parallel")
    )
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"advanced_settings_{preset_id}"))

    await query.message.edit_text(
        "🔄 **Выберите режим отправки:**\n\n"
        "• **Последовательный** - аккаунт отправляет чат за чатом\n"
        "• **Параллельный** - аккаунт отправляет в несколько чатов ОДНОВРЕМЕННО",
        reply_markup=kb.as_markup()
    )


@dp.callback_query(lambda c: c.data.startswith("set_send_mode_"))
async def set_send_mode_callback(query: CallbackQuery, state: FSMContext):
    parts = query.data.split("_")
    preset_id = int(parts[3])
    send_mode = parts[4]

    db.update_preset_send_mode(preset_id, send_mode)
    await query.answer(f"✅ Режим изменен")
    await state.clear()

    # Показываем обновленное меню пресета
    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(query, preset)


@dp.callback_query(lambda c: c.data.startswith("edit_parallel_chats_"))
async def edit_parallel_chats_callback(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[3])
    await state.update_data(edit_preset_id=preset_id)
    await query.message.edit_text(
        "⚡ **Сколько чатов отправлять одновременно?**\n\n"
        "Введите число от 1 до 10:\n"
        "• 1 - последовательная отправка\n"
        "• 3 - отправка в 3 чата сразу\n"
        "• 5 - отправка в 5 чатов сразу\n\n"
        "⚠️ Рекомендуется 2-5 чатов:"
    )
    await state.set_state(PresetEdit.waiting_for_parallel_chats)


@dp.message(PresetEdit.waiting_for_parallel_chats)
async def process_parallel_chats(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        parallel_chats = int(message.text)
        if parallel_chats < 1 or parallel_chats > 20:
            await message.answer("❌ Введите число от 1 до 20")
            return

        data = await state.get_data()
        preset_id = data['edit_preset_id']
        db.update_preset_parallel_chats(preset_id, parallel_chats)
        await state.clear()

        await message.answer(f"✅ Установлено: {parallel_chats} чатов одновременно")

        # Возвращаемся в расширенные настройки через новое сообщение
        preset = db.get_preset(preset_id)
        if preset:
            # Показываем обновленные настройки
            send_mode = preset[12] if len(preset) > 12 and preset[12] else 'sequential'
            parallel_chats = preset[13] if len(preset) > 13 and preset[13] else 1
            chunk_size = preset[15] if len(preset) > 15 and preset[15] else 1
            chunk_delay = preset[16] if len(preset) > 16 and preset[16] else 0

            mode_text = "⚡ Параллельный (несколько чатов сразу)" if send_mode == 'parallel' else "⏩ Последовательный (чат за чатом)"

            text = f"⚙️ **Расширенные настройки пресета**\n\n"
            text += f"📁 {preset[1]}\n\n"
            text += f"🔄 Режим отправки: {mode_text}\n"
            text += f"⚡ Параллельных чатов: {parallel_chats}\n"
            text += f"📦 Чатов в блоке: {chunk_size}\n"
            text += f"⏱ Задержка блока: {chunk_delay} сек\n\n"

            kb = InlineKeyboardBuilder()
            kb.row(
                InlineKeyboardButton(text="🔄 Режим отправки", callback_data=f"edit_send_mode_{preset_id}"),
                InlineKeyboardButton(text="⚡ Параллельных чатов", callback_data=f"edit_parallel_chats_{preset_id}")
            )
            kb.row(
                InlineKeyboardButton(text="📦 Чатов в блоке", callback_data=f"edit_chunk_size_{preset_id}"),
                InlineKeyboardButton(text="⏱ Задержка блока", callback_data=f"edit_chunk_delay_{preset_id}")
            )
            kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

            await message.answer(text, parse_mode=None, reply_markup=kb.as_markup())

    except ValueError:
        await message.answer("❌ Введите число")


@dp.callback_query(lambda c: c.data.startswith("edit_chunk_size_"))
async def edit_chunk_size_callback(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[3])
    await state.update_data(edit_preset_id=preset_id)
    await query.message.edit_text(
        "📦 **Через сколько чатов делать паузу?**\n\n"
        "Введите число:\n"
        "• 0 - без паузы\n"
        "• 5 - пауза после каждых 5 чатов\n"
        "• 10 - пауза после каждых 10 чатов\n\n"
        "Введите число:"
    )
    await state.set_state(PresetEdit.waiting_for_chunk_size)


@dp.message(PresetEdit.waiting_for_chunk_size)
async def process_chunk_size(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        chunk_size = int(message.text)
        if chunk_size < 0:
            await message.answer("❌ Число не может быть отрицательным")
            return

        data = await state.get_data()
        preset_id = data['edit_preset_id']

        # Получаем текущий chunk_delay
        preset = db.get_preset(preset_id)
        chunk_delay = preset[16] if len(preset) > 16 else 0

        db.update_preset_chunk_settings(preset_id, chunk_size, chunk_delay)
        await state.clear()

        await message.answer(f"✅ Пауза будет после каждых {chunk_size} чатов")

        # Возвращаемся в расширенные настройки
        preset = db.get_preset(preset_id)
        if preset:
            send_mode = preset[12] if len(preset) > 12 and preset[12] else 'sequential'
            parallel_chats = preset[13] if len(preset) > 13 and preset[13] else 1
            chunk_size = preset[15] if len(preset) > 15 and preset[15] else 1
            chunk_delay = preset[16] if len(preset) > 16 and preset[16] else 0

            mode_text = "⚡ Параллельный (несколько чатов сразу)" if send_mode == 'parallel' else "⏩ Последовательный (чат за чатом)"

            text = f"⚙️ **Расширенные настройки пресета**\n\n"
            text += f"📁 {preset[1]}\n\n"
            text += f"🔄 Режим отправки: {mode_text}\n"
            text += f"⚡ Параллельных чатов: {parallel_chats}\n"
            text += f"📦 Чатов в блоке: {chunk_size}\n"
            text += f"⏱ Задержка блока: {chunk_delay} сек\n\n"

            kb = InlineKeyboardBuilder()
            kb.row(
                InlineKeyboardButton(text="🔄 Режим отправки", callback_data=f"edit_send_mode_{preset_id}"),
                InlineKeyboardButton(text="⚡ Параллельных чатов", callback_data=f"edit_parallel_chats_{preset_id}")
            )
            kb.row(
                InlineKeyboardButton(text="📦 Чатов в блоке", callback_data=f"edit_chunk_size_{preset_id}"),
                InlineKeyboardButton(text="⏱ Задержка блока", callback_data=f"edit_chunk_delay_{preset_id}")
            )
            kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

            await message.answer(text, parse_mode=None, reply_markup=kb.as_markup())

    except ValueError:
        await message.answer("❌ Введите число")


@dp.callback_query(lambda c: c.data.startswith("edit_chunk_delay_"))
async def edit_chunk_delay_callback(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[3])
    await state.update_data(edit_preset_id=preset_id)
    await query.message.edit_text(
        "⏱ **Длительность паузы (в секундах)**\n\n"
        "Введите число:\n"
        "• 0 - без паузы\n"
        "• 5 - пауза 5 секунд\n"
        "• 60 - пауза 1 минута\n\n"
        "Введите число:"
    )
    await state.set_state(PresetEdit.waiting_for_chunk_delay)


@dp.message(PresetEdit.waiting_for_chunk_delay)
async def process_chunk_delay(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        chunk_delay = int(message.text)
        if chunk_delay < 0:
            await message.answer("❌ Задержка не может быть отрицательной")
            return

        data = await state.get_data()
        preset_id = data['edit_preset_id']

        # Получаем текущий chunk_size
        preset = db.get_preset(preset_id)
        chunk_size = preset[15] if len(preset) > 15 else 1

        db.update_preset_chunk_settings(preset_id, chunk_size, chunk_delay)
        await state.clear()

        await message.answer(f"✅ Пауза установлена: {chunk_delay} сек")

        # Возвращаемся в расширенные настройки
        preset = db.get_preset(preset_id)
        if preset:
            send_mode = preset[12] if len(preset) > 12 and preset[12] else 'sequential'
            parallel_chats = preset[13] if len(preset) > 13 and preset[13] else 1
            chunk_size = preset[15] if len(preset) > 15 and preset[15] else 1
            chunk_delay = preset[16] if len(preset) > 16 and preset[16] else 0

            mode_text = "⚡ Параллельный (несколько чатов сразу)" if send_mode == 'parallel' else "⏩ Последовательный (чат за чатом)"

            text = f"⚙️ **Расширенные настройки пресета**\n\n"
            text += f"📁 {preset[1]}\n\n"
            text += f"🔄 Режим отправки: {mode_text}\n"
            text += f"⚡ Параллельных чатов: {parallel_chats}\n"
            text += f"📦 Чатов в блоке: {chunk_size}\n"
            text += f"⏱ Задержка блока: {chunk_delay} сек\n\n"

            kb = InlineKeyboardBuilder()
            kb.row(
                InlineKeyboardButton(text="🔄 Режим отправки", callback_data=f"edit_send_mode_{preset_id}"),
                InlineKeyboardButton(text="⚡ Параллельных чатов", callback_data=f"edit_parallel_chats_{preset_id}")
            )
            kb.row(
                InlineKeyboardButton(text="📦 Чатов в блоке", callback_data=f"edit_chunk_size_{preset_id}"),
                InlineKeyboardButton(text="⏱ Задержка блока", callback_data=f"edit_chunk_delay_{preset_id}")
            )
            kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

            await message.answer(text, parse_mode=None, reply_markup=kb.as_markup())

    except ValueError:
        await message.answer("❌ Введите число")


@dp.callback_query(lambda c: c.data.startswith("content_"))
async def preset_content_type(query: CallbackQuery, state: FSMContext):
    await query.answer()

    content_type = query.data.split("_")[1]
    await state.update_data(content_type=content_type)

    if content_type == 'forward':
        await query.message.edit_text(
            "🔄 **Введите username или ID чата, из которого будет пересылаться сообщение:**\n\n"
            "Например: @channel_name или -1001234567890\n\n"
            "Будет переслано последнее сообщение из этого чата"
        )
        await state.set_state(PresetCreation.forward_from)
    elif content_type == 'forwarded':
        await query.message.edit_text(
            "📎 **Перешлите сообщение, которое нужно рассылать:**\n\n"
            "Просто перешлите любое сообщение (текст, фото, видео) в этот чат\n\n"
            "Сообщение будет сохранено и использовано для рассылки"
        )
        await state.set_state(PresetCreation.forwarded_message)
    elif content_type in ['photo', 'video', 'document']:
        await query.message.edit_text(
            f"📎 **Отправьте {content_type} файл:**\n\n"
            "Просто отправьте файл в этот чат\n\n"
            "Также можно добавить подпись к файлу"
        )
        await state.set_state(PresetCreation.media_path)
    else:
        await query.message.edit_text(
            "📝 **Введите текст сообщения (подпись для медиа):**\n\n"
            "Поддерживается форматирование:\n"
            "**жирный** __курсив__ ~~зачеркнутый~~ `моноширинный`\n"
            "Ссылки автоматически определяются"
        )
        await state.set_state(PresetCreation.message_text)


@dp.callback_query(lambda c: c.data.startswith("toggle_round_robin_"))
async def toggle_round_robin(query: CallbackQuery):
    """Включение/выключение круговой рассылки"""
    preset_id = int(query.data.split("_")[3])

    # Получаем текущий статус
    current_status = db.get_preset_round_robin(preset_id)

    # Меняем статус
    new_status = not current_status
    db.update_preset_round_robin(preset_id, new_status)

    # Показываем уведомление
    status_text = "ВКЛЮЧЕНА" if new_status else "ВЫКЛЮЧЕНА"
    await query.answer(f"🔄 Круговая рассылка {status_text}!")

    # Обновляем отображение меню пресета
    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(query, preset)


@dp.message(PresetCreation.forwarded_message)
async def preset_forwarded_message(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    preset_id = db.add_preset(name=data['name'], content_type='forwarded', is_formatted=False)

    success, forwarded_data = await client_manager.save_forwarded_message(message, preset_id)

    if not success:
        await message.answer(f"❌ Ошибка сохранения сообщения: {forwarded_data}")
        await state.clear()
        return

    await state.update_data(preset_id=preset_id)

    await message.answer(
        "✅ **Сообщение сохранено!**\n\n"
        f"📝 Текст: {forwarded_data['text'][:100]}...\n"
        f"{'📎 Есть медиа' if forwarded_data['has_media'] else '📎 Без медиа'}\n\n"
        "⏱ **Введите минимальную задержку между сообщениями (в секундах):**\n\n(по умолчанию 5)"
    )
    await state.set_state(PresetCreation.delay_min)


@dp.message(PresetCreation.forward_from)
async def preset_forward_from(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    await state.update_data(forward_from=message.text.strip())
    await message.answer("⏱ **Введите минимальную задержку между сообщениями (в секундах):**\n\n(по умолчанию 5)")
    await state.set_state(PresetCreation.delay_min)


@dp.message(PresetCreation.message_text)
async def preset_text(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    await state.update_data(message_text=message.text, is_formatted=True)
    data = await state.get_data()
    content_type = data.get('content_type')

    if content_type in ['photo', 'video', 'document']:
        await message.answer(f"📎 **Отправьте {content_type} файл:**\n\nПросто отправьте файл в этот чат")
        await state.set_state(PresetCreation.media_path)
    else:
        await message.answer("⏱ **Введите минимальную задержку между сообщениями (в секундах):**\n\n(по умолчанию 5)")
        await state.set_state(PresetCreation.delay_min)


@dp.message(PresetCreation.media_path)
async def preset_media(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    if message.photo:
        file = message.photo[-1]
        file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}.jpg"
    elif message.video:
        file = message.video
        file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}.mp4"
    elif message.document:
        file = message.document
        file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}_{file.file_name}"
    else:
        await message.answer("❌ Отправьте фото, видео или документ")
        return

    os.makedirs("media", exist_ok=True)
    await bot.download(file, file_path)
    await state.update_data(media_path=file_path)

    await message.answer("⏱ **Введите минимальную задержку между сообщениями (в секундах):**\n\n(по умолчанию 5)")
    await state.set_state(PresetCreation.delay_min)


@dp.message(PresetCreation.delay_min)
async def preset_delay_min(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        delay_min = int(message.text) if message.text.strip() else 5
        await state.update_data(delay_min=delay_min)
        await message.answer("⏱ **Введите максимальную задержку между сообщениями (в секундах):**\n\n(по умолчанию 10)")
        await state.set_state(PresetCreation.delay_max)
    except ValueError:
        await message.answer("❌ Введите число")


@dp.message(PresetCreation.delay_max)
async def preset_delay_max(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        delay_max = int(message.text) if message.text.strip() else 10
        data = await state.get_data()

        if data.get('delay_min', 5) > delay_max:
            await message.answer("❌ Максимальная задержка не может быть меньше минимальной!")
            return

        await state.update_data(delay_max=delay_max)
        await message.answer("⏳ **Введите длительность рассылки (в минутах):**\n\n(по умолчанию 60)")
        await state.set_state(PresetCreation.duration)
    except ValueError:
        await message.answer("❌ Введите число")


@dp.message(PresetCreation.duration)
async def preset_duration(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    try:
        duration = int(message.text) if message.text.strip() else 60
        data = await state.get_data()

        if 'preset_id' in data:
            preset_id = data['preset_id']
            db.update_preset_delays(preset_id, data['delay_min'], data['delay_max'])
            db.update_preset_duration(preset_id, duration)
            if 'name' in data:
                db.update_preset_name(preset_id, data['name'])
        else:
            preset_id = db.add_preset(
                name=data['name'],
                content_type=data.get('content_type', 'text'),
                message_text=data.get('message_text', ''),
                media_path=data.get('media_path'),
                delay_min=data['delay_min'],
                delay_max=data['delay_max'],
                duration=duration,
                forward_from=data.get('forward_from'),
                is_formatted=data.get('is_formatted', False),
                forwarded_data=data.get('forwarded_data')
            )

        await state.clear()

        await message.answer(
            f"✅ **Пресет создан!**\n\n"
            f"Название: {data['name']}\n"
            f"Тип: {data.get('content_type', 'text')}\n"
            f"Задержка: {data.get('delay_min', 5)}-{data.get('delay_max', 10)} сек\n"
            f"Длительность: {duration} мин",
            reply_markup=main_keyboard()
        )
    except ValueError:
        await message.answer("❌ Введите число")


# ==================== ОТОБРАЖЕНИЕ МЕНЮ ПРЕСЕТА ====================
async def preset_menu_display(target, preset):
    """Отображение меню пресета с информацией о настройках"""
    chats = db.get_chats(preset[0])
    is_active = any(broadcast_manager.is_active(preset[0], acc[0]) for acc in db.get_accounts())
    status_text = "🟢 Активна" if is_active else "⚪ Неактивна"
    content_emoji = {'text': '📝', 'photo': '🖼', 'video': '🎬', 'document': '📄', 'forward': '🔄', 'forwarded': '📎'}.get(
        preset[2], '📝')

    # Получаем статус круговой рассылки
    round_robin_enabled = db.get_preset_round_robin(preset[0])
    rr_text = "🟢 Включена" if round_robin_enabled else "🔴 Выключена"

    # ✅ ПОЛУЧАЕМ НАСТРОЙКИ ИЗ ПРЕСЕТА (ОНИ УЖЕ В БАЗЕ)
    send_mode = preset[12] if len(preset) > 12 and preset[12] else 'sequential'
    parallel_chats = preset[13] if len(preset) > 13 and preset[13] else 1
    chunk_size = preset[15] if len(preset) > 15 and preset[15] else 1
    chunk_delay = preset[16] if len(preset) > 16 and preset[16] else 0

    text = f"{content_emoji} **Пресет: {preset[1]}**\n\n"
    text += f"{status_text}\n"
    text += f"🔄 Круговая рассылка: {rr_text}\n"

    # Тип контента
    if preset[2] == 'forward':
        text += f"🔄 Пересылка из: {preset[8]}\n"
    elif preset[2] == 'forwarded' and preset[10]:
        try:
            data = json.loads(preset[10])
            text += f"📎 Пересланное сообщение\n"
            text += f"📝 Текст: {data.get('text', '')[:100] if data.get('text') else 'Нет текста'}...\n"
            text += f"{'📎 Есть медиа' if data.get('has_media') else '📎 Без медиа'}\n"
        except:
            text += f"📎 Пересланное сообщение (ошибка парсинга)\n"
    elif preset[2] in ['photo', 'video', 'document']:
        if preset[4]:
            text += f"📎 Медиа: {os.path.basename(preset[4])}\n"
        if preset[3]:
            text += f"📝 Подпись: {preset[3][:100] if preset[3] else 'Нет подписи'}...\n"
    else:
        message_text = preset[3] if preset[3] else "Нет текста"
        if preset[9]:
            text += f"📝 Текст (с форматированием): {message_text[:100]}...\n"
        else:
            text += f"📝 Текст: {message_text[:100]}...\n"

    # ⏱ ОСНОВНЫЕ НАСТРОЙКИ
    text += f"⏱ Задержка: {preset[5] if preset[5] else 5}-{preset[6] if preset[6] else 10} сек\n"
    text += f"⏳ Длительность: {preset[7] if preset[7] else 60} мин\n"
    text += f"📊 Чатов в списке: {len(chats)}\n"

    # ✅ ПОКАЗЫВАЕМ СОХРАНЕННЫЕ НАСТРОЙКИ
    if send_mode == 'parallel':
        text += f"⚡ Параллельный режим: {parallel_chats} чата(ов) одновременно\n"
    else:
        text += f"⏩ Последовательный режим: чат за чатом\n"

    if chunk_size > 0 and chunk_delay > 0:
        text += f"📦 Блок {chunk_size} чатов, пауза {chunk_delay} сек\n"
    elif chunk_size > 0:
        text += f"📦 Блок {chunk_size} чатов, пауза: нет\n"
    elif chunk_delay > 0:
        text += f"📦 Пауза {chunk_delay} сек (без блока)\n"

    cycle_delay = preset[11] if len(preset) > 11 and preset[11] else 0
    if cycle_delay > 0:
        text += f"🔄 Задержка между циклами: {cycle_delay} сек\n"

    # Информация о круговой рассылке
    if round_robin_enabled:
        accounts = db.get_accounts()
        text += f"\n💡 **Круговая рассылка активна:**\n"
        text += f"   • Чаты будут распределены между аккаунтами\n"
        text += f"   • Доступно аккаунтов: {len(accounts)}\n"
        text += f"   • Каждый аккаунт получит ~{len(chats) // max(len(accounts), 1)} чатов\n"

    # Активные рассылки
    active_broadcasts_info = broadcast_manager.get_info(preset[0])
    if active_broadcasts_info:
        text += "\n--- Активные рассылки ---\n"
        for acc_id, acc_data in active_broadcasts_info.items():
            if acc_data['status'] in ['running', 'flood_wait']:
                account = db.get_account(acc_id)
                acc_phone = account[1] if account else str(acc_id)
                progress = acc_data['sent'] / acc_data['total'] * 100 if acc_data['total'] > 0 else 0

                time_text = ""
                if acc_data.get('duration_minutes'):
                    elapsed = time.time() - acc_data['start_time']
                    remaining_seconds = (acc_data['duration_minutes'] * 60) - elapsed
                    if remaining_seconds > 0:
                        remaining_minutes = int(remaining_seconds // 60)
                        remaining_sec = int(remaining_seconds % 60)
                        time_text = f" | ⏳ Осталось: {remaining_minutes}м {remaining_sec}с"

                if acc_data['status'] == 'flood_wait':
                    wait_until = acc_data.get('flood_wait_until', 0)
                    wait_left = int(wait_until - time.time())
                    if wait_left > 0:
                        text += f"👤 {acc_phone}: {acc_data['sent']}/{acc_data['total']} ({progress:.1f}%) ⏳ FloodWait {wait_left} сек{time_text}\n"
                    else:
                        text += f"👤 {acc_phone}: {acc_data['sent']}/{acc_data['total']} ({progress:.1f}%){time_text}\n"
                else:
                    text += f"👤 {acc_phone}: {acc_data['sent']}/{acc_data['total']} ({progress:.1f}%){time_text}\n"

    if isinstance(target, CallbackQuery):
        try:
            await target.message.edit_text(text, parse_mode=None, reply_markup=preset_menu_keyboard(preset[0]))
        except TelegramBadRequest as e:
            if "message is not modified" not in str(e):
                raise e
    else:
        await target.answer(text, parse_mode=None, reply_markup=preset_menu_keyboard(preset[0]))


@dp.callback_query(lambda c: c.data.startswith("preset_menu_"))
async def preset_menu(query: CallbackQuery):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    preset = db.get_preset(preset_id)
    if not preset:
        await query.message.edit_text("Пресет не найден")
        return
    await preset_menu_display(query, preset)


# ==================== ИЗМЕНЕНИЕ ТИПА КОНТЕНТА ====================

@dp.callback_query(lambda c: c.data.startswith("content_"), PresetEdit.waiting_for_new_content_type)
async def edit_preset_content_type(query: CallbackQuery, state: FSMContext):
    content_type = query.data.split("_")[1]
    data = await state.get_data()
    preset_id = data['edit_preset_id']
    await state.update_data(new_content_type=content_type, edit_preset_id=preset_id)

    if content_type == 'forward':
        await query.message.edit_text(
            "🔄 **Введите username или ID чата, из которого будет пересылаться сообщение:**\n\n"
            "Например: @channel_name или -1001234567890\n\n"
            "Будет переслано последнее сообщение из этого чата"
        )
        await state.set_state(PresetEdit.waiting_for_forward_from)
    elif content_type == 'forwarded':
        await query.message.edit_text(
            "📎 **Перешлите сообщение, которое нужно рассылать:**\n\n"
            "Просто перешлите любое сообщение (текст, фото, видео) в этот чат\n\n"
            "Сообщение будет сохранено и использовано для рассылки"
        )
        await state.set_state(PresetEdit.waiting_for_forwarded)
    else:
        await query.message.edit_text(
            "📝 **Отправьте текст или медиа-файл:**\n\n"
            "• Для текста - просто введите текст\n"
            "• Для фото/видео/документа - отправьте файл\n\n"
            "Также можно добавить подпись к файлу"
        )
        await state.set_state(PresetEdit.waiting_for_media_or_text)
    await query.answer()


@dp.message(PresetEdit.waiting_for_media_or_text)
async def process_media_or_text(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    preset_id = data.get('edit_preset_id')
    new_content_type = data.get('new_content_type')

    # Если это текст
    if message.text and not message.photo and not message.video and not message.document:
        db.update_preset_content_type(preset_id, new_content_type)
        db.update_preset_text(preset_id, message.text)
        db.update_preset_media(preset_id, None)
        db.update_preset_forwarded_data(preset_id, None)
        db.update_preset_forward_from(preset_id, None)
        await state.clear()
        await message.answer(f"✅ **Пресет обновлен!**\n\nТип контента: Текст\nТекст: {message.text[:100]}...")

    # Если это медиа
    elif message.photo or message.video or message.document:
        if message.photo:
            file = message.photo[-1]
            file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}.jpg"
            media_type = 'photo'
        elif message.video:
            file = message.video
            file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}.mp4"
            media_type = 'video'
        else:
            file = message.document
            file_path = f"media/{datetime.now().timestamp()}_{file.file_unique_id}_{file.file_name}"
            media_type = 'document'

        os.makedirs("media", exist_ok=True)
        await bot.download(file, file_path)

        db.update_preset_content_type(preset_id, new_content_type)
        db.update_preset_media(preset_id, file_path)
        db.update_preset_text(preset_id, message.caption or "")
        db.update_preset_forwarded_data(preset_id, None)
        db.update_preset_forward_from(preset_id, None)
        await state.clear()
        await message.answer(f"✅ **Пресет обновлен!**\n\nТип контента: {media_type}\nМедиа сохранено")
    else:
        await message.answer("❌ Отправьте текст, фото, видео или документ")
        return

    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(message, preset)


@dp.message(PresetEdit.waiting_for_forward_from)
async def edit_preset_forward_from(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    preset_id = data['edit_preset_id']
    forward_from = message.text.strip()
    new_content_type = data.get('new_content_type', 'forward')

    db.update_preset_content_type(preset_id, new_content_type)
    db.update_preset_forward_from(preset_id, forward_from)
    db.update_preset_text(preset_id, None)
    db.update_preset_media(preset_id, None)
    db.update_preset_forwarded_data(preset_id, None)

    await state.clear()
    await message.answer(f"✅ **Пресет обновлен!**\n\nТип контента: Пересылка из чата\nИсточник: {forward_from}")

    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(message, preset)


@dp.message(PresetEdit.waiting_for_forwarded)
async def process_new_forwarded(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return

    data = await state.get_data()
    preset_id = data.get('edit_preset_id')
    new_content_type = data.get('new_content_type')

    if new_content_type:
        db.update_preset_content_type(preset_id, new_content_type)

    success, forwarded_data = await client_manager.save_forwarded_message(message, preset_id)

    if not success:
        await message.answer(f"❌ Ошибка сохранения сообщения: {forwarded_data}")
        await state.clear()
        return

    db.update_preset_text(preset_id, None)
    db.update_preset_media(preset_id, None)
    db.update_preset_forward_from(preset_id, None)

    await state.clear()
    await message.answer(
        f"✅ **Пресет обновлен!**\n\nТип контента: Пересланное сообщение\n📝 Текст: {forwarded_data['text'][:100]}...\n{'📎 Есть медиа' if forwarded_data['has_media'] else '📎 Без медиа'}")

    preset = db.get_preset(preset_id)
    if preset:
        await preset_menu_display(message, preset)


# ==================== РЕДАКТИРОВАНИЕ ЗАДЕРЖКИ ====================
@dp.callback_query(lambda c: c.data.startswith("edit_delay_"))
async def edit_delay(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    await state.update_data(edit_id=preset_id)
    await query.message.edit_text("⏱ **Введите минимальную задержку (в секундах):**")
    await state.set_state(PresetEdit.waiting_for_new_delay_min)


@dp.message(PresetEdit.waiting_for_new_delay_min)
async def process_new_delay_min(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return
    try:
        delay_min = int(message.text)
        await state.update_data(delay_min=delay_min)
        await message.answer("⏱ **Введите максимальную задержку (в секундах):**")
        await state.set_state(PresetEdit.waiting_for_new_delay_max)
    except ValueError:
        await message.answer("❌ Введите число")


@dp.message(PresetEdit.waiting_for_new_delay_max)
async def process_new_delay_max(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return
    try:
        delay_max = int(message.text)
        data = await state.get_data()
        preset_id = data['edit_id']
        delay_min = data['delay_min']

        if delay_min > delay_max:
            await message.answer("❌ Максимальная задержка не может быть меньше минимальной!")
            return

        db.update_preset_delays(preset_id, delay_min, delay_max)
        await state.clear()
        preset = db.get_preset(preset_id)
        if preset:
            await preset_menu_display(message, preset)
    except ValueError:
        await message.answer("❌ Введите число")


# ==================== РЕДАКТИРОВАНИЕ ДЛИТЕЛЬНОСТИ ====================
@dp.callback_query(lambda c: c.data.startswith("edit_duration_"))
async def edit_duration(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    await state.update_data(edit_id=preset_id)
    await query.message.edit_text("⏳ **Введите новую длительность (в минутах):**")
    await state.set_state(PresetEdit.waiting_for_new_duration)


@dp.message(PresetEdit.waiting_for_new_duration)
async def process_new_duration(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return
    try:
        duration = int(message.text)
        data = await state.get_data()
        db.update_preset_duration(data['edit_id'], duration)
        await state.clear()
        preset = db.get_preset(data['edit_id'])
        if preset:
            await preset_menu_display(message, preset)
    except ValueError:
        await message.answer("❌ Введите число")


# ==================== УПРАВЛЕНИЕ ЧАТАМИ ====================
@dp.callback_query(lambda c: c.data.startswith("view_chats_"))
async def view_chats(query: CallbackQuery):
    await query.answer()

    parts = query.data.split("_")
    preset_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0

    chats = db.get_chats(preset_id)
    total_chats = len(chats)
    total_pages = (total_chats + CHATS_PER_PAGE - 1) // CHATS_PER_PAGE if total_chats > 0 else 1

    start_idx = page * CHATS_PER_PAGE
    end_idx = min(start_idx + CHATS_PER_PAGE, total_chats)
    current_chats = chats[start_idx:end_idx]

    text = f"📋 **Список чатов в пресете**\n\n"
    text += f"📊 **Всего чатов:** {total_chats}\n"
    text += f"📄 **Страница:** {page + 1} / {total_pages}\n\n"

    if current_chats:
        for i, chat in enumerate(current_chats, start=start_idx + 1):
            chat_id = chat[2]
            chat_title = chat[3] if chat[3] else "Без названия"

            # Пытаемся получить username чата (если есть)
            chat_username = ""
            try:
                # Проверяем, есть ли username в самом чате
                if chat_id.startswith('-100'):
                    # Супергруппа или канал
                    pass
                elif chat_id.startswith('-'):
                    # Группа
                    pass
                else:
                    # Пользователь
                    pass
            except:
                pass

            # Обрезаем длинные названия
            if len(chat_title) > 35:
                chat_title = chat_title[:32] + "..."

            text += f"{i}. **{chat_title}**\n"
            text += f"   🆔 ID: `{chat_id}`\n"
            text += f"\n"
    else:
        text += "Список чатов пуст.\n"

    # Создаём клавиатуру
    kb = InlineKeyboardBuilder()

    # Кнопки управления страницами
    nav_buttons = []
    if page > 0:
        nav_buttons.append(InlineKeyboardButton(text="◀️ Назад", callback_data=f"view_chats_{preset_id}_{page - 1}"))
    if page < total_pages - 1 and total_chats > 0:
        nav_buttons.append(InlineKeyboardButton(text="Вперед ▶️", callback_data=f"view_chats_{preset_id}_{page + 1}"))

    if nav_buttons:
        kb.row(*nav_buttons)

    # Кнопки удаления для чатов на текущей странице
    for i, chat in enumerate(current_chats, start=start_idx + 1):
        chat_title = chat[3] if chat[3] else "Без названия"
        short_title = chat_title[:20] + "..." if len(chat_title) > 20 else chat_title
        kb.row(InlineKeyboardButton(
            text=f"❌ {i}. {short_title}",
            callback_data=f"delchat_{chat[0]}_{preset_id}_{page}"
        ))

    # Кнопки действий
    action_buttons = []
    action_buttons.append(InlineKeyboardButton(text="➕ Добавить чат", callback_data=f"add_chat_menu_{preset_id}"))
    if total_chats > 0:
        action_buttons.append(InlineKeyboardButton(text="🗑 Очистить все", callback_data=f"clear_chats_{preset_id}"))
    action_buttons.append(InlineKeyboardButton(text="⚠️ Ошибки", callback_data=f"show_preset_errors_{preset_id}"))

    kb.row(*action_buttons)
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

    await query.message.edit_text(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("show_preset_errors_"))
async def show_preset_errors(query: CallbackQuery):
    """Показывает ошибки для конкретного пресета"""
    preset_id = int(query.data.split("_")[3])
    errors = db.get_chat_errors(preset_id, unresolved_only=True)
    preset = db.get_preset(preset_id)

    if not errors:
        await query.answer("Нет ошибок в этом пресете", show_alert=True)
        return

    text = f"⚠️ **Ошибки пресета: {preset[1]}**\n\n"
    kb = InlineKeyboardBuilder()

    for error in errors:
        error_id, preset_id, chat_id, chat_title, chat_username, error_text, error_time = error

        text += f"📌 **{chat_title}**\n"
        if chat_username and chat_username != chat_title:
            text += f"👤 {chat_username}\n"
        text += f"❌ {error_text[:100]}...\n"
        text += f"🕐 {error_time.strftime('%H:%M:%S %d.%m')}\n\n"

        kb.row(InlineKeyboardButton(
            text=f"🗑 Удалить чат: {chat_title[:25]}",
            callback_data=f"delete_error_chat_{preset_id}_{chat_id}"
        ))

    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"view_chats_{preset_id}_0"))

    await query.message.edit_text(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("delchat_"))
async def delete_chat(query: CallbackQuery):
    await query.answer("✅ Чат удален")

    parts = query.data.split("_")
    chat_id = int(parts[1])
    preset_id = int(parts[2])
    page = int(parts[3]) if len(parts) > 3 else 0

    # Получаем информацию о чате перед удалением
    chat = db.get_chat_by_id(preset_id, str(chat_id))
    chat_id_str = str(chat[2]) if chat else None

    # Удаляем чат из БД
    db.delete_chat(chat_id)

    # Удаляем ошибки для этого чата
    if chat_id_str:
        db.delete_chat_errors(chat_id_str, preset_id)

    # ✅ ОБНОВЛЯЕМ АКТИВНЫЕ РАССЫЛКИ
    accounts = db.get_accounts()
    for acc in accounts:
        if broadcast_manager.is_active(preset_id, acc[0]):
            await client_manager.update_active_broadcast_chats(preset_id, acc[0])

    # Возвращаемся к списку на той же странице
    await view_chats(query)


@dp.callback_query(lambda c: c.data.startswith("clear_chats_") and not c.data.startswith("confirm_clear_"))
async def clear_chats_confirm(query: CallbackQuery):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Да", callback_data=f"confirm_clear_{preset_id}"),
        InlineKeyboardButton(text="❌ Нет", callback_data=f"view_chats_{preset_id}")
    )
    await query.message.edit_text("❓ **Очистить все чаты?**", parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("confirm_clear_"))
async def clear_chats(query: CallbackQuery):
    await query.answer("✅ Все чаты удалены")
    preset_id = int(query.data.split("_")[2])
    db.clear_chats(preset_id)
    await view_chats(query)


# ==================== ДОБАВЛЕНИЕ ЧАТА ====================
@dp.callback_query(lambda c: c.data.startswith("add_chat_menu_"))
async def add_chat_menu(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[3])
    await state.update_data(preset_id=preset_id)
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="🔤 По username", callback_data="add_by_username"),
        InlineKeyboardButton(text="📋 Из аккаунта", callback_data="add_from_account")
    )
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"view_chats_{preset_id}"))
    await query.message.edit_text("📥 **Выберите способ добавления чата:**", reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data == "add_by_username")
async def add_by_username(query: CallbackQuery, state: FSMContext):
    await query.answer()
    accounts = db.get_accounts()
    if not accounts:
        await query.message.edit_text("❌ Нет аккаунтов")
        return
    data = await state.get_data()
    preset_id = data['preset_id']
    kb = InlineKeyboardBuilder()
    for acc in accounts:
        kb.row(InlineKeyboardButton(text=f"📱 {acc[1]}", callback_data=f"select_acc_username_{acc[0]}"))
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"add_chat_menu_{preset_id}"))
    await query.message.edit_text("📱 **Выберите аккаунт для поиска:**", reply_markup=kb.as_markup())
    await state.set_state(PresetEdit.waiting_for_account)


@dp.callback_query(lambda c: c.data.startswith("select_acc_username_"))
async def select_acc_username(query: CallbackQuery, state: FSMContext):
    await query.answer()
    account_id = int(query.data.split("_")[3])
    await state.update_data(account_id=account_id)
    await query.message.edit_text("🔤 **Введите username чата** (например @channel_name):")
    await state.set_state(PresetEdit.waiting_for_username)


@dp.message(PresetEdit.waiting_for_username)
async def process_username(message: Message, state: FSMContext):
    if message.text == "❌ Отмена":
        await state.clear()
        await message.answer("Отменено", reply_markup=main_keyboard())
        return
    data = await state.get_data()
    preset_id = data['preset_id']
    account_id = data['account_id']
    username = message.text.strip()
    if not username.startswith('@'):
        username = '@' + username
    await message.answer("🔄 **Поиск чата...**")
    chat = await client_manager.resolve_username(account_id, username)
    if not chat:
        await message.answer("❌ **Чат не найден** или нет доступа", reply_markup=main_keyboard())
        await state.clear()
        return
    if db.chat_exists(preset_id, chat['id']):
        await message.answer("⚠️ **Этот чат уже добавлен в пресет!**", reply_markup=main_keyboard())
        await state.clear()
        return
    db.add_chat(preset_id, chat['id'], chat['title'])
    await state.clear()
    await message.answer(f"✅ **Чат добавлен!**\n\nНазвание: {chat['title']}", reply_markup=main_keyboard())


@dp.callback_query(lambda c: c.data == "add_from_account")
async def add_from_account(query: CallbackQuery, state: FSMContext):
    await query.answer()
    data = await state.get_data()
    preset_id = data['preset_id']
    accounts = db.get_accounts()
    if not accounts:
        await query.message.edit_text("❌ Нет аккаунтов")
        return
    kb = InlineKeyboardBuilder()
    for acc in accounts:
        kb.row(InlineKeyboardButton(text=f"📱 {acc[1]}", callback_data=f"import_chats_{preset_id}_{acc[0]}"))
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"add_chat_menu_{preset_id}"))
    await query.message.edit_text("📱 **Выберите аккаунт для импорта чатов:**", reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("import_chats_"))
async def import_chats(query: CallbackQuery):
    await query.answer("🔄 Импорт чатов...", show_alert=False)

    parts = query.data.split("_")
    preset_id = int(parts[2])
    account_id = int(parts[3])

    await query.message.edit_text("🔄 **Импорт чатов...**\n\nПожалуйста, подождите.")

    chats = await client_manager.parse_chats(account_id)

    if not chats:
        await query.message.edit_text("❌ **Нет чатов**", reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data=f"add_chat_menu_{preset_id}")]]))
        return

    added = 0
    already_exists = 0

    existing_chats = db.get_chats(preset_id)
    existing_ids = {chat[2] for chat in existing_chats}

    for chat in chats:
        try:
            if chat['id'] in existing_ids:
                already_exists += 1
                continue
            if db.add_chat(preset_id, chat['id'], chat['title']):
                added += 1
                existing_ids.add(chat['id'])
        except Exception as e:
            logger.error(f"Ошибка: {e}")

    result_text = f"✅ **Импорт завершен!**\n\n➕ Добавлено: {added}\n⏭️ Уже существовали: {already_exists}\n📊 Всего чатов в аккаунте: {len(chats)}"

    await query.message.edit_text(result_text, parse_mode=None, reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="📋 К списку чатов", callback_data=f"view_chats_{preset_id}")]]))


# ==================== ИМПОРТ ПАПОК ====================
@dp.callback_query(lambda c: c.data.startswith("from_folder_"))
async def from_folder(query: CallbackQuery, state: FSMContext):
    await query.answer()

    preset_id = int(query.data.split("_")[2])
    await state.update_data(preset_id=preset_id)

    accounts = db.get_accounts()
    if not accounts:
        await query.message.edit_text("❌ Нет аккаунтов")
        return

    kb = InlineKeyboardBuilder()
    for acc in accounts:
        kb.row(InlineKeyboardButton(text=f"📱 {acc[1]}", callback_data=f"select_folder_{acc[0]}"))
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

    await query.message.edit_text("📱 **Выберите аккаунт для просмотра папок:**", reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("select_folder_"))
async def select_folder(query: CallbackQuery, state: FSMContext):
    await query.answer()

    account_id = int(query.data.split("_")[2])
    data = await state.get_data()
    preset_id = data['preset_id']

    await query.message.edit_text("🔄 **Загрузка папок...**")

    folders = await client_manager.parse_folders(account_id)

    if not folders:
        await query.message.edit_text("❌ **Нет папок с чатами**", reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}")]]))
        return

    kb = InlineKeyboardBuilder()
    for i, folder in enumerate(folders):
        if folder['chats']:
            kb.row(InlineKeyboardButton(text=f"📁 {folder['title']} ({len(folder['chats'])} чатов)",
                                        callback_data=f"import_folder_{preset_id}_{account_id}_{i}"))
    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

    await query.message.edit_text(
        f"📂 **Найдено папок: {len([f for f in folders if f['chats']])}**\n\n"
        f"Выберите папку для импорта:",
        reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("import_folder_"))
async def import_folder(query: CallbackQuery):
    await query.answer("🔄 Импорт чатов...", show_alert=False)

    parts = query.data.split("_")
    preset_id = int(parts[2])
    account_id = int(parts[3])
    folder_index = int(parts[4])

    await query.message.edit_text("🔄 **Импорт чатов из папки...**\n\nПожалуйста, подождите.")

    folders = await client_manager.parse_folders(account_id)

    if not folders or folder_index >= len(folders):
        await query.message.edit_text("❌ **Папка не найдена**", reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}")]]))
        return

    folder = folders[folder_index]
    added = 0
    already_exists = 0

    existing_chats = db.get_chats(preset_id)
    existing_ids = {chat[2] for chat in existing_chats}

    for chat in folder['chats']:
        try:
            if chat['id'] in existing_ids:
                already_exists += 1
                continue
            if db.add_chat(preset_id, chat['id'], chat['title']):
                added += 1
                existing_ids.add(chat['id'])
        except Exception as e:
            logger.error(f"Ошибка при добавлении чата {chat.get('title', 'Unknown')}: {e}")

    result_text = f"📁 **Импорт из папки: {folder['title']}**\n\n✅ **Добавлено:** {added}\n⏭️ **Уже существовали:** {already_exists}\n\n📊 **Всего чатов в папке:** {len(folder['chats'])}"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 К списку чатов", callback_data=f"view_chats_{preset_id}")],
        [InlineKeyboardButton(text="🔙 Назад в меню", callback_data=f"preset_menu_{preset_id}")]
    ])

    await query.message.edit_text(result_text, parse_mode=None, reply_markup=kb)


# ==================== ЗАПУСК РАССЫЛКИ ====================
@dp.callback_query(lambda c: c.data.startswith("run_preset_"))
async def run_preset(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    chats = db.get_chats(preset_id)

    if not chats:
        await query.answer("❌ Нет чатов в пресете!", show_alert=True)
        return

    accounts = db.get_accounts()
    if not accounts:
        await query.answer("❌ Нет аккаунтов!", show_alert=True)
        return

    # Получаем настройки
    preset = db.get_preset(preset_id)
    send_mode = preset[12] if len(preset) > 12 else 'sequential'
    round_robin_enabled = db.get_preset_round_robin(preset_id)  # Берем из БД

    # Фильтруем свободные аккаунты
    available_accounts = []
    for acc in accounts:
        if not broadcast_manager.is_active(preset_id, acc[0]):
            available_accounts.append(acc)

    if not available_accounts:
        await query.answer("❌ Нет доступных аккаунтов!", show_alert=True)
        return

    mode_text = "⚡ ПАРАЛЛЕЛЬНЫЙ" if send_mode == 'parallel' else "⏩ ПОСЛЕДОВАТЕЛЬНЫЙ"
    rr_status = "ВКЛЮЧЕНА" if round_robin_enabled else "ВЫКЛЮЧЕНА"

    # Создаем клавиатуру в зависимости от режима
    kb = InlineKeyboardBuilder()

    if round_robin_enabled:
        # При круговой рассылке можно выбрать несколько аккаунтов
        text = f"👥 **Выберите аккаунты для круговой рассылки**\n\n"
        text += f"📁 Пресет: {preset[1]}\n"
        text += f"🔄 Режим: {mode_text}\n"
        text += f"🔄 Круговая рассылка: {rr_status}\n"
        text += f"📊 Чатов: {len(chats)}\n"
        text += f"👥 Доступно аккаунтов: {len(available_accounts)}\n\n"
        text += f"💡 **При круговой рассылке:**\n"
        text += f"• Аккаунты будут работать ПО КРУГУ\n"
        text += f"• Каждый аккаунт получит свою часть чатов\n"
        text += f"• Можно выбрать несколько аккаунтов\n"
        text += f"• Аккаунты сохраняют свои позиции\n\n"
        text += f"✅ **Выберите аккаунты для рассылки:**"

        kb.row(InlineKeyboardButton(text="✅ ВЫБРАТЬ ВСЕ", callback_data=f"select_all_acc_{preset_id}"))
        for acc in available_accounts:
            kb.row(InlineKeyboardButton(text=f"⚪ {acc[1]}", callback_data=f"toggle_acc_{preset_id}_{acc[0]}"))
        kb.row(InlineKeyboardButton(text="🚀 ЗАПУСТИТЬ ВЫБРАННЫЕ", callback_data=f"start_selected_{preset_id}"))

        await state.update_data(selected_accounts=[], preset_id=preset_id)

    else:
        # Без круговой - только один аккаунт
        text = f"👤 **Выберите аккаунт для запуска рассылки**\n\n"
        text += f"📁 Пресет: {preset[1]}\n"
        text += f"🔄 Режим: {mode_text}\n"
        text += f"🔄 Круговая рассылка: {rr_status}\n"
        text += f"📊 Чатов: {len(chats)}\n"
        text += f"👥 Доступно аккаунтов: {len(available_accounts)}\n\n"
        text += f"💡 **Без круговой рассылки:**\n"
        text += f"• Один аккаунт отправляет все сообщения\n"
        text += f"• Можно выбрать только один аккаунт\n"

        for acc in available_accounts:
            kb.row(InlineKeyboardButton(text=f"⚪ {acc[1]}", callback_data=f"start_broadcast_{preset_id}_{acc[0]}"))

    kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))

    await query.message.edit_text(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.message(Command("clear_folders_cache"))
async def clear_folders_cache(message: Message):
    """Полностью очищает кэш папок в боте"""
    user_id = message.from_user.id
    if access_manager.get_role(user_id) != "owner":
        await message.answer("❌ Только владелец!")
        return

    # Очищаем кэш клиентов
    for phone in list(client_manager.clients.keys()):
        try:
            await client_manager.clients[phone].disconnect()
        except:
            pass
        del client_manager.clients[phone]

    await message.answer("✅ **Кэш папок очищен!**\n\nТеперь попробуйте снова импортировать папку.")

@dp.callback_query(lambda c: c.data.startswith("start_broadcast_"))
async def start_broadcast(query: CallbackQuery):
    parts = query.data.split("_")
    preset_id = int(parts[2])
    account_id = int(parts[3])

    if broadcast_manager.is_active(preset_id, account_id):
        await query.answer("❌ На этом аккаунте уже запущена рассылка!", show_alert=True)
        return

    chats = db.get_chats(preset_id)
    if not chats:
        await query.answer("❌ Нет чатов в пресете!", show_alert=True)
        return

    await query.answer(f"🚀 Запуск рассылки...", show_alert=False)
    asyncio.create_task(client_manager.run_broadcast(preset_id, account_id))

    accounts = db.get_accounts()
    available_accounts = []
    for acc in accounts:
        if not broadcast_manager.is_active(preset_id, acc[0]):
            available_accounts.append(acc)

    if available_accounts:
        kb = InlineKeyboardBuilder()
        for acc in available_accounts:
            kb.row(InlineKeyboardButton(text=f"⚪ {acc[1]}", callback_data=f"start_broadcast_{preset_id}_{acc[0]}"))
        kb.row(InlineKeyboardButton(text="🔙 Назад", callback_data=f"preset_menu_{preset_id}"))
        await query.message.edit_text(
            "👤 **Выберите аккаунт для запуска рассылки:**\n\n⚪ - свободен\n\n✅ Рассылка запущена!",
            reply_markup=kb.as_markup()
        )
    else:
        await query.message.edit_text(
            "✅ **Рассылка запущена!**\n\nНет свободных аккаунтов для дополнительных рассылок.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Назад к пресету", callback_data=f"preset_menu_{preset_id}")]
            ])
        )


# ==================== АКТИВНЫЕ РАССЫЛКИ ====================
@dp.message(F.text == "🚀 Активные рассылки")
async def active_broadcasts(message: Message):
    active = broadcast_manager.get_all_active()

    # ✅ ДОБАВЬТЕ ЭТОТ ЛОГ
    logger.info(f"📊 active_broadcasts: найдено {len(active)} активных рассылок")
    logger.info(f"📊 Содержимое active: {broadcast_manager.active}")

    if not active:
        await message.answer("📭 **Нет активных рассылок**")
        return

    text = "🚀 **Активные рассылки:**\n\n"
    kb = InlineKeyboardBuilder()

    for preset_id, account_id, data in active:
        preset = db.get_preset(preset_id)
        account = db.get_account(account_id)
        if preset and account:
            progress = data['sent'] / data['total'] * 100 if data['total'] > 0 else 0

            time_text = ""
            if data.get('duration_minutes'):
                elapsed = time.time() - data['start_time']
                remaining_seconds = (data['duration_minutes'] * 60) - elapsed
                if remaining_seconds > 0:
                    remaining_minutes = int(remaining_seconds // 60)
                    remaining_sec = int(remaining_seconds % 60)
                    time_text = f" | ⏳ Осталось: {remaining_minutes}м {remaining_sec}с"

            if data.get('status') == 'flood_wait':
                wait_until = data.get('flood_wait_until', 0)
                wait_left = int(wait_until - time.time())
                if wait_left > 0:
                    text += f"📁 **{preset[1]}**\n👤 Аккаунт: {account[1]} ⏳ FloodWait: {wait_left} сек\n"
                else:
                    text += f"📁 **{preset[1]}**\n👤 Аккаунт: {account[1]}\n"
            else:
                text += f"📁 **{preset[1]}**\n👤 Аккаунт: {account[1]}\n"

            text += f"📊 Прогресс: {data['sent']}/{data['total']} ({progress:.1f}%){time_text}\n"
            text += f"❌ Ошибок: {data['errors']}\n"
            text += f"🔄 Циклов: {data['loop_count']}\n\n"

            kb.row(InlineKeyboardButton(text=f"⏹ Остановить {preset[1]} ({account[1]})",
                                        callback_data=f"stop_broadcast_{preset_id}_{account_id}"))

    await message.answer(text, parse_mode=None, reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("stop_broadcast_"))
async def stop_broadcast(query: CallbackQuery):
    parts = query.data.split("_")
    preset_id = int(parts[2])
    account_id = int(parts[3])
    if broadcast_manager.is_active(preset_id, account_id):
        broadcast_manager.stop(preset_id, account_id)
        await query.answer(f"⏹ Рассылка остановлена", show_alert=True)
    else:
        await query.answer("❌ Рассылка не найдена", show_alert=True)
    await active_broadcasts(query.message)


# ==================== УДАЛЕНИЕ ПРЕСЕТА ====================
@dp.callback_query(lambda c: c.data.startswith("delete_preset_"))
async def delete_preset_confirm(query: CallbackQuery):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    if any(broadcast_manager.is_active(preset_id, acc[0]) for acc in db.get_accounts()):
        await query.answer("❌ Сначала остановите рассылку!", show_alert=True)
        return
    kb = InlineKeyboardBuilder()
    kb.row(
        InlineKeyboardButton(text="✅ Да", callback_data=f"confirm_delete_{preset_id}"),
        InlineKeyboardButton(text="❌ Нет", callback_data=f"preset_menu_{preset_id}")
    )
    await query.message.edit_text("❓ **Удалить пресет?**\n\nВсе чаты будут удалены.", parse_mode=None,
                                  reply_markup=kb.as_markup())


@dp.callback_query(lambda c: c.data.startswith("confirm_delete_"))
async def delete_preset(query: CallbackQuery):
    await query.answer("✅ Пресет удален")
    preset_id = int(query.data.split("_")[2])
    db.delete_preset(preset_id)
    await list_presets(query.message)


# ==================== ОБНОВЛЕНИЕ ПЕРЕСЛАННОГО ====================
@dp.callback_query(lambda c: c.data.startswith("update_forwarded_"))
async def update_forwarded(query: CallbackQuery, state: FSMContext):
    await query.answer()
    preset_id = int(query.data.split("_")[2])
    await state.update_data(edit_id=preset_id)
    await query.message.edit_text(
        "📎 **Перешлите новое сообщение для рассылки:**\n\n"
        "Просто перешлите любое сообщение (текст, фото, видео) в этот чат"
    )
    await state.set_state(PresetEdit.waiting_for_forwarded)


# ==================== СТАТУС ====================
@dp.message(F.text == "📊 Статус")
async def status(message: Message):
    active = broadcast_manager.get_all_active()
    if active:
        text = "📊 **Активные рассылки:**\n\n"
        for preset_id, account_id, data in active:
            preset = db.get_preset(preset_id)
            if preset:
                progress = data['sent'] / data['total'] * 100 if data['total'] > 0 else 0
                time_text = ""
                if data.get('duration_minutes'):
                    elapsed = time.time() - data['start_time']
                    remaining_seconds = (data['duration_minutes'] * 60) - elapsed
                    if remaining_seconds > 0:
                        remaining_minutes = int(remaining_seconds // 60)
                        remaining_sec = int(remaining_seconds % 60)
                        time_text = f" | Осталось: {remaining_minutes}м {remaining_sec}с"
                text += f"📁 {preset[1]}: {data['sent']}/{data['total']} ({progress:.1f}%){time_text} 🔄 {data['loop_count']} циклов\n"
    else:
        text = "📊 **Нет активных рассылок**"
    await message.answer(text, parse_mode=None)


# ==================== СТАТИСТИКА ====================
@dp.message(F.text == "📈 Статистика")
async def statistics(message: Message):
    accounts = db.get_accounts()
    presets = db.get_presets()
    total_chats = sum(len(db.get_chats(p[0])) for p in presets)
    text = f"📈 **Общая статистика**\n\n👤 Аккаунтов: {len(accounts)}\n📦 Пресетов: {len(presets)}\n💬 Всего чатов: {total_chats}\n"
    await message.answer(text, parse_mode=None)


# ==================== ОТМЕНА ====================
@dp.message(F.text == "❌ Отмена")
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Отменено", reply_markup=main_keyboard())


# ==================== ВОЗВРАТ К ПРЕСЕТАМ ====================
@dp.callback_query(lambda c: c.data == "back_to_presets")
async def back_to_presets(query: CallbackQuery):
    await query.answer()
    await list_presets(query.message)


# ==================== НЕИЗВЕСТНОЕ ====================
@dp.message()
async def unknown(message: Message):
    await message.answer("❓ Используйте меню", reply_markup=main_keyboard())


async def periodic_subscription_check():
    """Периодическая проверка подписок"""
    while True:
        try:
            await asyncio.sleep(SUBSCRIPTION_CHECK_INTERVAL)
            logger.info("🔄 Проверка подписок...")

            cursor = db.conn.cursor()
            cursor.execute("SELECT user_id FROM users WHERE is_admin = 0")
            users = cursor.fetchall()

            for (user_id,) in users:
                user_data = user_manager.get_user(user_id)
                if user_data and not user_data.is_admin:
                    await subscription_checker.verify_user(user_data, force_check=True)

            logger.info(f"✅ Проверено {len(users)} пользователей")
        except Exception as e:
            logger.error(f"Ошибка проверки подписок: {e}")
            await asyncio.sleep(60)


# ==================== ЗАПУСК ====================
async def main():
    print("🚀 Запуск бота...")
    os.makedirs("sessions", exist_ok=True)
    os.makedirs("media", exist_ok=True)

    # Проверяем и исправляем аккаунты с NULL API данными
    print("🔍 Проверка аккаунтов...")
    cursor = db.conn.cursor()
    cursor.execute("SELECT id, phone, api_id, api_hash FROM accounts WHERE api_id IS NULL OR api_hash IS NULL")
    problematic = cursor.fetchall()

    if problematic:
        print(f"⚠️ Найдено {len(problematic)} аккаунтов с отсутствующими API данными:")
        for acc in problematic:
            print(
                f"  - ID: {acc[0]}, Phone: {acc[1]}, API_ID: {acc[2]}, API_HASH: {'None' if not acc[3] else 'present'}")

        print("\n💡 Для исправления используйте команду: /fix_qr_account <id> <api_id> <api_hash>")

    # Очищаем orphan сессии
    print("🧹 Очистка неиспользуемых сессий...")
    deleted, kept = db.cleanup_orphan_sessions()
    print(f"🗑 Удалено: {deleted}, ✅ Оставлено: {kept}")

    # Запускаем фоновую проверку аккаунтов
    print(f"🔄 Запуск периодической проверки аккаунтов (каждые {ACCOUNT_CHECK_INTERVAL} сек)...")
    asyncio.create_task(client_manager.periodic_account_check())

    print(f"🔄 Запуск проверки подписок (каждые {SUBSCRIPTION_CHECK_INTERVAL} сек)...")
    asyncio.create_task(periodic_subscription_check())

    dp.message.middleware(AuthMiddleware())
    dp.callback_query.middleware(AuthMiddleware())

    print("✅ Бот работает!")
    await dp.start_polling(bot)


user_manager = UserManager()
subscription_checker = SubscriptionChecker(bot)
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("❌ Бот остановлен")
    except Exception as e:
        print(f"❌ Ошибка: {e}")