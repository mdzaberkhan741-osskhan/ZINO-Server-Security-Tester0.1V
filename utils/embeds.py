from typing import Optional
import discord

from config import (
    BRAND_FOOTER,
    BRAND_NAME,
    COLOR_ACCENT,
    COLOR_OFFLINE,
    COLOR_ONLINE,
    COLOR_PRIMARY,
    COLOR_WARNING,
    MAX_PROBE_DURATION_SEC,
    MC_REQUEST_TIMEOUT_SEC,
    PROBE_INTERVAL_SEC,
)
from utils.security import ProbeSession


def _progress_bar(percent: float, length: int = 12) -> str:
    clamped = max(0.0, min(100.0, percent))
    filled = int(round((clamped / 100.0) * length))
    empty = length - filled
    return f"[{'█' * filled}{'░' * empty}] {clamped:.0f}%"


def _base_embed(title: str, description: str = "", color: int = COLOR_PRIMARY) -> discord.Embed:
    embed = discord.Embed(
        title=f"⚡ {BRAND_NAME} :: {title}",
        description=description,
        color=color,
    )
    embed.set_footer(text=BRAND_FOOTER)
    return embed


def info_embed(title: str, description: str) -> discord.Embed:
    return _base_embed(title, f"```yaml\n{description}\n```", color=COLOR_ACCENT)


def warning_embed(title: str, description: str) -> discord.Embed:
    return _base_embed(title, f"```fix\n[!] {description}\n```", color=COLOR_WARNING)


def error_embed(title: str, description: str) -> discord.Embed:
    return _base_embed(title, f"```diff\n- [ACCESS/ERROR] {description}\n```", color=COLOR_OFFLINE)


def safety_audit_embed(
    address: str,
    online: bool,
    latency_ms: Optional[float] = None,
    online_players: Optional[int] = None,
    max_players: Optional[int] = None,
    version_name: Optional[str] = None,
    query_exposed: bool = False,
    srv_protected: bool = False,
    error_detail: Optional[str] = None,
) -> discord.Embed:
    if not online:
        terminal_out = (
            f"root@zino:~# scan --target {address}\n"
            f"[STATUS]  : OFFLINE / UNREACHABLE\n"
            f"[DETAIL]  : {error_detail or 'Target did not respond to handshake.'}"
        )
        return _base_embed(
            "TARGET UNREACHABLE",
            f"```yaml\n{terminal_out}\n```",
            color=COLOR_OFFLINE,
        )

    score = 60 + (0 if query_exposed else 20) + (20 if srv_protected else 0)
    bar = _progress_bar(score)
    lat_str = f"{latency_ms:.1f} ms" if latency_ms is not None else "N/A"
    plr_str = f"{online_players}/{max_players}" if online_players is not None and max_players is not None else "N/A"
    query_str = "EXPOSED (UDP 25565 OPEN)" if query_exposed else "SECURED (CLOSED)"
    srv_str = "ACTIVE (IP MASKED)" if srv_protected else "DIRECT A-RECORD"

    terminal_block = (
        f"root@zino:~# audit --target {address} --mode safe\n"
        f"┌──────────────────────────────────────────────────┐\n"
        f"│ TARGET   : {address:<37} │\n"
        f"│ STATE    : ONLINE [HANDSHAKE OK]                 │\n"
        f"│ PING     : {lat_str:<37} │\n"
        f"│ PLAYERS  : {plr_str:<37} │\n"
        f"│ ENGINE   : {(version_name or 'Unknown')[:37]:<37} │\n"
        f"├──────────────────────────────────────────────────┤\n"
        f"│ UDP QUERY: {query_str:<37} │\n"
        f"│ DNS SRV  : {srv_str:<37} │\n"
        f"│ SAFETY   : {bar:<37} │\n"
        f"└──────────────────────────────────────────────────┘"
    )

    color = COLOR_ONLINE if score >= 80 else COLOR_WARNING
    embed = _base_embed(
        "RECON & SAFETY TELEMETRY",
        f"```yaml\n{terminal_block}\n```",
        color=color,
    )
    embed.add_field(
        name="🔒 [SYSTEM NOTICE]",
        value=(
            "• এটি পাবলিক কনফিগারেশন অডিট; **DDoS Protection থাকার প্রমাণ নয়**।\n"
            "• প্রকৃত **TPS, CPU, RAM বা Firewall** যাচাইয়ের জন্য সার্ভার কনসোল দেখুন।"
        ),
        inline=False,
    )
    return embed


def probe_started_embed(probe: ProbeSession) -> discord.Embed:
    terminal_block = (
        f"root@zino:~# probe --start {probe.address} --ttl {probe.duration_sec}s\n"
        f"[+] SESSION   : ACTIVE\n"
        f"[+] INTERVAL  : 1 packet / {PROBE_INTERVAL_SEC:.0f}s (Safe Rate)\n"
        f"[+] TIMESTAMP : {probe.started_iso} UTC\n"
        f"[!] ABORT CMD : /probe_stop"
    )
    embed = _base_embed(
        "LIVE PROBE INITIALIZED",
        f"```yaml\n{terminal_block}\n```",
        color=COLOR_ACCENT,
    )
    embed.add_field(name="👤 Authorized Operator", value=f"<@{probe.started_by_id}>", inline=True)
    return embed


