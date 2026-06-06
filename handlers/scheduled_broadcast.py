import logging
import os
import asyncio
import random
from datetime import datetime
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext

from config.config import ADMIN_IDS
from database import Database
from utils.states import ScheduledBroadcastStates
from utils.helpers import save_photo, save_video, serialize_entities, deserialize_entities

router = Router()
logger = logging.getLogger(__name__)
db = Database()

BROADCAST_BASE_DELAY = 0.05
BROADCAST_JITTER = 0.03
BROADCAST_BURST_SIZE = 25
BROADCAST_BURST_PAUSE = 2.0
BROADCAST_MAX_FAILS = 3

DATETIME_FORMAT = "%d.%m.%Y %H:%M"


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


@router.callback_query(F.data == "menu:scheduled")
async def cb_scheduled_menu(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    await state.clear()

    broadcasts = db.get_pending_scheduled_broadcasts()

    rows = [[InlineKeyboardButton(text="➕ Запланировать", callback_data="sched_new")]]
    if broadcasts:
        rows.append([InlineKeyboardButton(text=f"📋 Список ({len(broadcasts)})", callback_data="sched_list")])
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="menu:broadcast")])

    await callback_query.message.edit_text(
        "📅 <b>Запланированные рассылки</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data == "sched_list")
async def cb_sched_list(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    broadcasts = db.get_pending_scheduled_broadcasts()
    if not broadcasts:
        await callback_query.message.edit_text(
            "Нет запланированных рассылок.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:scheduled")]
            ])
        )
        return

    rows = []
    for row in broadcasts:
        b_id, b_text, *_, b_scheduled_at, _, _, _ = row
        try:
            dt = datetime.strptime(b_scheduled_at, "%Y-%m-%d %H:%M:%S")
            dt_str = dt.strftime(DATETIME_FORMAT)
        except Exception:
            dt_str = b_scheduled_at
        preview = b_text[:25] + "..." if len(b_text) > 25 else b_text
        rows.append([InlineKeyboardButton(
            text=f"📅 {dt_str} — {preview}",
            callback_data=f"sched_detail:{b_id}"
        )])
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="menu:scheduled")])

    await callback_query.message.edit_text(
        f"📅 <b>Запланированные рассылки</b> — {len(broadcasts)} шт.",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("sched_detail:"))
async def cb_sched_detail(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    b_id = int(callback_query.data.split(":")[1])
    row = db.get_scheduled_broadcast_by_id(b_id)
    if not row:
        await callback_query.answer("Рассылка не найдена.")
        return

    r_id, text, _, photo_path, scheduled_at, created_by, created_at, status, *rest = row
    video_path = rest[0] if rest else None

    try:
        dt = datetime.strptime(scheduled_at, "%Y-%m-%d %H:%M:%S")
        dt_str = dt.strftime(DATETIME_FORMAT)
    except Exception:
        dt_str = scheduled_at

    has_photo = "✅" if photo_path and os.path.exists(photo_path) else "❌"
    has_video = "✅" if video_path and os.path.exists(video_path) else "❌"
    info = (
        f"📅 <b>Рассылка #{r_id}</b>\n\n"
        f"⏰ Время: <b>{dt_str}</b>\n"
        f"🖼 Фото: {has_photo}\n"
        f"🎥 Видео: {has_video}\n"
        f"📌 Статус: {status}\n\n"
        f"📝 Текст:\n{text[:300]}{'...' if len(text) > 300 else ''}"
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❌ Отменить рассылку", callback_data=f"sched_cancel:{b_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="sched_list")],
    ])
    await callback_query.message.edit_text(info, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("sched_cancel:"))
async def sched_cancel_callback(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    b_id = int(callback_query.data.split(":")[1])
    success = db.cancel_scheduled_broadcast(b_id)

    if success:
        await callback_query.answer("Рассылка отменена.")
        await callback_query.message.edit_text(
            callback_query.message.text + "\n\n<b>❌ Отменена</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="◀️ Назад", callback_data="sched_list")]
            ])
        )
    else:
        await callback_query.answer("Не найдено или уже выполнено.", show_alert=True)


