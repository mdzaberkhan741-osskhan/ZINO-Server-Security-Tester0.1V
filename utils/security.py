import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

import discord

from config import (
    BOT_OWNER_ID,
    COMMAND_COOLDOWN_SEC,
    MAX_VIOLATIONS_BEFORE_TEMP_LOCK,
    STATE_FILE_PATH,
    TEMP_LOCK_DURATION_SEC,
)


@dataclass
class ProbeSession:
    address: str
    host: str
    port: int
    duration_sec: int
    started_by_id: int
    started_by_name: str
    guild_id: Optional[int]
    started_at: float
    started_iso: str
    task: Optional[asyncio.Task] = None
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    total_checks: int = 0
    successful_checks: int = 0
    failed_checks: int = 0
    latencies_ms: List[float] = field(default_factory=list)
    last_error: Optional[str] = None
    status: str = "RUNNING"

    @property
    def success_rate(self) -> float:
        if self.total_checks == 0:
            return 0.0
        return (self.successful_checks / self.total_checks) * 100.0

    @property
    def avg_latency_ms(self) -> Optional[float]:
        if not self.latencies_ms:
            return None
        return sum(self.latencies_ms) / len(self.latencies_ms)

    @property
    def elapsed_sec(self) -> float:
        return max(0.0, time.monotonic() - self.started_at)


class SecurityManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.monitoring_enabled: bool = True
        self.authorized_user_ids: Set[int] = set()
        self.active_probe: Optional[ProbeSession] = None
        self.last_report: Optional[ProbeSession] = None
        self._last_command_time: Dict[int, float] = {}
        self._violation_count: Dict[int, int] = {}
        self._temp_locked_until: Dict[int, float] = {}
        self._load_state()

    def _load_state(self) -> None:
        os.makedirs(os.path.dirname(STATE_FILE_PATH), exist_ok=True)
        if not os.path.exists(STATE_FILE_PATH):
            self._save_state()
            return
        try:
            with open(STATE_FILE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.monitoring_enabled = bool(data.get("monitoring_enabled", True))
            self.authorized_user_ids = {
                int(uid) for uid in data.get("authorized_user_ids", []) if str(uid).isdigit()
            }
        except Exception:
            self.monitoring_enabled = True
            self.authorized_user_ids = set()

    def _save_state(self) -> None:
        os.makedirs(os.path.dirname(STATE_FILE_PATH), exist_ok=True)
        payload = {
            "monitoring_enabled": self.monitoring_enabled,
            "authorized_user_ids": sorted(self.authorized_user_ids),
        }
        tmp = f"{STATE_FILE_PATH}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp, STATE_FILE_PATH)

    def is_bot_owner(self, user_id: int) -> bool:
        return BOT_OWNER_ID != 0 and user_id == BOT_OWNER_ID

    def is_guild_owner(self, interaction: discord.Interaction) -> bool:
        return interaction.guild is not None and interaction.guild.owner_id == interaction.user.id

    def is_admin(self, interaction: discord.Interaction) -> bool:
        return self.is_bot_owner(interaction.user.id) or self.is_guild_owner(interaction)

    def is_authorized_operator(self, interaction: discord.Interaction) -> bool:
        return self.is_admin(interaction) or interaction.user.id in self.authorized_user_ids

    async def set_monitoring_enabled(self, enabled: bool) -> None:
        async with self._lock:
            self.monitoring_enabled = enabled
            self._save_state()

    async def add_authorized_user(self, user_id: int) -> bool:
        async with self._lock:
            if user_id in self.authorized_user_ids:
                return False
            self.authorized_user_ids.add(user_id)
            self._save_state()
            return True

    async def remove_authorized_user(self, user_id: int) -> bool:
        async with self._lock:
            if user_id not in self.authorized_user_ids:
                return False
            self.authorized_user_ids.remove(user_id)
            self._save_state()
            return True

    def check_rate_limit(self, user_id: int) -> tuple[bool, Optional[str]]:
        now = time.monotonic()
        if not self.is_bot_owner(user_id):
            locked_until = self._temp_locked_until.get(user_id, 0.0)
            if now < locked_until:
                rem = int(locked_until - now) + 1
                return False, f"অতিরিক্ত কমান্ডের কারণে আপনাকে {rem} সেকেন্ড বিরতি দেওয়া হয়েছে।"

        last_time = self._last_command_time.get(user_id, 0.0)
        elapsed = now - last_time
        self._last_command_time[user_id] = now

        if elapsed < COMMAND_COOLDOWN_SEC and not self.is_bot_owner(user_id):
            violations = self._violation_count.get(user_id, 0) + 1
            self._violation_count[user_id] = violations
            if violations >= MAX_VIOLATIONS_BEFORE_TEMP_LOCK:
                self._temp_locked_until[user_id] = now + TEMP_LOCK_DURATION_SEC
                self._violation_count[user_id] = 0
                return False, f"খুব দ্রুত কমান্ড দেওয়ায় আপনাকে {TEMP_LOCK_DURATION_SEC} সেকেন্ড লক করা হয়েছে।"
            return False, f"অনুগ্রহ করে {round(COMMAND_COOLDOWN_SEC - elapsed, 1)} সেকেন্ড পর আবার চেষ্টা করুন।"

        return True, None

    async def emergency_stop_probe(self) -> Optional[ProbeSession]:
        async with self._lock:
            probe = self.active_probe
            if probe is None:
                return None
            probe.status = "STOPPED"
            probe.stop_event.set()
            if probe.task and not probe.task.done():
                probe.task.cancel()
            self.last_report = probe
            self.active_probe = None
            return probe


security_manager = SecurityManager()
