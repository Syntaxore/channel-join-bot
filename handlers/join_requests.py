import logging
import os
import asyncio
from aiogram import Router, F, Bot
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    ChatJoinRequest, Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
)
from aiogram.enums import ParseMode

from config.config import ADMIN_IDS, WELCOME_MESSAGE, CHANNEL_IDS
from database import Database
from utils.constants import WELCOME_MESSAGE_KEY, WELCOME_PHOTO_KEY, WELCOME_VIDEO_KEY, PARSE_MODE_KEY, channel_key
from utils.helpers import deserialize_entities, deserialize_buttons, build_inline_keyboard
from handlers.menu import get_auto_approve, main_menu_kb

router = Router()
logger = logging.getLogger(__name__)
db = Database()


async def _send_media(bot: Bot, chat_id: int, text: str, entities, photo_path: str, video_path: str,
                      parse_mode=None, markup=None):
    if video_path and os.path.exists(video_path):
        await bot.send_video(
            chat_id=chat_id,
            video=FSInputFile(video_path),
            caption=text,
            parse_mode=parse_mode,
            caption_entities=entities,
            reply_markup=markup
        )
    elif photo_path and os.path.exists(photo_path):
        await bot.send_photo(
            chat_id=chat_id,
            photo=FSInputFile(photo_path),
            caption=text,
            parse_mode=parse_mode,
            caption_entities=entities,
            reply_markup=markup
        )
    else:
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode=parse_mode,
            entities=entities,
            reply_markup=markup
        )


async def _fire_auto_send_rules(bot: Bot, user_id: int, chat_id: int):
    rules = db.get_auto_send_rules(chat_id)
    for rule in rules:
        rule_id = rule[0]
        delay = rule[3]
        text = rule[8]
        entities_str = rule[9]
        photo_path = rule[10]
        buttons_str = rule[11]
        video_path = rule[12] if len(rule) > 12 else None

        entities = deserialize_entities(entities_str)
        markup = build_inline_keyboard(deserialize_buttons(buttons_str))

        if delay > 0:
            await asyncio.sleep(delay)

        try:
            await _send_media(bot, user_id, text, entities, photo_path, video_path, markup=markup)
        except Exception as e:
            logger.error(f"auto_send rule #{rule_id} to user {user_id}: {e}")


@router.chat_join_request()
async def process_join_request(join_request: ChatJoinRequest, bot: Bot):
    user = join_request.from_user
    chat = join_request.chat
    chat_id = chat.id

    parse_mode_setting = db.get_setting(channel_key(PARSE_MODE_KEY, chat_id), "none")

    parse_mode = None
    entities = None

    if parse_mode_setting == "entities":
        welcome_message_template = db.get_setting(
            channel_key("welcome_message_formatted", chat_id), WELCOME_MESSAGE
        )
        entities_str = db.get_setting(channel_key("welcome_message_entities", chat_id), None)
        entities = deserialize_entities(entities_str)
    elif parse_mode_setting == "html":
        welcome_message_template = db.get_setting(channel_key(WELCOME_MESSAGE_KEY, chat_id), WELCOME_MESSAGE)
        parse_mode = ParseMode.HTML
    elif parse_mode_setting == "markdown":
        welcome_message_template = db.get_setting(channel_key(WELCOME_MESSAGE_KEY, chat_id), WELCOME_MESSAGE)
        parse_mode = ParseMode.MARKDOWN
    else:
        welcome_message_template = db.get_setting(channel_key(WELCOME_MESSAGE_KEY, chat_id), WELCOME_MESSAGE)

    photo_path = db.get_setting(channel_key(WELCOME_PHOTO_KEY, chat_id), None)
    video_path = db.get_setting(channel_key(WELCOME_VIDEO_KEY, chat_id), None)

    welcome_text = welcome_message_template.format(
        user_name=user.full_name,
        chat_title=chat.title
    )

    try:
        request_id = db.add_request(
            user_id=user.id,
            username=user.username,
            full_name=user.full_name,
            chat_id=chat_id,
            chat_title=chat.title
        )

        try:
            await _send_media(bot, user.id, welcome_text, entities, photo_path, video_path, parse_mode=parse_mode)
        except Exception as send_error:
            logger.error(f"Welcome send error to {user.id}: {send_error}")

        admin_text = (
            f"🔔 <b>Новая заявка</b>\n\n"
            f"👤 {user.full_name}"
        )
        if user.username:
            admin_text += f" (@{user.username})"
        admin_text += (
            f"\n🆔 {user.id}\n"
            f"📡 {chat.title}\n"
            f"📝 Заявка #{request_id}"
        )

        markup = None

        if get_auto_approve(chat_id):
            await join_request.approve()
            db.auto_approve_request(user.id, chat_id)
            admin_text += "\n\n✅ Автоматически одобрена"
        else:
            markup = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="✅ Одобрить",
                    callback_data=f"approve:{request_id}:{user.id}:{chat_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=f"reject:{request_id}:{user.id}:{chat_id}"
                ),
            ]])

        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(
                    chat_id=admin_id,
                    text=admin_text,
                    parse_mode="HTML",
                    reply_markup=markup
                )
            except Exception as e:
                logger.error(f"Notify admin {admin_id}: {e}")

        rules = db.get_auto_send_rules(chat_id)
        if rules:
            asyncio.create_task(_fire_auto_send_rules(bot, user.id, chat_id))

    except Exception as e:
        logger.error(f"process_join_request error for {user.id}: {e}")


