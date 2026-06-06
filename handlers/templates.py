import logging
import os
import json
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext

from config.config import ADMIN_IDS
from database import Database
from utils.states import TemplateStates
from utils.helpers import (
    save_photo, save_video, serialize_entities, deserialize_entities,
    serialize_buttons, deserialize_buttons, build_inline_keyboard
)

router = Router()
logger = logging.getLogger(__name__)
db = Database()


def back_kb(target: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data=target)]
    ])


def templates_list_kb(templates) -> InlineKeyboardMarkup:
    rows = []
    for t in templates:
        t_id, name, *_ = t
        rows.append([InlineKeyboardButton(text=f"🃏 {name}", callback_data=f"tpl_detail:{t_id}")])
    rows.append([
        InlineKeyboardButton(text="➕ Создать", callback_data="tpl_create"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _media_choice_kb(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="📷 Фото", callback_data=f"{prefix}:photo"),
        InlineKeyboardButton(text="🎥 Видео", callback_data=f"{prefix}:video"),
        InlineKeyboardButton(text="➡️ Пропустить", callback_data=f"{prefix}:no"),
    ]])


@router.callback_query(F.data == "menu:templates")
async def cb_templates_menu(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    await state.clear()
    templates = db.get_all_templates()
    if not templates:
        await callback_query.message.edit_text(
            "🃏 <b>Шаблоны рассылок</b>\n\nШаблонов пока нет.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="➕ Создать шаблон", callback_data="tpl_create")],
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
            ])
        )
    else:
        await callback_query.message.edit_text(
            f"🃏 <b>Шаблоны рассылок</b> — {len(templates)} шт.",
            parse_mode="HTML",
            reply_markup=templates_list_kb(templates)
        )


@router.callback_query(F.data.startswith("tpl_detail:"))
async def cb_tpl_detail(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    tpl_id = int(callback_query.data.split(":")[1])
    tpl = db.get_template_by_id(tpl_id)
    if not tpl:
        await callback_query.answer("Шаблон не найден.")
        return

    t_id, name, text, entities_str, photo_path, buttons_str, created_by, created_at, *rest = tpl
    video_path = rest[0] if rest else None
    buttons = deserialize_buttons(buttons_str)
    has_photo = "✅" if photo_path and os.path.exists(photo_path) else "❌"
    has_video = "✅" if video_path and os.path.exists(video_path) else "❌"
    btns_info = f"{len(buttons)} кнопок" if buttons else "нет"

    info = (
        f"🃏 <b>Шаблон #{t_id}</b>\n\n"
        f"📌 Название: <b>{name}</b>\n"
        f"🖼 Фото: {has_photo}\n"
        f"🎥 Видео: {has_video}\n"
        f"🔘 Кнопки: {btns_info}\n\n"
        f"📝 Текст:\n{text[:300]}{'...' if len(text) > 300 else ''}"
    )

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👁 Предпросмотр", callback_data=f"tpl_preview:{t_id}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"tpl_delete:{t_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:templates")],
    ])
    await callback_query.message.edit_text(info, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("tpl_preview:"))
async def cb_tpl_preview(callback_query: CallbackQuery, bot: Bot):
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
        if video_path and os.path.exists(video_path):
            await bot.send_video(
                chat_id=callback_query.from_user.id,
                video=FSInputFile(video_path),
                caption=text,
                caption_entities=entities,
                reply_markup=markup
            )
        elif photo_path and os.path.exists(photo_path):
            await bot.send_photo(
                chat_id=callback_query.from_user.id,
                photo=FSInputFile(photo_path),
                caption=text,
                caption_entities=entities,
                reply_markup=markup
            )
        else:
            await bot.send_message(
                chat_id=callback_query.from_user.id,
                text=text,
                entities=entities,
                reply_markup=markup
            )
    except Exception as e:
        await bot.send_message(
            chat_id=callback_query.from_user.id,
            text=f"Ошибка предпросмотра: {e}"
        )


@router.callback_query(F.data.startswith("tpl_delete:"))
async def cb_tpl_delete(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    tpl_id = int(callback_query.data.split(":")[1])

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"tpl_delete_confirm:{tpl_id}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data=f"tpl_detail:{tpl_id}"),
        ]
    ])
    await callback_query.message.edit_text(
        "🗑 Удалить шаблон? Все связанные правила авторассылки тоже будут удалены.",
        reply_markup=kb
    )


