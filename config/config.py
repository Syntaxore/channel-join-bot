import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
MEDIA_DIR = os.path.join(BASE_DIR, "media")
DB_DIR = os.path.join(DATA_DIR, "db")

for directory in [DATA_DIR, MEDIA_DIR, DB_DIR,
                  os.path.join(MEDIA_DIR, "photos"),
                  os.path.join(MEDIA_DIR, "videos"),
                  os.path.join(MEDIA_DIR, "broadcast_photos"),
                  os.path.join(MEDIA_DIR, "broadcast_videos")]:
    if not os.path.exists(directory):
        os.makedirs(directory)

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = list(map(int, os.getenv("ADMIN_IDS", "").split(","))) if os.getenv("ADMIN_IDS") else []

_channel_ids_env = os.getenv("CHANNEL_IDS", "")
_channel_id_env = os.getenv("CHANNEL_ID", "")

if _channel_ids_env:
    CHANNEL_IDS = list(map(int, _channel_ids_env.split(",")))
elif _channel_id_env:
    CHANNEL_IDS = [int(_channel_id_env)]
else:
    CHANNEL_IDS = []

DB_FILE = os.path.join(DB_DIR, "zajavki.db")
PHOTOS_DIR = os.path.join(MEDIA_DIR, "photos")
VIDEOS_DIR = os.path.join(MEDIA_DIR, "videos")
BROADCAST_PHOTOS_DIR = os.path.join(MEDIA_DIR, "broadcast_photos")
BROADCAST_VIDEOS_DIR = os.path.join(MEDIA_DIR, "broadcast_videos")

WELCOME_MESSAGE = os.getenv(
    "WELCOME_MESSAGE",
    "Здравствуйте, {user_name}! Спасибо за заявку на вступление в канал {chat_title}. "
    "Ваша заявка рассматривается администратором."
)
