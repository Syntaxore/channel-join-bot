import logging
import os
import asyncio
import random
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext

from config.config import ADMIN_IDS
from database import Database
from utils.states import SetupStates
from utils.helpers import (
    save_photo, save_video, serialize_entities, deserialize_entities,
    deserialize_buttons, build_inline_keyboard
)

router = Router()
logger = logging.getLogger(__name__)
db = Database()


BROADCAST_BASE_DELAY = 0.05      
BROADCAST_JITTER = 0.03          

BROADCAST_BURST_SIZE = 25        
BROADCAST_BURST_PAUSE = 2.0      
BROADCAST_MAX_FAILS = 3


def _media_choice_kb(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="📷 Фото", callback_data=f"{prefix}:photo"),
        InlineKeyboardButton(text="🎥 Видео", callback_data=f"{prefix}:video"),
        InlineKeyboardButton(text="➡️ Нет", callback_data=f"{prefix}:no"),
    ]])


async def _send_media(bot: Bot, chat_id: int, text: str, entities, photo_path: str, video_path: str, markup=None):
    if video_path and os.path.exists(video_path):
        await bot.send_video(
            chat_id=chat_id,
            video=FSInputFile(video_path),
            caption=text,
            caption_entities=entities,
            reply_markup=markup
        )
    elif photo_path and os.path.exists(photo_path):
        await bot.send_photo(
            chat_id=chat_id,
            photo=FSInputFile(photo_path),
            caption=text,
            caption_entities=entities,
            reply_markup=markup
        )
    else:
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            entities=entities,
            reply_markup=markup
        )


async def _broadcast_send_all(bot: Bot, user_ids: list, text: str, entities,
                               photo_path: str, video_path: str, markup=None) -> tuple[int, int, int]:
    success_count = 0
    error_count = 0
    deactivated_count = 0

    for i, user_id in enumerate(user_ids):
        # Пауза между пачками
        if i > 0 and i % BROADCAST_BURST_SIZE == 0:
            logger.info(f"Broadcast: пауза между пачками после {i} сообщений")
            await asyncio.sleep(BROADCAST_BURST_PAUSE)

        try:
            await _send_media(bot, user_id, text, entities, photo_path, video_path, markup)
            db.record_broadcast_success(user_id)
            success_count += 1
        except Exception as e:
            logger.warning(f"Broadcast send to {user_id} failed: {e}")
            was_deactivated = db.record_broadcast_fail(user_id, BROADCAST_MAX_FAILS)
            if was_deactivated:
                deactivated_count += 1
                logger.info(f"Пользователь {user_id} деактивирован после {BROADCAST_MAX_FAILS} ошибок")
            error_count += 1

        delay = BROADCAST_BASE_DELAY + random.uniform(0, BROADCAST_JITTER)
        await asyncio.sleep(delay)

    return success_count, error_count, deactivated_count