@router.callback_query(F.data.startswith("tpl_delete_confirm:"))
async def cb_tpl_delete_confirm(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    tpl_id = int(callback_query.data.split(":")[1])
    db.delete_template(tpl_id)
    await callback_query.answer("Шаблон удалён.")

    templates = db.get_all_templates()
    if not templates:
        await callback_query.message.edit_text(
            "🃏 <b>Шаблоны рассылок</b>\n\nШаблонов нет.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="➕ Создать шаблон", callback_data="tpl_create")],
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
            ])
        )
    else:
        await callback_query.message.edit_text(
            f"🃏 <b>Шаблоны рассылок</b> — {len(templates)} шт.",
            parse_mode="HTML",
            reply_markup=templates_list_kb(templates)
        )


@router.callback_query(F.data == "tpl_create")
async def cb_tpl_create(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    await state.set_state(TemplateStates.waiting_for_name)
    await callback_query.message.edit_text(
        "🃏 <b>Новый шаблон</b>\n\n"
        "Шаг 1/4 — Введите название шаблона (для вашего удобства).\n\n"
        "Для отмены — /cancel",
        parse_mode="HTML"
    )


@router.message(TemplateStates.waiting_for_name)
async def tpl_step_name(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    if not message.text:
        await message.answer("Введите текстовое название.")
        return

    await state.update_data(name=message.text.strip())
    await state.set_state(TemplateStates.waiting_for_text)
    await message.answer(
        "Шаг 2/4 — Отправьте текст сообщения.\n"
        "Форматирование поддерживается (жирный, курсив, ссылки и т.д.)\n\n"
        "Для отмены — /cancel"
    )


@router.message(TemplateStates.waiting_for_text)
async def tpl_step_text(message: Message, state: FSMContext):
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
        "Шаг 3/4 — Прикрепить медиафайл?",
        reply_markup=_media_choice_kb("tpl_media")
    )


@router.callback_query(F.data.startswith("tpl_media:"))
async def tpl_media_choice(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    choice = callback_query.data.split(":")[1]
    if choice == "photo":
        await state.update_data(media_type="photo")
        await state.set_state(TemplateStates.waiting_for_photo)
        await callback_query.message.edit_text(
            "Отправьте фотографию для шаблона.\n\nДля отмены — /cancel"
        )
    elif choice == "video":
        await state.update_data(media_type="video")
        await state.set_state(TemplateStates.waiting_for_photo)
        await callback_query.message.edit_text(
            "Отправьте видео для шаблона.\n\nДля отмены — /cancel"
        )
    else:
        await state.update_data(photo_path=None, video_path=None)
        await state.set_state(TemplateStates.waiting_for_buttons)
        await callback_query.message.edit_text(
            "Шаг 4/4 — Добавить инлайн-кнопки?\n\n"
            "Кнопки задаются в формате (каждая с новой строки):\n"
            "<code>Текст кнопки | https://ссылка.ru</code>\n\n"
            "Или нажмите «Пропустить».",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="➡️ Пропустить", callback_data="tpl_buttons:skip")
            ]])
        )


@router.message(TemplateStates.waiting_for_photo, F.photo)
async def tpl_step_photo(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return
    try:
        photo = message.photo[-1]
        photo_file = await bot.get_file(photo.file_id)
        photo_bytes = await bot.download_file(photo_file.file_path)

        photo_path = save_photo(
            photo_bytes=photo_bytes,
            folder="broadcast",
            name_prefix="tpl",
            user_id=message.from_user.id,
            date_str=message.date.strftime('%Y%m%d%H%M%S')
        )
        await state.update_data(photo_path=photo_path, video_path=None)
        await state.set_state(TemplateStates.waiting_for_buttons)
        await message.answer(
            "✅ Фото сохранено.\n\n"
            "Шаг 4/4 — Добавить инлайн-кнопки?\n\n"
            "Формат (каждая кнопка с новой строки):\n"
            "<code>Текст кнопки | https://ссылка.ru</code>\n\n"
            "Или нажмите «Пропустить».",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="➡️ Пропустить", callback_data="tpl_buttons:skip")
            ]])
        )
    except Exception as e:
        await message.answer(f"Ошибка при сохранении фото: {e}")
        logger.error(f"tpl photo save error: {e}")


