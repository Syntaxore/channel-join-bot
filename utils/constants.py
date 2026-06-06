WELCOME_MESSAGE_KEY = "welcome_message"
WELCOME_PHOTO_KEY = "welcome_photo"
WELCOME_VIDEO_KEY = "welcome_video"
PARSE_MODE_KEY = "parse_mode"


def channel_key(key: str, chat_id: int) -> str:
    return f"{key}:{chat_id}"