@router.callback_query(F.data == "menu:broadcast")
async def cb_broadcast_menu(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    await state.clear()

    templates = db.get_all_templates()
    rows = []

    if templates:
        rows.append([InlineKeyboardButton(text="🃏 Отправить шаблон", callback_data="bc_from_template")])

    rows.append([InlineKeyboardButton(text="✏️ Новое сообщение", callback_data="bc_new")])
    rows.append([InlineKeyboardButton(text="📅 Запланировать", callback_data="menu:scheduled")])
    rows.append([InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")])

    user_count = len(db.get_unique_user_ids())
    stats = db.get_broadcast_user_stats()
    recipients_info = f"👥 Получателей: <b>{user_count}</b>"
    if stats["deactivated"] > 0:
        recipients_info += f" (деактивировано: {stats['deactivated']})"
    await callback_query.message.edit_text(
        f"📢 <b>Рассылка</b>\n\n"
        f"{recipients_info}\n\n"
        "Выберите тип рассылки:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data == "bc_from_template")
async def cb_bc_from_template(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    templates = db.get_all_templates()
    if not templates:
        await callback_query.answer("Шаблонов нет.", show_alert=True)
        return

    rows = [
        [InlineKeyboardButton(text=f"🃏 {t[1]}", callback_data=f"bc_tpl_select:{t[0]}")]
        for t in templates
    ]
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="menu:broadcast")])

    await callback_query.message.edit_text(
        "📢 Выберите шаблон для рассылки:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("bc_tpl_select:"))
async def cb_bc_tpl_select(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    tpl_id = int(callback_query.data.split(":")[1])
    tpl = db.get_template_by_id(tpl_id)
    if not tpl:
        await callback_query.answer("Шаблон не найден.")
        return

    t_id, name, text, entities_str, photo_path, buttons_str, *rest = tpl
    video_path = rest[2] if len(rest) > 2 else None
    entities = deserialize_entities(entities_str)
    markup = build_inline_keyboard(deserialize_buttons(buttons_str))

    await callback_query.answer("Отправляю предпросмотр...")
    try:
        await _send_media(bot, callback_query.from_user.id, text, entities, photo_path, video_path, markup)
    except Exception as e:
        logger.error(f"bc template preview error: {e}")

    user_count = len(db.get_unique_user_ids())
    await callback_query.message.answer(
        f"📋 Шаблон: <b>{name}</b>\n👥 Получателей: <b>{user_count}</b>\n\nЗапустить рассылку?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🚀 Отправить", callback_data=f"bc_tpl_send:{tpl_id}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="menu:broadcast"),
        ]])
    )


@router.callback_query(F.data.startswith("bc_tpl_send:"))
async def cb_bc_tpl_send(callback_query: CallbackQuery, bot: Bot):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    tpl_id = int(callback_query.data.split(":")[1])
    tpl = db.get_template_by_id(tpl_id)
    if not tpl:
        await callback_query.answer("Шаблон не найден.")
        return

    t_id, name, text, entities_str, photo_path, buttons_str, *rest = tpl
    video_path = rest[2] if len(rest) > 2 else None
    entities = deserialize_entities(entities_str)
    markup = build_inline_keyboard(deserialize_buttons(buttons_str))
    user_ids = db.get_unique_user_ids()

    await callback_query.message.edit_text("📤 Рассылка запущена, подождите...")

    success_count, error_count, deactivated_count = await _broadcast_send_all(
        bot, user_ids, text, entities, photo_path, video_path, markup
    )

    result_text = (
        f"✅ Рассылка завершена!\n\n"
        f"📤 Отправлено: {success_count}\n"
        f"❌ Ошибок: {error_count}"
    )
    if deactivated_count:
        result_text += f"\n🚫 Деактивировано: {deactivated_count}"

    await callback_query.message.answer(
        result_text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
        ])
    )