@router.callback_query(F.data == "sched_new")
async def cb_sched_new(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    await state.set_state(ScheduledBroadcastStates.waiting_for_message)
    await callback_query.message.edit_text(
        "📅 <b>Новая запланированная рассылка</b>\n\n"
        "Шаг 1/3 — Отправьте текст сообщения.\n\n"
        "Для отмены — /cancel",
        parse_mode="HTML"
    )


@router.message(ScheduledBroadcastStates.waiting_for_message)
async def sched_process_message(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    if not message.text and not message.caption:
        await message.answer("Отправьте текстовое сообщение.")
        return

    text = message.text or message.caption
    entities = message.entities or message.caption_entities or []
    entities_json = serialize_entities(entities) if entities else None

    await state.update_data(text=text, entities_json=entities_json)
    await message.answer(
        "Шаг 2/3 — Прикрепить медиафайл?",
        reply_markup=_media_choice_kb("sched_media")
    )


@router.callback_query(F.data.startswith("sched_media:"))
async def sched_media_choice(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    choice = callback_query.data.split(":")[1]
    if choice == "photo":
        await state.update_data(media_type="photo")
        await state.set_state(ScheduledBroadcastStates.waiting_for_photo)
        await callback_query.message.edit_text(
            "Отправьте фотографию.\n\nДля отмены — /cancel"
        )
    elif choice == "video":
        await state.update_data(media_type="video")
        await state.set_state(ScheduledBroadcastStates.waiting_for_photo)
        await callback_query.message.edit_text(
            "Отправьте видео.\n\nДля отмены — /cancel"
        )
    else:
        await callback_query.message.edit_text("Без медиафайла.")
        await _ask_datetime(callback_query.message, state)


@router.message(ScheduledBroadcastStates.waiting_for_photo, F.photo)
async def sched_process_photo(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return
    try:
        photo = message.photo[-1]
        photo_file = await bot.get_file(photo.file_id)
        photo_bytes = await bot.download_file(photo_file.file_path)

        photo_path = save_photo(
            photo_bytes=photo_bytes,
            folder="broadcast",
            name_prefix="sched",
            user_id=message.from_user.id,
            date_str=message.date.strftime('%Y%m%d%H%M%S')
        )
        await state.update_data(photo_path=photo_path, video_path=None)
        await _ask_datetime(message, state)
    except Exception as e:
        await message.answer(f"Ошибка при обработке фото: {e}")
        logger.error(f"sched photo error: {e}")


@router.message(ScheduledBroadcastStates.waiting_for_photo, F.video)
async def sched_process_video(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return
    try:
        video_file = await bot.get_file(message.video.file_id)
        video_bytes = await bot.download_file(video_file.file_path)

        video_path = save_video(
            video_bytes=video_bytes,
            folder="broadcast",
            name_prefix="sched",
            user_id=message.from_user.id,
            date_str=message.date.strftime('%Y%m%d%H%M%S')
        )
        await state.update_data(video_path=video_path, photo_path=None)
        await _ask_datetime(message, state)
    except Exception as e:
        await message.answer(f"Ошибка при обработке видео: {e}")
        logger.error(f"sched video error: {e}")


async def _ask_datetime(message, state: FSMContext):
    await state.set_state(ScheduledBroadcastStates.waiting_for_datetime)
    now = datetime.now().strftime(DATETIME_FORMAT)
    await message.answer(
        f"Шаг 3/3 — Укажите дату и время отправки:\n"
        f"<code>ДД.ММ.ГГГГ ЧЧ:ММ</code>\n\n"
        f"Пример: <code>{now}</code>\n\n"
        "Для отмены — /cancel",
        parse_mode="HTML"
    )


@router.message(ScheduledBroadcastStates.waiting_for_datetime)
async def sched_process_datetime(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return

    text = message.text.strip() if message.text else ""
    try:
        scheduled_at = datetime.strptime(text, DATETIME_FORMAT)
    except ValueError:
        await message.answer(
            "Неверный формат. Используйте: <code>ДД.ММ.ГГГГ ЧЧ:ММ</code>",
            parse_mode="HTML"
        )
        return

    if scheduled_at <= datetime.now():
        await message.answer("Указанное время уже прошло. Введите будущую дату.")
        return

    await state.update_data(scheduled_at=scheduled_at.strftime("%Y-%m-%d %H:%M:%S"))
    data = await state.get_data()

    broadcast_text = data.get("text", "")
    entities_json = data.get("entities_json")
    photo_path = data.get("photo_path")
    video_path = data.get("video_path")
    entities = deserialize_entities(entities_json)

    await message.answer("👁 Предпросмотр:")
    try:
        if video_path and os.path.exists(video_path):
            await message.answer_video(
                video=FSInputFile(video_path),
                caption=broadcast_text,
                caption_entities=entities
            )
        elif photo_path and os.path.exists(photo_path):
            await message.answer_photo(
                photo=FSInputFile(photo_path),
                caption=broadcast_text,
                caption_entities=entities
            )
        elif entities:
            await message.answer(broadcast_text, entities=entities)
        else:
            await message.answer(broadcast_text)
    except Exception as e:
        await message.answer(f"Ошибка предпросмотра: {e}")

    await message.answer(
        f"⏰ Время отправки: <b>{scheduled_at.strftime(DATETIME_FORMAT)}</b>\n\nПодтвердить?",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Создать", callback_data="sched_confirm:yes"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="sched_confirm:no"),
        ]])
    )
    await state.set_state(ScheduledBroadcastStates.confirm)


@router.callback_query(F.data.startswith("sched_confirm:"))
async def sched_confirm(callback_query: CallbackQuery, state: FSMContext):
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
    scheduled_at = datetime.strptime(data["scheduled_at"], "%Y-%m-%d %H:%M:%S")

    broadcast_id = db.add_scheduled_broadcast(
        text=data.get("text", ""),
        entities=data.get("entities_json"),
        photo_path=data.get("photo_path"),
        scheduled_at=scheduled_at,
        created_by=callback_query.from_user.id,
        video_path=data.get("video_path")
    )
    await state.clear()

    if broadcast_id:
        await callback_query.message.edit_text(
            f"✅ Рассылка <b>#{broadcast_id}</b> запланирована на "
            f"<b>{scheduled_at.strftime(DATETIME_FORMAT)}</b>.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
            ])
        )
    else:
        await callback_query.message.edit_text(
            "❌ Ошибка при сохранении.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
            ])
        )


