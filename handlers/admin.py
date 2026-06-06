import logging
import os
from aiogram import Router, F
from aiogram.filters import Command, CommandObject
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext

from config.config import ADMIN_IDS, CHANNEL_IDS
from database import Database
from utils.constants import WELCOME_PHOTO_KEY, channel_key

router = Router()
logger = logging.getLogger(__name__)
db = Database()


auto_approve: dict[int, bool] = {}


def get_auto_approve(chat_id: int) -> bool:
    return auto_approve.get(chat_id, False)


def _channel_buttons(callback_prefix: str) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(
            text=f"Канал {chat_id}",
            callback_data=f"{callback_prefix}:{chat_id}"
        )]
        for chat_id in CHANNEL_IDS
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@router.message(Command("auto_approve"))
async def cmd_auto_approve(message: Message, command: CommandObject):
    if message.from_user.id not in ADMIN_IDS:
        return

    args = command.args.split() if command.args else []


    if len(args) == 2:
        toggle, chat_id_str = args
        try:
            chat_id = int(chat_id_str)
        except ValueError:
            await message.answer("Неверный формат ID канала. Пример: /auto_approve on -1001234567890")
            return

        if toggle.lower() in ("on", "вкл"):
            auto_approve[chat_id] = True
            await message.answer(f"Автоматическое одобрение для канала {chat_id} включено.")
        elif toggle.lower() in ("off", "выкл"):
            auto_approve[chat_id] = False
            await message.answer(f"Автоматическое одобрение для канала {chat_id} отключено.")
        else:
            await message.answer("Используйте: /auto_approve on|вкл|off|выкл <ID_канала>")

    # /auto_approve — показать состояние для всех каналов
    else:
        if not CHANNEL_IDS:
            await message.answer(
                "Каналы не настроены. Добавьте CHANNEL_IDS в .env.\n"
                "Пример: CHANNEL_IDS=-1001111111111,-1002222222222"
            )
            return

        lines = ["Состояние автоодобрения по каналам:\n"]
        for cid in CHANNEL_IDS:
            state_text = "✅ включено" if auto_approve.get(cid, False) else "❌ отключено"
            lines.append(f"Канал {cid}: {state_text}")
        lines.append("\nИспользуйте: /auto_approve on <ID> или /auto_approve off <ID>")
        await message.answer("\n".join(lines))

    logger.info(f"auto_approve state: {auto_approve}")


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return

    current_state = await state.get_state()
    if current_state is None:
        return

    logger.info(f"Cancelling state {current_state}")
    await state.clear()
    await message.answer("Действие отменено.")


@router.message(Command("help"))
async def cmd_help(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return

    help_text = (
        "Список доступных команд для администраторов:\n\n"
        "/help - Показать это сообщение\n"
        "/auto_approve - Проверить состояние автоодобрения по всем каналам\n"
        "/auto_approve on <ID> - Включить автоодобрение для канала\n"
        "/auto_approve off <ID> - Отключить автоодобрение для канала\n"
        "/requests - Просмотр всех ожидающих заявок\n"
        "/approve <ID_заявки> - Одобрить заявку по её ID\n"
        "/approve user:<ID_пользователя> - Одобрить все заявки от пользователя\n"
        "/set_welcome - Установить приветственное сообщение (выбор канала)\n"
        "/get_welcome - Просмотреть приветственное сообщение (выбор канала)\n"
        "/set_photo - Установить фото для приветствия (выбор канала)\n"
        "/remove_photo - Удалить фото из приветствия (выбор канала)\n"
        "/set_format - Установить режим форматирования (выбор канала)\n"
        "/broadcast - Отправить сообщение всем пользователям\n"
        "/schedule_broadcast - Запланированная рассылка\n"
        "/scheduled_list - Список запланированных рассылок"
        "/cancel - Отменить текущее действие"
    )

    await message.answer(help_text)


@router.message(Command("remove_photo"))
async def cmd_remove_photo(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return

    if not CHANNEL_IDS:
        await message.answer("Каналы не настроены в .env (CHANNEL_IDS).")
        return

    if len(CHANNEL_IDS) == 1:
        await _do_remove_photo(message, CHANNEL_IDS[0])
        return

    await message.answer(
        "Для какого канала удалить фотографию?",
        reply_markup=_channel_buttons("remove_photo_channel")
    )


@router.callback_query(F.data.startswith("remove_photo_channel:"))
async def cb_remove_photo_channel(callback_query, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    chat_id = int(callback_query.data.split(":")[1])
    await callback_query.message.edit_reply_markup(reply_markup=None)
    await _do_remove_photo(callback_query.message, chat_id)


async def _do_remove_photo(message: Message, chat_id: int):
    photo_key = channel_key(WELCOME_PHOTO_KEY, chat_id)
    photo_path = db.get_setting(photo_key, None)

    if not photo_path:
        await message.answer(f"Фотография для канала {chat_id} не установлена.")
        return

    db.delete_setting(photo_key, message.from_user.id if hasattr(message, 'from_user') and message.from_user else 0)

    try:
        if os.path.exists(photo_path):
            os.remove(photo_path)
            await message.answer(f"Фотография для канала {chat_id} успешно удалена.")
        else:
            await message.answer("Файл не найден, настройка удалена из базы данных.")
    except Exception as e:
        await message.answer(f"Ошибка при удалении файла: {e}")
        logger.error(f"Ошибка при удалении фото для канала {chat_id}: {e}")