import asyncio
from datetime import datetime, timezone
import time

import discord
from discord import app_commands
from discord.ext import commands
from mcstatus import JavaServer

from config import (
    DEFAULT_PROBE_DURATION_SEC,
    MAX_PROBE_DURATION_SEC,
    MC_REQUEST_TIMEOUT_SEC,
    MIN_PROBE_DURATION_SEC,
    PROBE_INTERVAL_SEC,
)
from utils.embeds import error_embed, info_embed, limits_embed, probe_started_embed, warning_embed
from utils.security import ProbeSession, security_manager
from utils.validation import parse_server_address, validate_dns_and_public_target


class ProbeCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="limits", description="নিরাপদ প্রোবের সীমাবদ্ধতা দেখুন")
    async def limits_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        await interaction.response.send_message(embed=limits_embed())

    @app_commands.command(name="probe_start", description="সার্ভার মালিকের অনুমোদন সাপেক্ষে সীমিত প্রোব শুরু করুন")
    @app_commands.describe(
        address="পাবলিক Minecraft Java সার্ভার ঠিকানা",
        duration=f"সময়কাল সেকেন্ডে ({MIN_PROBE_DURATION_SEC}-{MAX_PROBE_DURATION_SEC})",
        owner_authorized="সার্ভার মালিক অনুমোদন দিয়েছেন কি না নিশ্চিত করুন",
    )
    async def probe_start_command(
        self,
        interaction: discord.Interaction,
        address: str,
        duration: int = DEFAULT_PROBE_DURATION_SEC,
        owner_authorized: bool = False,
    ) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        if not security_manager.monitoring_enabled:
            await interaction.response.send_message(
                embed=warning_embed("MONITORING OFF", "আগে `/bot_on` দিয়ে মনিটরিং চালু করুন।"),
                ephemeral=True,
            )
            return
        if not security_manager.is_authorized_operator(interaction):
            await interaction.response.send_message(
                embed=error_embed("PERMISSION DENIED", "প্রোব শুরুর অনুমতি আপনার নেই।"),
                ephemeral=True,
            )
            return
        if not owner_authorized:
            await interaction.response.send_message(
                embed=error_embed("AUTHORIZATION REQUIRED", "সার্ভার মালিকের অনুমোদন (`owner_authorized: True`) আবশ্যক।"),
                ephemeral=True,
            )
            return
        if duration < MIN_PROBE_DURATION_SEC or duration > MAX_PROBE_DURATION_SEC:
            await interaction.response.send_message(
                embed=error_embed("INVALID DURATION", f"সময়কাল {MIN_PROBE_DURATION_SEC} থেকে {MAX_PROBE_DURATION_SEC} সেকেন্ডের মধ্যে হতে হবে।"),
                ephemeral=True,
            )
            return
        if security_manager.active_probe is not None:
            await interaction.response.send_message(
                embed=warning_embed("PROBE RUNNING", "ইতোমধ্যে একটি প্রোব চলছে। আগে `/probe_stop` দিন।"),
                ephemeral=True,
            )
            return

        await interaction.response.defer(thinking=True)
        valid_fmt, fmt_err, host, port = parse_server_address(address)
        if not valid_fmt:
            await interaction.followup.send(embed=error_embed("INVALID ADDRESS", fmt_err), ephemeral=True)
            return

        dns_ok, dns_err, _ = await validate_dns_and_public_target(host, port)
        if not dns_ok:
            await interaction.followup.send(embed=error_embed("TARGET BLOCKED", dns_err), ephemeral=True)
            return

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        display_addr = f"{host}:{port}" if ":" not in address and port != 25565 else address.strip()
        session = ProbeSession(
            address=display_addr,
            host=host,
            port=port,
            duration_sec=duration,
            started_by_id=interaction.user.id,
            started_by_name=str(interaction.user),
            guild_id=interaction.guild.id if interaction.guild else None,
            started_at=time.monotonic(),
            started_iso=now_iso,
        )
        security_manager.active_probe = session
        session.task = asyncio.create_task(self._run_probe_loop(session))
        await interaction.followup.send(embed=probe_started_embed(session))

    async def _run_probe_loop(self, session: ProbeSession) -> None:
        server = JavaServer(session.host, session.port, timeout=MC_REQUEST_TIMEOUT_SEC)
        deadline = session.started_at + float(session.duration_sec)
        try:
            while not session.stop_event.is_set() and security_manager.monitoring_enabled:
                if time.monotonic() >= deadline:
                    session.status = "COMPLETED"
                    break
                session.total_checks += 1
                t0 = time.perf_counter()
                try:
                    resp = await asyncio.wait_for(server.async_status(), timeout=MC_REQUEST_TIMEOUT_SEC + 1.0)
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    lat = float(resp.latency) if getattr(resp, "latency", None) is not None else elapsed
                    session.successful_checks += 1
                    session.latencies_ms.append(lat)
                except asyncio.TimeoutError:
                    session.failed_checks += 1
                    session.last_error = "Connection Timeout"
                except Exception as exc:
                    session.failed_checks += 1
                    session.last_error = str(exc)[:140]

                rem = deadline - time.monotonic()
                if rem <= 0:
                    session.status = "COMPLETED"
                    break
                try:
                    await asyncio.wait_for(session.stop_event.wait(), timeout=min(PROBE_INTERVAL_SEC, rem))
                    if session.status == "RUNNING":
                        session.status = "STOPPED"
                    break
                except asyncio.TimeoutError:
                    continue

            if not security_manager.monitoring_enabled and session.status == "RUNNING":
                session.status = "ABORTED (MONITORING OFF)"
            elif session.status == "RUNNING":
                session.status = "COMPLETED"
        except asyncio.CancelledError:
            if session.status == "RUNNING":
                session.status = "STOPPED"
        finally:
            security_manager.last_report = session
            if security_manager.active_probe is session:
                security_manager.active_probe = None

    @app_commands.command(name="probe_stop", description="চলমান প্রোব তাৎক্ষণিক বন্ধ করুন")
    async def probe_stop_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        if not security_manager.is_authorized_operator(interaction):
            await interaction.response.send_message(
                embed=error_embed("PERMISSION DENIED", "প্রোব বন্ধ করার অনুমতি আপনার নেই।"),
                ephemeral=True,
            )
            return
        stopped = await security_manager.emergency_stop_probe()
        if stopped is None:
            await interaction.response.send_message(
                embed=info_embed("NO ACTIVE PROBE", "কোনো সক্রিয় প্রোব নেই।"),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=warning_embed("PROBE STOPPED", f"`{stopped.address}` প্রোব বন্ধ করা হয়েছে। `/report` দিয়ে রিপোর্ট দেখুন।")
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProbeCog(bot))
