import logging
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext

from config.config import ADMIN_IDS, CHANNEL_IDS
from database import Database
from utils.constants import channel_key

router = Router()
logger = logging.getLogger(__name__)
db = Database()

auto_approve: dict[int, bool] = {}


def get_auto_approve(chat_id: int) -> bool:
    return auto_approve.get(chat_id, False)


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📋 Заявки", callback_data="menu:requests"),
            InlineKeyboardButton(text="📢 Рассылка", callback_data="menu:broadcast"),
        ],
        [
            InlineKeyboardButton(text="🃏 Шаблоны", callback_data="menu:templates"),
            InlineKeyboardButton(text="⚡ Авторассылка", callback_data="menu:autosend"),
        ],
        [
            InlineKeyboardButton(text="👋 Приветствие", callback_data="menu:welcome"),
            InlineKeyboardButton(text="⚙️ Настройки", callback_data="menu:settings"),
        ],
    ])


def back_to_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="menu:main")]
    ])


def channel_select_kb(callback_prefix: str, extra_back: bool = True) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"📡 {chat_id}", callback_data=f"{callback_prefix}:{chat_id}")]
        for chat_id in CHANNEL_IDS
    ]
    if extra_back:
        rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("start", "menu"))
async def cmd_menu(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    await state.clear()
    await message.answer(
        "🤖 <b>Панель управления</b>\n\nВыберите раздел:",
        parse_mode="HTML",
        reply_markup=main_menu_kb()
    )


@router.callback_query(F.data == "menu:main")
async def cb_main_menu(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    await state.clear()
    await callback_query.message.edit_text(
        "🤖 <b>Панель управления</b>\n\nВыберите раздел:",
        parse_mode="HTML",
        reply_markup=main_menu_kb()
    )


@router.callback_query(F.data == "menu:settings")
async def cb_settings(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    if not CHANNEL_IDS:
        await callback_query.answer("Каналы не настроены.")
        return

    await callback_query.message.edit_text(
        "⚙️ <b>Настройки</b>\n\nВыберите канал:",
        parse_mode="HTML",
        reply_markup=channel_select_kb("settings_channel")
    )


@router.callback_query(F.data.startswith("settings_channel:"))
async def cb_settings_channel(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    chat_id = int(callback_query.data.split(":")[1])
    aa_state = "✅ Вкл" if auto_approve.get(chat_id, False) else "❌ Выкл"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"🔄 Авто-одобрение: {aa_state}",
            callback_data=f"toggle_aa:{chat_id}"
        )],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:settings")],
    ])

    await callback_query.message.edit_text(
        f"⚙️ <b>Настройки канала</b> <code>{chat_id}</code>",
        parse_mode="HTML",
        reply_markup=kb
    )


@router.callback_query(F.data.startswith("toggle_aa:"))
async def cb_toggle_auto_approve(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    chat_id = int(callback_query.data.split(":")[1])
    auto_approve[chat_id] = not auto_approve.get(chat_id, False)
    state_text = "включено ✅" if auto_approve[chat_id] else "отключено ❌"
    await callback_query.answer(f"Авто-одобрение {state_text}")

    aa_state = "✅ Вкл" if auto_approve.get(chat_id, False) else "❌ Выкл"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"🔄 Авто-одобрение: {aa_state}",
            callback_data=f"toggle_aa:{chat_id}"
        )],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:settings")],
    ])
    await callback_query.message.edit_reply_markup(reply_markup=kb)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    current_state = await state.get_state()
    if current_state is None:
        await message.answer("Нет активного действия.", reply_markup=main_menu_kb())
        return
    await state.clear()
    await message.answer("❌ Действие отменено.", reply_markup=main_menu_kb())