@router.message(TemplateStates.waiting_for_photo, F.video)
async def tpl_step_video(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        return
    try:
        video_file = await bot.get_file(message.video.file_id)
        video_bytes = await bot.download_file(video_file.file_path)

        video_path = save_video(
            video_bytes=video_bytes,
            folder="broadcast",
            name_prefix="tpl",
            user_id=message.from_user.id,
            date_str=message.date.strftime('%Y%m%d%H%M%S')
        )
        await state.update_data(video_path=video_path, photo_path=None)
        await state.set_state(TemplateStates.waiting_for_buttons)
        await message.answer(
            "✅ Видео сохранено.\n\n"
            "Шаг 4/4 — Добавить инлайн-кнопки?\n\n"
            "Формат (каждая кнопка с новой строки):\n"
            "<code>Текст кнопки | https://ссылка.ru</code>\n\n"
            "Или нажмите «Пропустить».",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="➡️ Пропустить", callback_data="tpl_buttons:skip")
            ]])
        )
    except Exception as e:
        await message.answer(f"Ошибка при сохранении видео: {e}")
        logger.error(f"tpl video save error: {e}")


@router.callback_query(F.data == "tpl_buttons:skip")
async def tpl_buttons_skip(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    await state.update_data(buttons_json=None)
    await _tpl_show_confirm(callback_query.message, state)


@router.message(TemplateStates.waiting_for_buttons)
async def tpl_step_buttons(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    if not message.text:
        await message.answer("Отправьте текст или нажмите «Пропустить».")
        return

    buttons = []
    errors = []
    for i, line in enumerate(message.text.strip().splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if "|" not in line:
            errors.append(f"Строка {i}: нет разделителя |")
            continue
        parts = line.split("|", 1)
        text_btn = parts[0].strip()
        url = parts[1].strip()
        if not text_btn or not url:
            errors.append(f"Строка {i}: пустой текст или URL")
            continue
        if not url.startswith(("http://", "https://", "tg://")):
            errors.append(f"Строка {i}: URL должен начинаться с http/https/tg://")
            continue
        buttons.append({"text": text_btn, "url": url})

    if errors:
        await message.answer(
            "⚠️ Ошибки в кнопках:\n" + "\n".join(errors) +
            "\n\nИсправьте и отправьте снова, или нажмите «Пропустить».",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="➡️ Пропустить", callback_data="tpl_buttons:skip")
            ]])
        )
        return

    buttons_json = serialize_buttons(buttons) if buttons else None
    await state.update_data(buttons_json=buttons_json)
    await _tpl_show_confirm(message, state)


async def _tpl_show_confirm(message: Message, state: FSMContext):
    data = await state.get_data()
    name = data.get("name", "")
    text = data.get("text", "")
    photo_path = data.get("photo_path")
    video_path = data.get("video_path")
    buttons_json = data.get("buttons_json")

    buttons = deserialize_buttons(buttons_json)
    has_photo = "✅" if photo_path and os.path.exists(photo_path) else "❌"
    has_video = "✅" if video_path and os.path.exists(video_path) else "❌"
    btns_info = "\n".join(f"  • {b['text']} → {b['url']}" for b in buttons) if buttons else "нет"

    confirm_text = (
        f"📋 <b>Проверьте шаблон</b>\n\n"
        f"📌 Название: <b>{name}</b>\n"
        f"🖼 Фото: {has_photo}\n"
        f"🎥 Видео: {has_video}\n"
        f"🔘 Кнопки: {btns_info}\n\n"
        f"📝 Текст:\n{text[:300]}{'...' if len(text) > 300 else ''}"
    )

    await state.set_state(TemplateStates.confirm)
    await message.answer(
        confirm_text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Сохранить", callback_data="tpl_confirm:yes"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="tpl_confirm:no"),
        ]])
    )


@router.callback_query(F.data.startswith("tpl_confirm:"))
async def tpl_confirm(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    choice = callback_query.data.split(":")[1]
    if choice == "no":
        await state.clear()
        await callback_query.message.edit_text(
            "❌ Создание шаблона отменено.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
            ])
        )
        return

    data = await state.get_data()
    tpl_id = db.add_broadcast_template(
        name=data.get("name", ""),
        text=data.get("text", ""),
        entities=data.get("entities_json"),
        photo_path=data.get("photo_path"),
        buttons=data.get("buttons_json"),
        created_by=callback_query.from_user.id,
        video_path=data.get("video_path")
    )
    await state.clear()

    if tpl_id:
        await callback_query.message.edit_text(
            f"✅ Шаблон <b>#{tpl_id}</b> сохранён!",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🃏 К шаблонам", callback_data="menu:templates")],
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
            ])
        )
    else:
        await callback_query.message.edit_text(
            "❌ Ошибка при сохранении шаблона.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
            ])
        )