def probe_report_embed(probe: ProbeSession) -> discord.Embed:
    avg_lat = f"{probe.avg_latency_ms:.1f} ms" if probe.avg_latency_ms is not None else "N/A"
    bar = _progress_bar(probe.success_rate)
    color = COLOR_ONLINE if probe.success_rate >= 80.0 else COLOR_WARNING
    if probe.total_checks > 0 and probe.successful_checks == 0:
        color = COLOR_OFFLINE

    terminal_block = (
        f"root@zino:~# cat /var/log/zino/probe_report.log\n"
        f"┌──────────────────────────────────────────────────┐\n"
        f"│ TARGET    : {probe.address:<36} │\n"
        f"│ STATUS    : {probe.status:<36} │\n"
        f"│ CHECKS    : {probe.successful_checks}/{probe.total_checks} PASSED (FAILED: {probe.failed_checks}){' ' * 12}│\n"
        f"│ UPTIME    : {bar:<36} │\n"
        f"│ AVG PING  : {avg_lat:<36} │\n"
        f"│ DURATION  : {probe.elapsed_sec:.1f}s{' ' * 31}│\n"
        f"│ TIMESTAMP : {probe.started_iso} UTC{' ' * 13}│\n"
        f"└──────────────────────────────────────────────────┘"
    )
    if probe.last_error:
        terminal_block += f"\n[LAST_ERR]  : {probe.last_error[:90]}"

    embed = _base_embed(
        "DIAGNOSTIC TELEMETRY DUMP",
        f"```yaml\n{terminal_block}\n```",
        color=color,
    )
    embed.add_field(
        name="⚠️ [DISCLAIMER]",
        value="এটি সাধারণ Status Query ফলাফল—**DDoS Protection বা TPS/CPU/RAM প্রমাণ করে না**।",
        inline=False,
    )
    return embed


def bot_status_embed(
    monitoring_enabled: bool,
    latency_ms: float,
    active_probe_address: Optional[str],
    authorized_count: int,
) -> discord.Embed:
    state_str = "ONLINE [ARMED]" if monitoring_enabled else "STANDBY [PAUSED]"
    color = COLOR_ONLINE if monitoring_enabled else COLOR_WARNING
    terminal_block = (
        f"root@zino:~# systemctl status zino-secops\n"
        f"● DAEMON     : CONNECTED TO DISCORD\n"
        f"● ENGINE     : {state_str}\n"
        f"● GATEWAY    : {latency_ms:.0f} ms\n"
        f"● ACTIVE JOB : {active_probe_address or 'IDLE'}\n"
        f"● OPERATORS  : {authorized_count} AUTHORIZED"
    )
    return _base_embed("DAEMON TELEMETRY", f"```yaml\n{terminal_block}\n```", color=color)


def limits_embed() -> discord.Embed:
    terminal_block = (
        f"root@zino:~# cat /etc/zino/security_policy.conf\n"
        f"MAX_DURATION     = {MAX_PROBE_DURATION_SEC}s\n"
        f"RATE_LIMIT       = 1 req / {PROBE_INTERVAL_SEC:.0f}s\n"
        f"CONCURRENT_JOBS  = 1\n"
        f"SOCKET_TIMEOUT   = {MC_REQUEST_TIMEOUT_SEC:.0f}s\n"
        f"LOCAL_IP_SCAN    = BLOCKED\n"
        f"FLOOD_EXPLOIT    = STRICTLY_PROHIBITED"
    )
    return _base_embed("SECURITY POLICY & HARD LIMITS", f"```yaml\n{terminal_block}\n```", color=COLOR_ACCENT)


def help_embed() -> discord.Embed:
    terminal_block = (
        "root@zino:~# zino --help\n"
        "[RECON & AUDIT]\n"
        "  /safety_check <address>  :: Run public safety & status audit\n"
        "  /probe_start <addr> ...  :: Start authorized 60s stability probe\n"
        "  /probe_stop              :: Emergency stop active probe\n"
        "  /report                  :: Dump last probe diagnostic log\n\n"
        "[SYSTEM CONTROL]\n"
        "  /bot_on  | /bot_off      :: Arm or pause monitoring engine\n"
        "  /bot_status | /ping      :: Check daemon & gateway health\n"
        "  /limits                  :: View hard safety restrictions\n"
        "  /auth_add | /auth_remove | /auth_list :: Manage operators"
    )
    return _base_embed("COMMAND CONSOLE", f"```yaml\n{terminal_block}\n```", color=COLOR_PRIMARY)