@router.callback_query(F.data == "bc_new")
async def cb_bc_new(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    await state.set_state(SetupStates.waiting_for_broadcast_message)
    await callback_query.message.edit_text(
        "✏️ <b>Новая рассылка</b>\n\n"
        "Отправьте текст сообщения.\n"
        "Форматирование поддерживается.\n\n"
        "Для отмены — /cancel",
        parse_mode="HTML"
    )


@router.message(SetupStates.waiting_for_broadcast_message)
async def process_broadcast_message(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    if not message.text and not message.caption:
        await message.answer("Отправьте текст для рассылки.")
        return

    broadcast_text = message.text or message.caption
    entities = message.entities or message.caption_entities
    entities_data = serialize_entities(entities) if entities else None

    await state.update_data(broadcast_text=broadcast_text, entities_data=entities_data)

    await message.answer(
        "Добавить медиафайл?",
        reply_markup=_media_choice_kb("bc_media")
    )


@router.callback_query(F.data.startswith("bc_media:"))
async def process_broadcast_media_choice(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    choice = callback_query.data.split(":")[1]
    if choice == "photo":
        await callback_query.message.edit_text(
            "Отправьте фотографию.\n\nДля отмены — /cancel"
        )
        await state.update_data(media_type="photo")
        await state.set_state(SetupStates.waiting_for_broadcast_photo)
    elif choice == "video":
        await callback_query.message.edit_text(
            "Отправьте видео.\n\nДля отмены — /cancel"
        )
        await state.update_data(media_type="video")
        await state.set_state(SetupStates.waiting_for_broadcast_photo)
    else:
        await callback_query.message.edit_text("Без медиафайла.")
        data = await state.get_data()
        await _bc_show_preview_and_confirm(callback_query.message, state, data, None)


@router.message(SetupStates.waiting_for_broadcast_photo, F.photo)
async def process_broadcast_photo(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return
    try:
        photo = message.photo[-1]
        photo_file = await bot.get_file(photo.file_id)
        photo_bytes = await bot.download_file(photo_file.file_path)

        photo_path = save_photo(
            photo_bytes=photo_bytes,
            folder="broadcast",
            name_prefix="broadcast",
            user_id=message.from_user.id,
            date_str=message.date.strftime('%Y%m%d%H%M%S')
        )
        await state.update_data(photo_path=photo_path, video_path=None)
        data = await state.get_data()
        await _bc_show_preview_and_confirm(message, state, data, bot)
    except Exception as e:
        await message.answer(f"Ошибка при обработке фото: {e}")
        logger.error(f"bc photo error: {e}")


@router.message(SetupStates.waiting_for_broadcast_photo, F.video)
async def process_broadcast_video(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return
    try:
        video_file = await bot.get_file(message.video.file_id)
        video_bytes = await bot.download_file(video_file.file_path)

        video_path = save_video(
            video_bytes=video_bytes,
            folder="broadcast",
            name_prefix="broadcast",
            user_id=message.from_user.id,
            date_str=message.date.strftime('%Y%m%d%H%M%S')
        )
        await state.update_data(video_path=video_path, photo_path=None)
        data = await state.get_data()
        await _bc_show_preview_and_confirm(message, state, data, bot)
    except Exception as e:
        await message.answer(f"Ошибка при обработке видео: {e}")
        logger.error(f"bc video error: {e}")


async def _bc_show_preview_and_confirm(message, state: FSMContext, data: dict, bot):
    broadcast_text = data.get("broadcast_text", "")
    entities_data = data.get("entities_data")
    photo_path = data.get("photo_path")
    video_path = data.get("video_path")
    entities = deserialize_entities(entities_data)

    await message.answer("👁 Предпросмотр:")

    try:
        if bot:
            await _send_media(bot, message.chat.id, broadcast_text, entities, photo_path, video_path)
        elif entities:
            await message.answer(broadcast_text, entities=entities)
        else:
            await message.answer(broadcast_text)
    except Exception as e:
        logger.error(f"bc preview error: {e}")

    user_count = len(db.get_unique_user_ids())
    await state.set_state(SetupStates.confirm_broadcast)
    await message.answer(
        f"👥 Получателей: <b>{user_count}</b>\n\nЗапустить рассылку?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="🚀 Отправить", callback_data="confirm_broadcast:yes"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="confirm_broadcast:no"),
        ]])
    )


@router.callback_query(F.data.startswith("confirm_broadcast:"))
async def confirm_broadcast(callback_query: CallbackQuery, state: FSMContext, bot: Bot):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    choice = callback_query.data.split(":")[1]
    if choice == "no":
        await state.clear()
        await callback_query.message.edit_text(
            "❌ Рассылка отменена.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
            ])
        )
        return

    data = await state.get_data()
    broadcast_text = data.get("broadcast_text", "")
    entities_data = data.get("entities_data")
    photo_path = data.get("photo_path")
    video_path = data.get("video_path")
    entities = deserialize_entities(entities_data)
    user_ids = db.get_unique_user_ids()

    if not user_ids:
        await callback_query.message.edit_text("Нет пользователей для рассылки.")
        await state.clear()
        return

    await callback_query.message.edit_text("📤 Рассылка запущена, подождите...")

    success_count, error_count, deactivated_count = await _broadcast_send_all(
        bot, user_ids, broadcast_text, entities, photo_path, video_path
    )

    result_text = (
        f"✅ Рассылка завершена!\n\n"
        f"📤 Отправлено: {success_count}\n"
        f"❌ Ошибок: {error_count}"
    )
    if deactivated_count:
        result_text += f"\n🚫 Деактивировано: {deactivated_count}"

    await state.clear()
    await callback_query.message.answer(
        result_text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
        ])
    )