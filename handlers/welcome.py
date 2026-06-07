import logging
import os
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from config.config import ADMIN_IDS, WELCOME_MESSAGE, CHANNEL_IDS
from database import Database
from utils.states import SetupStates
from utils.constants import WELCOME_MESSAGE_KEY, WELCOME_PHOTO_KEY, WELCOME_VIDEO_KEY, PARSE_MODE_KEY, channel_key
from utils.helpers import save_photo, save_video, serialize_entities, deserialize_entities

router = Router()
logger = logging.getLogger(__name__)
db = Database()


def _channel_select_kb(callback_prefix: str) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"📡 {cid}", callback_data=f"{callback_prefix}:{cid}")]
        for cid in CHANNEL_IDS
    ]
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="menu:welcome")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _media_choice_kb(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="📷 Фото", callback_data=f"{prefix}:photo"),
        InlineKeyboardButton(text="🎥 Видео", callback_data=f"{prefix}:video"),
        InlineKeyboardButton(text="◀️ Назад", callback_data="menu:welcome"),
    ]])


@router.callback_query(F.data == "menu:welcome")
async def cb_welcome_menu(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    await state.clear()

    if not CHANNEL_IDS:
        await callback_query.message.edit_text(
            "Каналы не настроены в .env (CHANNEL_IDS).",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
            ])
        )
        return

    await callback_query.message.edit_text(
        "👋 <b>Приветствие</b>\n\nВыберите действие:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Изменить текст", callback_data="w_set_text")],
            [InlineKeyboardButton(text="🖼 Установить медиа", callback_data="w_set_media")],
            [InlineKeyboardButton(text="🗑 Удалить медиа", callback_data="w_remove_media")],
            [InlineKeyboardButton(text="🎨 Форматирование", callback_data="w_set_format")],
            [InlineKeyboardButton(text="👁 Просмотр", callback_data="w_view")],
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
        ])
    )


