import asyncio
import time
import discord
from discord import app_commands
from discord.ext import commands

from utils.embeds import error_embed, info_embed, warning_embed
from utils.security import security_manager


class ProbeCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.active_probes: dict[int, dict] = {}

    @staticmethod
    def _mode_interval(mode: str) -> float:
        """নিরাপদ চেকের জন্য মোড অনুযায়ী বিরতি (সেকেন্ডে) নির্ধারণ করে।"""
        if mode == "steady":
            return 1.5
        return 2.5  # ডিফল্ট: audit (হালকা চেক)

    async def _single_ping_check(self, address: str, owner_authorized: bool) -> tuple[bool, float]:
        start = time.perf_counter()
        try:
            if hasattr(security_manager, "light_check"):
                ok = await security_manager.light_check(address, owner_authorized=owner_authorized)
            elif hasattr(security_manager, "start_probe"):
                await security_manager.start_probe(
                    address=address,
                    duration=1,
                    owner_authorized=owner_authorized,
                )
                ok = True
            else:
                ok = False
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return ok, elapsed_ms
        except Exception:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return False, elapsed_ms

    async def _run_ping_audit(
        self,
        channel_id: int,
        address: str,
        duration: int,
        mode: str,
        owner_authorized: bool,
    ) -> dict:
        interval = self._mode_interval(mode)
        latencies: list[float] = []
        success = 0
        failures = 0
        stopped_early = False
        deadline = time.monotonic() + duration

        entry = {
            "address": address,
            "mode": mode,
            "started_at": time.monotonic(),
            "stats": {
                "total": 0,
                "success": 0,
                "failures": 0,
                "min_ms": 0.0,
                "avg_ms": 0.0,
                "max_ms": 0.0,
                "jitter_ms": 0.0,
                "loss_rate": 0.0,
            },
        }
        self.active_probes[channel_id] = entry

        try:
            while time.monotonic() < deadline:
                if hasattr(security_manager, "monitoring_enabled") and not security_manager.monitoring_enabled:
                    stopped_early = True
                    break

                ok, ms = await self._single_ping_check(address=address, owner_authorized=owner_authorized)
                if ok:
                    success += 1
                    latencies.append(ms)
                else:
                    failures += 1

                total = success + failures
                min_ms = min(latencies) if latencies else 0.0
                avg_ms = sum(latencies) / len(latencies) if latencies else 0.0
                max_ms = max(latencies) if latencies else 0.0
                jitter_ms = (max_ms - min_ms) if len(latencies) > 1 else 0.0
                loss_rate = (failures / total * 100.0) if total > 0 else 0.0

                entry["stats"] = {
                    "total": total,
                    "success": success,
                    "failures": failures,
                    "min_ms": min_ms,
                    "avg_ms": avg_ms,
                    "max_ms": max_ms,
                    "jitter_ms": jitter_ms,
                    "loss_rate": loss_rate,
                }

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                await asyncio.sleep(min(interval, remaining))

        except asyncio.CancelledError:
            stopped_early = True
            raise
        finally:
            total = success + failures
            min_ms = min(latencies) if latencies else 0.0
            avg_ms = sum(latencies) / len(latencies) if latencies else 0.0
            max_ms = max(latencies) if latencies else 0.0
            jitter_ms = (max_ms - min_ms) if len(latencies) > 1 else 0.0
            loss_rate = (failures / total * 100.0) if total > 0 else 0.0

            final_stats = {
                "total": total,
                "success": success,
                "failures": failures,
                "min_ms": min_ms,
                "avg_ms": avg_ms,
                "max_ms": max_ms,
                "jitter_ms": jitter_ms,
                "loss_rate": loss_rate,
                "stopped_early": stopped_early,
            }
            entry["stats"] = final_stats
            if hasattr(security_manager, "emergency_stop_probe"):
                try:
                    await security_manager.emergency_stop_probe()
                except Exception:
                    pass
            self.active_probes.pop(channel_id, None)

        return final_stats

    @app_commands.command(name="probe_start", description="সার্ভারের পিং, জিটর ও স্ট্যাবিলিটি চেক শুরু করুন")
    @app_commands.describe(
        address="সার্ভারের IP বা ডোমেইন অ্যাড্রেস",
        mode="চেক মোড: audit (হালকা) অথবা steady (নিয়মিত পিং)",
        duration="মোট সময় (সেকেন্ডে, ৫–৬০)",
        owner_authorized="ওনার অনুমোদন অপশন",
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="audit (হালকা বেসলাইন চেক)", value="audit"),
            app_commands.Choice(name="steady (নিয়মিত পিং ও জিটর চেক)", value="steady"),
        ]
    )
    async def probe_start_command(
        self,
        interaction: discord.Interaction,
        address: str,
        mode: str = "audit",
        duration: int = 15,
        owner_authorized: bool = True,
    ) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(
                embed=warning_embed("Rate Limit", msg or ""),
                ephemeral=True,
            )
            return

        if duration < 5 or duration > 60:
            await interaction.response.send_message(
                embed=error_embed("INVALID DURATION", "Duration ৫ থেকে ৬০ সেকেন্ডের মধ্যে রাখুন।"),
                ephemeral=True,
            )
            return

        channel_id = interaction.channel_id or 0
        if channel_id in self.active_probes:
            await interaction.response.send_message(
                embed=warning_embed("PROBE RUNNING", "এই চ্যানেলে ইতিমধ্যে একটি চেক চলছে। আগে `/probe_stop` দিন।"),
                ephemeral=True,
            )
            return

        await interaction.response.defer()

        task = asyncio.create_task(
            self._run_ping_audit(
                channel_id=channel_id,
                address=address,
                duration=duration,
                mode=mode,
                owner_authorized=owner_authorized,
            )
        )
        if channel_id in self.active_probes:
            self.active_probes[channel_id]["task"] = task

        try:
            stats = await task
            status_txt = "মাঝপথে থামানো হয়েছে" if stats.get("stopped_early") else "সম্পন্ন হয়েছে"
            summary = (
                f"**Target:** `{address}`\n"
                f"**Mode:** `{mode}` | **Duration:** `{duration}s` | **owner_authorized:** `{owner_authorized}`\n"
                f"**Samples:** `{stats['total']}` (OK: `{stats['success']}`, Fail: `{stats['failures']}`)\n"
                f"**Packet Loss / Timeout:** `{stats['loss_rate']:.1f}%`\n"
                f"**Ping (Min / Avg / Max):** `{stats['min_ms']:.1f}ms` / `{stats['avg_ms']:.1f}ms` / `{stats['max_ms']:.1f}ms`\n"
                f"**Jitter:** `{stats['jitter_ms']:.1f}ms`\n"
                f"**Status:** {status_txt}"
            )
            await interaction.followup.send(embed=info_embed("PING & STABILITY REPORT", summary))
        except asyncio.CancelledError:
            await interaction.followup.send(
                embed=warning_embed("PROBE STOPPED", f"`{address}`-এর চেক `/probe_stop` দিয়ে বন্ধ করা হয়েছে।")
            )
        except Exception as exc:
            await interaction.followup.send(
                embed=error_embed("PROBE ERROR", f"চেক চালাতে সমস্যা হয়েছে: `{exc}`")
            )

    @app_commands.command(name="probe_stop", description="চলমান পিং চেক সাথে সাথে থামান")
    async def probe_stop_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(
                embed=warning_embed("Rate Limit", msg or ""),
                ephemeral=True,
            )
            return

        channel_id = interaction.channel_id or 0
        entry = self.active_probes.get(channel_id)

        task = entry.get("task") if entry else None
        address = entry.get("address") if entry else None
        stats = entry.get("stats") if entry else None

        if task and not task.done():
            task.cancel()

        if hasattr(security_manager, "emergency_stop_probe"):
            try:
                await security_manager.emergency_stop_probe()
            except Exception:
                pass

        if not entry and not (hasattr(security_manager, "active_probe") and security_manager.active_probe):
            await interaction.response.send_message(
                embed=warning_embed("NO ACTIVE PROBE", "এই চ্যানেলে বর্তমানে কোনো চেক চলছে না।"),
                ephemeral=True,
            )
            return

        details = []
        if address:
            details.append(f"**Target:** `{address}`")
        if entry and "mode" in entry:
            details.append(f"**Mode:** `{entry['mode']}`")
        if stats:
            details.append(
                f"**Samples So Far:** `{stats['total']}` (OK: `{stats['success']}`, Fail: `{stats['failures']}`)"
            )
            details.append(
                f"**Ping (Min / Avg / Max):** `{stats['min_ms']:.1f}ms` / `{stats['avg_ms']:.1f}ms` / `{stats['max_ms']:.1f}ms`"
            )
        details.append("**Status:** চেক বন্ধ করা হয়েছে।")

        await interaction.response.send_message(embed=info_embed("PROBE STOPPED", "\n".join(details)))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProbeCog(bot))
