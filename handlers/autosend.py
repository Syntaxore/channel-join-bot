import logging
import os
from aiogram import Router, F, Bot
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.fsm.context import FSMContext

from config.config import ADMIN_IDS, CHANNEL_IDS
from database import Database
from utils.states import AutoSendStates
from utils.helpers import deserialize_entities, deserialize_buttons, build_inline_keyboard

router = Router()
logger = logging.getLogger(__name__)
db = Database()

PRESET_DELAYS = [
    ("Сразу", 0),
    ("2 сек", 2),
    ("5 сек", 5),
    ("10 сек", 10),
    ("30 сек", 30),
    ("1 мин", 60),
    ("5 мин", 300),
    ("10 мин", 600),
    ("1 час", 3600),
]


def _delay_label(seconds: int) -> str:
    for label, val in PRESET_DELAYS:
        if val == seconds:
            return label
    if seconds < 60:
        return f"{seconds} сек"
    if seconds < 3600:
        return f"{seconds // 60} мин"
    return f"{seconds // 3600} ч"


def _rules_list_kb(rules) -> InlineKeyboardMarkup:
    rows = []
    for rule in rules:
        r_id = rule[0]
        delay = rule[3]
        is_active = rule[4]
        tpl_name = rule[7]
        status = "✅" if is_active else "❌"
        label = f"{status} {_delay_label(delay)} — {tpl_name[:20]}"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"as_detail:{r_id}")])
    rows.append([
        InlineKeyboardButton(text="➕ Добавить", callback_data="as_create"),
        InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data == "menu:autosend")
async def cb_autosend_menu(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return
    await state.clear()

    rules = db.get_all_auto_send_rules()
    if not rules:
        await callback_query.message.edit_text(
            "⚡ <b>Авторассылка</b>\n\n"
            "Правил нет. После подачи заявки бот может автоматически отправить шаблон через заданное время.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="➕ Добавить правило", callback_data="as_create")],
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
            ])
        )
    else:
        await callback_query.message.edit_text(
            f"⚡ <b>Авторассылка</b> — {len(rules)} правил\n\n"
            "После подачи заявки бот отправит шаблон с указанной задержкой.",
            parse_mode="HTML",
            reply_markup=_rules_list_kb(rules)
        )


@router.callback_query(F.data.startswith("as_detail:"))
async def cb_as_detail(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    rule_id = int(callback_query.data.split(":")[1])
    rules = db.get_all_auto_send_rules()
    rule = next((r for r in rules if r[0] == rule_id), None)

    if not rule:
        await callback_query.answer("Правило не найдено.")
        return

    r_id, chat_id, tpl_id, delay, is_active, created_by, created_at, tpl_name, *_ = rule
    status = "✅ Активно" if is_active else "❌ Отключено"

    text = (
        f"⚡ <b>Правило #{r_id}</b>\n\n"
        f"📡 Канал: <code>{chat_id}</code>\n"
        f"🃏 Шаблон: <b>{tpl_name}</b>\n"
        f"⏱ Задержка: <b>{_delay_label(delay)}</b>\n"
        f"📌 Статус: {status}"
    )

    toggle_label = "❌ Отключить" if is_active else "✅ Включить"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=toggle_label, callback_data=f"as_toggle:{r_id}"),
            InlineKeyboardButton(text="👁 Шаблон", callback_data=f"as_preview:{r_id}"),
        ],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"as_delete:{r_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:autosend")],
    ])
    await callback_query.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("as_toggle:"))
async def cb_as_toggle(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    rule_id = int(callback_query.data.split(":")[1])
    new_state = db.toggle_auto_send_rule(rule_id)
    if new_state is None:
        await callback_query.answer("Ошибка.")
        return

    state_text = "включено ✅" if new_state else "отключено ❌"
    await callback_query.answer(f"Правило {state_text}")

    rules = db.get_all_auto_send_rules()
    rule = next((r for r in rules if r[0] == rule_id), None)
    if not rule:
        await callback_query.message.edit_text(
            "Правило не найдено.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:autosend")]
            ])
        )
        return

    r_id, chat_id, tpl_id, delay, is_active, created_by, created_at, tpl_name, *_ = rule
    status = "✅ Активно" if is_active else "❌ Отключено"
    text = (
        f"⚡ <b>Правило #{r_id}</b>\n\n"
        f"📡 Канал: <code>{chat_id}</code>\n"
        f"🃏 Шаблон: <b>{tpl_name}</b>\n"
        f"⏱ Задержка: <b>{_delay_label(delay)}</b>\n"
        f"📌 Статус: {status}"
    )
    toggle_label = "❌ Отключить" if is_active else "✅ Включить"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=toggle_label, callback_data=f"as_toggle:{r_id}"),
            InlineKeyboardButton(text="👁 Шаблон", callback_data=f"as_preview:{r_id}"),
        ],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"as_delete:{r_id}")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="menu:autosend")],
    ])
    await callback_query.message.edit_text(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("as_preview:"))
async def cb_as_preview(callback_query: CallbackQuery, bot: Bot):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    rule_id = int(callback_query.data.split(":")[1])
    rules = db.get_all_auto_send_rules()
    rule = next((r for r in rules if r[0] == rule_id), None)
    if not rule:
        await callback_query.answer("Правило не найдено.")
        return

    _, _, tpl_id, _, _, _, _, tpl_name, text, entities_str, photo_path, buttons_str, *rest = rule
    video_path = rest[0] if rest else None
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


@router.callback_query(F.data.startswith("as_delete:"))
async def cb_as_delete(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    rule_id = int(callback_query.data.split(":")[1])
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Удалить", callback_data=f"as_delete_confirm:{rule_id}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data=f"as_detail:{rule_id}"),
        ]
    ])
    await callback_query.message.edit_text(
        "🗑 Удалить это правило авторассылки?",
        reply_markup=kb
    )


