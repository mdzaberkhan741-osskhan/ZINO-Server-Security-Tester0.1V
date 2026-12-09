import asyncio
import time
import dns.resolver
import discord
from discord import app_commands
from discord.ext import commands
from mcstatus import JavaServer

from config import MC_REQUEST_TIMEOUT_SEC
from utils.embeds import error_embed, info_embed, safety_audit_embed, warning_embed
from utils.security import security_manager
from utils.validation import parse_server_address, validate_dns_and_public_target


def _check_srv_record(host: str) -> bool:
    try:
        answers = dns.resolver.resolve(f"_minecraft._tcp.{host}", "SRV", lifetime=3.0)
        return len(answers) > 0
    except Exception:
        return False


class StatusCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="ping", description="বট অনলাইন আছে কি না ও ডিসকর্ড পিং চেক করুন")
    async def ping_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        lat = self.bot.latency * 1000.0 if self.bot.latency == self.bot.latency else 0.0
        mode = "ON" if security_manager.monitoring_enabled else "OFF"
        await interaction.response.send_message(
            embed=info_embed("BOT HEALTH", f"ZINO বট সক্রিয় আছে!\n• Discord Latency: `{lat:.1f} ms`\n• Monitoring: `{mode}`")
        )

    @app_commands.command(name="safety_check", description="Minecraft Java সার্ভারের পাবলিক সেফটি ও স্ট্যাটাস অডিট করুন")
    @app_commands.describe(address="সার্ভার ঠিকানা (যেমন: play.example.com বা play.example.com:25565)")
    async def safety_check_command(self, interaction: discord.Interaction, address: str) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        if not security_manager.monitoring_enabled:
            await interaction.response.send_message(
                embed=warning_embed("MONITORING OFF", "মনিটরিং বন্ধ (`/bot_off`) আছে। আগে `/bot_on` দিন।"),
                ephemeral=True,
            )
            return
        if not security_manager.is_authorized_operator(interaction):
            await interaction.response.send_message(
                embed=error_embed("PERMISSION DENIED", "এই কমান্ড চালানোর অনুমতি আপনার নেই।"),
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

        display_addr = f"{host}:{port}" if ":" not in address and port != 25565 else address.strip()
        t0 = time.perf_counter()
        try:
            server = JavaServer(host, port, timeout=MC_REQUEST_TIMEOUT_SEC)
            resp = await asyncio.wait_for(server.async_status(), timeout=MC_REQUEST_TIMEOUT_SEC + 1.0)
            elapsed = (time.perf_counter() - t0) * 1000.0
            lat = float(resp.latency) if getattr(resp, "latency", None) is not None else elapsed

            query_exposed = False
            try:
                await asyncio.wait_for(server.async_query(), timeout=2.0)
                query_exposed = True
            except Exception:
                query_exposed = False

            srv_protected = await asyncio.to_thread(_check_srv_record, host)

            await interaction.followup.send(
                embed=safety_audit_embed(
                    address=display_addr,
                    online=True,
                    latency_ms=lat,
                    online_players=resp.players.online if resp.players else None,
                    max_players=resp.players.max if resp.players else None,
                    version_name=resp.version.name if resp.version else None,
                    query_exposed=query_exposed,
                    srv_protected=srv_protected,
                )
            )
        except asyncio.TimeoutError:
            await interaction.followup.send(
                embed=safety_audit_embed(
                    address=display_addr,
                    online=False,
                    error_detail="সার্ভার থেকে সময়মতো উত্তর পাওয়া যায়নি (Connection Timeout)।",
                )
            )
        except Exception as exc:
            await interaction.followup.send(
                embed=safety_audit_embed(
                    address=display_addr,
                    online=False,
                    error_detail=f"স্ট্যাটাস চেক ব্যর্থ হয়েছে (`{str(exc)[:140]}`)।",
                )
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(StatusCog(bot))