@router.callback_query(F.data.startswith(("approve:", "reject:")))
async def process_callback(callback_query: CallbackQuery, bot: Bot):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    parts = callback_query.data.split(":")
    action = parts[0]
    request_id = int(parts[1])
    user_id = int(parts[2])
    chat_id = int(parts[3])

    request_data = db.get_request_by_id(request_id)

    if not request_data or request_data[7] != "pending":
        await callback_query.answer("Заявка уже обработана.")
        try:
            await callback_query.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return

    try:
        if action == "approve":
            chat = await bot.get_chat(chat_id)
            await bot.approve_chat_join_request(chat_id=chat_id, user_id=user_id)
            db.approve_request(request_id, callback_query.from_user.id)
            await callback_query.answer("✅ Одобрено!")

            try:
                await bot.send_message(
                    chat_id=user_id,
                    text=f"✅ Ваша заявка в канал <b>{chat.title}</b> одобрена!",
                    parse_mode="HTML"
                )
            except Exception as e:
                logger.error(f"Notify user {user_id}: {e}")

            await callback_query.message.edit_text(
                callback_query.message.text +
                f"\n\n✅ Одобрено: {callback_query.from_user.full_name}",
                reply_markup=None
            )

        elif action == "reject":
            db.reject_request(request_id, callback_query.from_user.id)
            await callback_query.answer("❌ Отклонено!")
            await callback_query.message.edit_text(
                callback_query.message.text +
                f"\n\n❌ Отклонено: {callback_query.from_user.full_name}",
                reply_markup=None
            )

    except Exception as e:
        logger.error(f"process_callback error: {e}")
        await callback_query.answer(f"Ошибка: {e}", show_alert=True)


@router.callback_query(F.data == "menu:requests")
async def cb_requests_menu(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    pending = db.get_pending_requests()

    if not pending:
        await callback_query.message.edit_text(
            "📋 <b>Заявки</b>\n\nОжидающих заявок нет.",
            parse_mode="HTML",
            reply_markup=back_to_main_kb()
        )
        return

    await callback_query.message.edit_text(
        f"📋 <b>Заявки</b> — ожидает {len(pending)} шт.\n\nВыберите для просмотра:",
        parse_mode="HTML",
        reply_markup=_requests_list_kb(pending)
    )


def _requests_list_kb(requests) -> InlineKeyboardMarkup:
    rows = []
    for req in requests[:10]:
        req_id, user_id, username, full_name, chat_id, chat_title, *_ = req
        label = f"#{req_id} — {full_name[:20]}"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"req_detail:{req_id}")])
    rows.append([InlineKeyboardButton(text="🏠 Главное меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="menu:main")]
    ])


@router.callback_query(F.data.startswith("req_detail:"))
async def cb_req_detail(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    request_id = int(callback_query.data.split(":")[1])
    req = db.get_request_by_id(request_id)

    if not req:
        await callback_query.answer("Заявка не найдена.")
        return

    req_id, user_id, username, full_name, chat_id, chat_title, req_date, status, *_ = req

    text = (
        f"📋 <b>Заявка #{req_id}</b>\n\n"
        f"👤 {full_name}" + (f" (@{username})" if username else "") + "\n"
        f"🆔 {user_id}\n"
        f"📡 {chat_title}\n"
        f"📅 {req_date}\n"
        f"📌 Статус: {status}"
    )

    if status == "pending":
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Одобрить", callback_data=f"approve:{req_id}:{user_id}:{chat_id}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{req_id}:{user_id}:{chat_id}"),
            ],
            [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:requests")],
        ])
    else:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:requests")]
        ])

    await callback_query.message.edit_text(text, parse_mode="HTML", reply_markup=kb)