@router.callback_query(F.data.startswith("as_delete_confirm:"))
async def cb_as_delete_confirm(callback_query: CallbackQuery):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    rule_id = int(callback_query.data.split(":")[1])
    db.delete_auto_send_rule(rule_id)
    await callback_query.answer("Правило удалено.")

    rules = db.get_all_auto_send_rules()
    if not rules:
        await callback_query.message.edit_text(
            "⚡ <b>Авторассылка</b>\n\nПравил нет.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="➕ Добавить правило", callback_data="as_create")],
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
            ])
        )
    else:
        await callback_query.message.edit_text(
            f"⚡ <b>Авторассылка</b> — {len(rules)} правил",
            parse_mode="HTML",
            reply_markup=_rules_list_kb(rules)
        )


@router.callback_query(F.data == "as_create")
async def cb_as_create(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    templates = db.get_all_templates()
    if not templates:
        await callback_query.answer("Сначала создайте шаблон.", show_alert=True)
        return

    if not CHANNEL_IDS:
        await callback_query.answer("Каналы не настроены в .env", show_alert=True)
        return

    await state.set_state(AutoSendStates.waiting_for_channel)

    rows = [
        [InlineKeyboardButton(text=f"📡 {cid}", callback_data=f"as_ch:{cid}")]
        for cid in CHANNEL_IDS
    ]
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="menu:autosend")])

    await callback_query.message.edit_text(
        "⚡ <b>Новое правило авторассылки</b>\n\nШаг 1/3 — Выберите канал:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("as_ch:"), AutoSendStates.waiting_for_channel)
async def as_step_channel(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    chat_id = int(callback_query.data.split(":")[1])
    await state.update_data(chat_id=chat_id)
    await state.set_state(AutoSendStates.waiting_for_template)

    templates = db.get_all_templates()
    rows = [
        [InlineKeyboardButton(text=f"🃏 {t[1]}", callback_data=f"as_tpl:{t[0]}")]
        for t in templates
    ]
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="menu:autosend")])

    await callback_query.message.edit_text(
        "Шаг 2/3 — Выберите шаблон сообщения:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("as_tpl:"), AutoSendStates.waiting_for_template)
async def as_step_template(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    tpl_id = int(callback_query.data.split(":")[1])
    await state.update_data(template_id=tpl_id)
    await state.set_state(AutoSendStates.waiting_for_delay)

    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"as_delay:{val}")]
        for label, val in PRESET_DELAYS
    ]
    rows.append([InlineKeyboardButton(text="✏️ Своё время", callback_data="as_delay:custom")])
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="menu:autosend")])

    await callback_query.message.edit_text(
        "Шаг 3/3 — Задержка перед отправкой после подачи заявки:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("as_delay:"), AutoSendStates.waiting_for_delay)
async def as_step_delay_cb(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    val = callback_query.data.split(":")[1]
    if val == "custom":
        await callback_query.message.edit_text(
            "Введите задержку в секундах (целое число):\n\nНапример: <code>120</code> = 2 минуты",
            parse_mode="HTML"
        )
        return

    delay = int(val)
    await state.update_data(delay=delay)
    await _as_show_confirm(callback_query.message, state)


@router.message(AutoSendStates.waiting_for_delay)
async def as_step_delay_text(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    if not message.text or not message.text.strip().isdigit():
        await message.answer("Введите целое число секунд.")
        return

    delay = int(message.text.strip())
    await state.update_data(delay=delay)
    await _as_show_confirm(message, state)


async def _as_show_confirm(message, state: FSMContext):
    data = await state.get_data()
    chat_id = data.get("chat_id")
    tpl_id = data.get("template_id")
    delay = data.get("delay", 0)

    tpl = db.get_template_by_id(tpl_id)
    tpl_name = tpl[1] if tpl else f"#{tpl_id}"

    text = (
        f"⚡ <b>Подтвердите правило</b>\n\n"
        f"📡 Канал: <code>{chat_id}</code>\n"
        f"🃏 Шаблон: <b>{tpl_name}</b>\n"
        f"⏱ Задержка: <b>{_delay_label(delay)}</b>\n\n"
        "После подачи заявки бот отправит это сообщение пользователю."
    )

    await state.set_state(AutoSendStates.confirm)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Создать", callback_data="as_confirm:yes"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="as_confirm:no"),
    ]])

    if hasattr(message, 'edit_text'):
        await message.edit_text(text, parse_mode="HTML", reply_markup=kb)
    else:
        await message.answer(text, parse_mode="HTML", reply_markup=kb)


@router.callback_query(F.data.startswith("as_confirm:"))
async def as_confirm(callback_query: CallbackQuery, state: FSMContext):
    if callback_query.from_user.id not in ADMIN_IDS:
        await callback_query.answer("Нет прав.")
        return

    choice = callback_query.data.split(":")[1]
    if choice == "no":
        await state.clear()
        await callback_query.message.edit_text(
            "❌ Создание правила отменено.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
            ])
        )
        return

    data = await state.get_data()
    rule_id = db.add_auto_send_rule(
        chat_id=data["chat_id"],
        template_id=data["template_id"],
        delay_seconds=data.get("delay", 0),
        created_by=callback_query.from_user.id
    )
    await state.clear()

    if rule_id:
        await callback_query.message.edit_text(
            f"✅ Правило <b>#{rule_id}</b> создано!",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="⚡ Авторассылка", callback_data="menu:autosend")],
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")],
            ])
        )
    else:
        await callback_query.message.edit_text(
            "❌ Ошибка при создании правила.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main")]
            ])
        )
