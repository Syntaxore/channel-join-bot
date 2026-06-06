import os
import logging
import json
from aiogram.types import MessageEntity, InlineKeyboardMarkup, InlineKeyboardButton
from config.config import PHOTOS_DIR, BROADCAST_PHOTOS_DIR, VIDEOS_DIR, BROADCAST_VIDEOS_DIR

logger = logging.getLogger(__name__)


def save_photo(photo_bytes, folder, name_prefix, user_id, date_str):
    try:
        folder_path = PHOTOS_DIR if folder == "welcome" else BROADCAST_PHOTOS_DIR
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)
        photo_path = os.path.join(folder_path, f"{name_prefix}_{user_id}_{date_str}.jpg")
        with open(photo_path, "wb") as f:
            f.write(photo_bytes.read())
        return photo_path
    except Exception as e:
        logger.error(f"save_photo error: {e}")
        return None


def save_video(video_bytes, folder, name_prefix, user_id, date_str):
    try:
        folder_path = VIDEOS_DIR if folder == "welcome" else BROADCAST_VIDEOS_DIR
        if not os.path.exists(folder_path):
            os.makedirs(folder_path)
        video_path = os.path.join(folder_path, f"{name_prefix}_{user_id}_{date_str}.mp4")
        with open(video_path, "wb") as f:
            f.write(video_bytes.read())
        return video_path
    except Exception as e:
        logger.error(f"save_video error: {e}")
        return None


def serialize_entities(entities):
    if not entities:
        return None
    entities_data = []
    for entity in entities:
        entity_dict = {
            "type": entity.type,
            "offset": entity.offset,
            "length": entity.length,
        }
        if hasattr(entity, 'url') and entity.url:
            entity_dict["url"] = entity.url
        if hasattr(entity, 'user') and entity.user:
            entity_dict["user_id"] = entity.user.id
        if hasattr(entity, 'language') and entity.language:
            entity_dict["language"] = entity.language
        entities_data.append(entity_dict)
    return json.dumps(entities_data)


def deserialize_entities(entities_str):
    if not entities_str:
        return None
    try:
        entities_data = json.loads(entities_str)
        entities = []
        for entity_dict in entities_data:
            entity = MessageEntity(
                type=entity_dict["type"],
                offset=entity_dict["offset"],
                length=entity_dict["length"],
            )
            if "url" in entity_dict:
                entity.url = entity_dict["url"]
            entities.append(entity)
        return entities
    except Exception as e:
        logger.error(f"deserialize_entities error: {e}")
        return None


def serialize_buttons(buttons: list[dict]) -> str:
    return json.dumps(buttons, ensure_ascii=False)


def deserialize_buttons(buttons_str) -> list[dict]:
    if not buttons_str:
        return []
    try:
        return json.loads(buttons_str)
    except Exception as e:
        logger.error(f"deserialize_buttons error: {e}")
        return []


def build_inline_keyboard(buttons: list[dict]) -> InlineKeyboardMarkup | None:
    if not buttons:
        return None
    rows = []
    for btn in buttons:
        rows.append([InlineKeyboardButton(text=btn["text"], url=btn["url"])])
    return InlineKeyboardMarkup(inline_keyboard=rows)