async def scheduled_broadcast_worker(bot: Bot):
    logger.info("Планировщик рассылок запущен.")
    while True:
        try:
            due = db.get_due_scheduled_broadcasts()
            for row in due:
                b_id, b_text, b_entities_json, b_photo, *rest = row
                b_video = None
                for field in rest:
                    if isinstance(field, str) and (field.endswith(".mp4") or "video" in field):
                        b_video = field
                        break
                await _send_broadcast(bot, b_id, b_text, b_entities_json, b_photo, b_video)
        except Exception as e:
            logger.error(f"Планировщик ошибка: {e}")
        await asyncio.sleep(30)


async def _send_broadcast(bot: Bot, b_id: int, text: str, entities_json, photo_path, video_path=None):
    entities = deserialize_entities(entities_json)
    user_ids = db.get_unique_user_ids()

    success_count = 0
    error_count = 0
    deactivated_count = 0

    for i, user_id in enumerate(user_ids):
        if i > 0 and i % BROADCAST_BURST_SIZE == 0:
            logger.info(f"Sched broadcast #{b_id}: пауза между пачками после {i} сообщений")
            await asyncio.sleep(BROADCAST_BURST_PAUSE)

        try:
            await _send_media(bot, user_id, text, entities, photo_path, video_path)
            db.record_broadcast_success(user_id)
            success_count += 1
        except Exception as e:
            logger.warning(f"sched send #{b_id} to {user_id}: {e}")
            was_deactivated = db.record_broadcast_fail(user_id, BROADCAST_MAX_FAILS)
            if was_deactivated:
                deactivated_count += 1
                logger.info(f"Пользователь {user_id} деактивирован (sched #{b_id})")
            error_count += 1

        delay = BROADCAST_BASE_DELAY + random.uniform(0, BROADCAST_JITTER)
        await asyncio.sleep(delay)

    db.mark_scheduled_broadcast_sent(b_id)
    logger.info(f"Рассылка #{b_id}: {success_count} ok, {error_count} err, {deactivated_count} deactivated")

    result_text = (
        f"✅ Запланированная рассылка <b>#{b_id}</b> выполнена.\n"
        f"📤 Отправлено: {success_count}, ❌ Ошибок: {error_count}"
    )
    if deactivated_count:
        result_text += f"\n🚫 Деактивировано: {deactivated_count}"

    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(chat_id=admin_id, text=result_text, parse_mode="HTML")
        except Exception:
            pass