@router.callback_query(F.data == "w_set_text")
async def cb_w_set_text(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    if len(CHANNEL_IDS) == 1:
        await _start_set_welcome(callback_query.message, state, CHANNEL_IDS[0])
        return
    await callback_query.message.edit_text(
        "Выберите канал:",
        reply_markup=_channel_select_kb("sel_welcome")
    )


@router.callback_query(F.data.startswith("sel_welcome:"))
async def cb_sel_welcome(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    chat_id = int(callback_query.data.split(":")[1])
    await _start_set_welcome(callback_query.message, state, chat_id)


async def _start_set_welcome(message, state: FSMContext, chat_id: int):
    await state.update_data(target_chat_id=chat_id)
    await state.set_state(SetupStates.waiting_for_welcome_message)
    await message.edit_text(
        f"✏️ Введите новое приветственное сообщение для канала <code>{chat_id}</code>.\n\n"
        "Доступные переменные:\n"
        "• <code>{user_name}</code> — имя пользователя\n"
        "• <code>{chat_title}</code> — название канала\n\n"
        "Форматирование поддерживается (жирный, курсив и т.д.)\n\n"
        "Для отмены — /cancel",
        parse_mode="HTML"
    )


@router.message(SetupStates.waiting_for_welcome_message)
async def process_welcome_message(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return

    data = await state.get_data()
    chat_id = data.get("target_chat_id")
    new_text = message.text if message.text else message.caption

    if not new_text:
        await message.answer("Отправьте текстовое сообщение.")
        return

    entities = message.entities or message.caption_entities or None

    if entities:
        db.set_setting(channel_key("welcome_message_formatted", chat_id), new_text, message.from_user.id)
        db.set_setting(channel_key("welcome_message_entities", chat_id), serialize_entities(entities), message.from_user.id)
        db.set_setting(channel_key(PARSE_MODE_KEY, chat_id), "entities", message.from_user.id)
    else:
        db.set_setting(channel_key(WELCOME_MESSAGE_KEY, chat_id), new_text, message.from_user.id)
        db.set_setting(channel_key(PARSE_MODE_KEY, chat_id), "none", message.from_user.id)
        db.delete_setting(channel_key("welcome_message_formatted", chat_id), message.from_user.id)
        db.delete_setting(channel_key("welcome_message_entities", chat_id), message.from_user.id)

    await state.clear()

    try:
        example = new_text.format(user_name="Иван Иванов", chat_title="Мой канал")
        await message.answer(f"✅ Приветствие для канала {chat_id} обновлено.\n\n👁 Пример:")
        if entities:
            await message.answer(example, entities=entities)
        else:
            await message.answer(example)
    except Exception as e:
        await message.answer(f"Сохранено, но ошибка форматирования: {e}")

    await message.answer(
        "Вернуться в меню:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="👋 Приветствие", callback_data="menu:welcome")],
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
        ])
    )


@router.callback_query(F.data == "w_set_media")
async def cb_w_set_media(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    if len(CHANNEL_IDS) == 1:
        await state.update_data(target_chat_id=CHANNEL_IDS[0])
        await callback_query.message.edit_text(
            f"Выберите тип медиафайла для канала {CHANNEL_IDS[0]}:",
            reply_markup=_media_choice_kb("w_media_type")
        )
        return

    await callback_query.message.edit_text(
        "Выберите канал:",
        reply_markup=_channel_select_kb("sel_media_ch")
    )


@router.callback_query(F.data.startswith("sel_media_ch:"))
async def cb_sel_media_ch(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    chat_id = int(callback_query.data.split(":")[1])
    await state.update_data(target_chat_id=chat_id)
    await callback_query.message.edit_text(
        f"Выберите тип медиафайла для канала {chat_id}:",
        reply_markup=_media_choice_kb("w_media_type")
    )


@router.callback_query(F.data.startswith("w_media_type:"))
async def cb_w_media_type(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    media_type = callback_query.data.split(":")[1]
    await state.update_data(media_type=media_type)
    await state.set_state(SetupStates.waiting_for_photo)

    if media_type == "photo":
        await callback_query.message.edit_text(
            "Отправьте фото.\n\nДля отмены — /cancel"
        )
    else:
        await callback_query.message.edit_text(
            "Отправьте видео.\n\nДля отмены — /cancel"
        )


@router.message(SetupStates.waiting_for_photo, F.photo)
async def process_welcome_photo(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return

    data = await state.get_data()
    chat_id = data.get("target_chat_id")

    try:
        photo = message.photo[-1]
        photo_file = await bot.get_file(photo.file_id)
        photo_bytes = await bot.download_file(photo_file.file_path)

        photo_path = save_photo(
            photo_bytes=photo_bytes,
            folder="welcome",
            name_prefix="welcome_photo",
            user_id=message.from_user.id,
            date_str=message.date.strftime('%Y%m%d%H%M%S')
        )

        if photo_path:
            db.set_setting(channel_key(WELCOME_PHOTO_KEY, chat_id), photo_path, message.from_user.id)
            db.delete_setting(channel_key(WELCOME_VIDEO_KEY, chat_id), message.from_user.id)
            await state.clear()
            await message.answer(
                f"✅ Фото для канала {chat_id} установлено.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="👋 Приветствие", callback_data="menu:welcome")],
                    [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
                ])
            )
        else:
            raise Exception("Не удалось сохранить фото")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")
        logger.error(f"welcome photo save error: {e}")
        await state.clear()


@router.message(SetupStates.waiting_for_photo, F.video)
async def process_welcome_video(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return

    data = await state.get_data()
    chat_id = data.get("target_chat_id")

    try:
        video_file = await bot.get_file(message.video.file_id)
        video_bytes = await bot.download_file(video_file.file_path)

        video_path = save_video(
            video_bytes=video_bytes,
            folder="welcome",
            name_prefix="welcome_video",
            user_id=message.from_user.id,
            date_str=message.date.strftime('%Y%m%d%H%M%S')
        )

        if video_path:
            db.set_setting(channel_key(WELCOME_VIDEO_KEY, chat_id), video_path, message.from_user.id)
            db.delete_setting(channel_key(WELCOME_PHOTO_KEY, chat_id), message.from_user.id)
            await state.clear()
            await message.answer(
                f"✅ Видео для канала {chat_id} установлено.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="👋 Приветствие", callback_data="menu:welcome")],
                    [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
                ])
            )
        else:
            raise Exception("Не удалось сохранить видео")
    except Exception as e:
        await message.answer(f"Ошибка: {e}")
        logger.error(f"welcome video save error: {e}")
        await state.clear()


@router.callback_query(F.data == "w_remove_media")
async def cb_w_remove_media(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    if len(CHANNEL_IDS) == 1:
        await _do_remove_media(callback_query.message, CHANNEL_IDS[0], callback_query.from_user.id)
        return
    await callback_query.message.edit_text(
        "Выберите канал:",
        reply_markup=_channel_select_kb("rem_media")
    )


@router.callback_query(F.data.startswith("rem_media:"))
async def cb_rem_media(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    chat_id = int(callback_query.data.split(":")[1])
    await _do_remove_media(callback_query.message, chat_id, callback_query.from_user.id)


async def _do_remove_media(message, chat_id: int, admin_id: int):
    photo_key = channel_key(WELCOME_PHOTO_KEY, chat_id)
    video_key = channel_key(WELCOME_VIDEO_KEY, chat_id)
    photo_path = db.get_setting(photo_key, None)
    video_path = db.get_setting(video_key, None)

    if not photo_path and not video_path:
        await message.edit_text(
            f"Медиафайл для канала {chat_id} не установлен.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:welcome")]
            ])
        )
        return

    for path, key in [(photo_path, photo_key), (video_path, video_key)]:
        if path:
            db.delete_setting(key, admin_id)
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception as e:
                logger.error(f"remove media file error: {e}")

    await message.edit_text(
        f"✅ Медиафайл для канала {chat_id} удалён.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:welcome")]
        ])
    )


