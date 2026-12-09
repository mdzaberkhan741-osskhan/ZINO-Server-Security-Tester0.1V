import os
from dotenv import load_dotenv

load_dotenv()

DISCORD_BOT_TOKEN: str = os.getenv("DISCORD_BOT_TOKEN", "").strip()
_raw_owner_id: str = os.getenv("BOT_OWNER_ID", "").strip()
BOT_OWNER_ID: int = int(_raw_owner_id) if _raw_owner_id.isdigit() else 0

BRAND_NAME = "ZINO // SEC-OPS TERMINAL"
BRAND_FOOTER = "root@zino-secops:~# Defensive Audit Engine | No Flood / Authorized Only"

COLOR_PRIMARY = 0x050A0E
COLOR_ACCENT = 0x00F0FF
COLOR_ONLINE = 0x00FF41
COLOR_OFFLINE = 0xFF003C
COLOR_WARNING = 0xFFE600

MAX_PROBE_DURATION_SEC: int = 60
MIN_PROBE_DURATION_SEC: int = 5
DEFAULT_PROBE_DURATION_SEC: int = 30
PROBE_INTERVAL_SEC: float = 5.0
MC_REQUEST_TIMEOUT_SEC: float = 4.0
DEFAULT_MC_PORT: int = 25565

COMMAND_COOLDOWN_SEC: float = 3.0
MAX_VIOLATIONS_BEFORE_TEMP_LOCK: int = 5
TEMP_LOCK_DURATION_SEC: int = 60

STATE_FILE_PATH: str = os.path.join("data", "bot_state.json")