@router.callback_query(F.data == "w_view")
async def cb_w_view(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    if len(CHANNEL_IDS) == 1:
        await _show_welcome(callback_query.message, CHANNEL_IDS[0])
        return
    await callback_query.message.edit_text(
        "Выберите канал:",
        reply_markup=_channel_select_kb("view_welcome")
    )


@router.callback_query(F.data.startswith("view_welcome:"))
async def cb_view_welcome(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    chat_id = int(callback_query.data.split(":")[1])
    await _show_welcome(callback_query.message, chat_id)


async def _show_welcome(message, chat_id: int):
    parse_mode_setting = db.get_setting(channel_key(PARSE_MODE_KEY, chat_id), "none")

    parse_mode = None
    entities = None
    mode_label = "Без форматирования"

    if parse_mode_setting == "entities":
        welcome_message = db.get_setting(channel_key("welcome_message_formatted", chat_id), WELCOME_MESSAGE)
        entities_str = db.get_setting(channel_key("welcome_message_entities", chat_id), None)
        entities = deserialize_entities(entities_str)
        mode_label = "С форматированием"
    elif parse_mode_setting == "html":
        welcome_message = db.get_setting(channel_key(WELCOME_MESSAGE_KEY, chat_id), WELCOME_MESSAGE)
        parse_mode = ParseMode.HTML
        mode_label = "HTML"
    elif parse_mode_setting == "markdown":
        welcome_message = db.get_setting(channel_key(WELCOME_MESSAGE_KEY, chat_id), WELCOME_MESSAGE)
        parse_mode = ParseMode.MARKDOWN
        mode_label = "Markdown"
    else:
        welcome_message = db.get_setting(channel_key(WELCOME_MESSAGE_KEY, chat_id), WELCOME_MESSAGE)

    photo_path = db.get_setting(channel_key(WELCOME_PHOTO_KEY, chat_id), None)
    video_path = db.get_setting(channel_key(WELCOME_VIDEO_KEY, chat_id), None)
    has_photo = "✅" if photo_path and os.path.exists(photo_path) else "❌"
    has_video = "✅" if video_path and os.path.exists(video_path) else "❌"

    try:
        example = welcome_message.format(user_name="Иван Иванов", chat_title="Мой канал")
    except Exception:
        example = welcome_message

    await message.edit_text(
        f"👋 <b>Приветствие канала {chat_id}</b>\n\n"
        f"🎨 Формат: {mode_label}\n"
        f"🖼 Фото: {has_photo}\n"
        f"🎥 Видео: {has_video}\n\n"
        f"📝 Текст:\n{welcome_message}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:welcome")]
        ])
    )

    try:
        if entities:
            await message.answer("👁 Пример:")
            await message.answer(example, entities=entities)
        else:
            await message.answer(f"👁 Пример:\n\n{example}", parse_mode=parse_mode)
    except Exception as e:
        await message.answer(f"Ошибка предпросмотра: {e}")


@router.callback_query(F.data == "w_set_format")
async def cb_w_set_format(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    if len(CHANNEL_IDS) == 1:
        await _show_format_menu(callback_query.message, CHANNEL_IDS[0])
        return
    await callback_query.message.edit_text(
        "Выберите канал:",
        reply_markup=_channel_select_kb("sel_format")
    )


@router.callback_query(F.data.startswith("sel_format:"))
async def cb_sel_format(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    chat_id = int(callback_query.data.split(":")[1])
    await _show_format_menu(callback_query.message, chat_id)


async def _show_format_menu(message, chat_id: int):
    current = db.get_setting(channel_key(PARSE_MODE_KEY, chat_id), "none") or "none"
    labels = {"html": "HTML", "markdown": "Markdown", "none": "Без форматирования", "entities": "С форматированием"}
    current_label = labels.get(current, current)

    try:
        await message.edit_text(
            f"🎨 <b>Форматирование — канал {chat_id}</b>\n\n"
            f"Текущий режим: <b>{current_label}</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="HTML", callback_data=f"fmt:{chat_id}:html"),
                    InlineKeyboardButton(text="Markdown", callback_data=f"fmt:{chat_id}:markdown"),
                    InlineKeyboardButton(text="Авто", callback_data=f"fmt:{chat_id}:none"),
                ],
                [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:welcome")],
            ])
        )
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e):
            raise

@router.callback_query(F.data.startswith("fmt:"))
async def cb_format_select(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    _, chat_id_str, fmt = callback_query.data.split(":")
    chat_id = int(chat_id_str)
    db.set_setting(channel_key(PARSE_MODE_KEY, chat_id), fmt, callback_query.from_user.id)
    await callback_query.answer(f"Формат установлен: {fmt}")
    await _show_format_menu(callback_query.message, chat_id)
