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
    def _mode_profile(chap: int, mode: str) -> tuple[int, float]:
        """chap (1..1000) এবং mode অনুযায়ী (concurrency, burst_delay) প্রোফাইল তৈরি করে।"""
        clamped = max(1, min(1000, chap))
        ratio = (clamped - 1) / 999.0

        if mode == "audit":
            concurrency = max(1, min(4, round(1 + ratio * 3)))
            delay = round(2.5 - ratio * 1.5, 3)
            return concurrency, max(1.0, delay)

        if mode == "steady":
            concurrency = max(1, min(10, round(1 + ratio * 9)))
            delay = round(1.5 - ratio * 1.1, 3)
            return concurrency, max(0.4, delay)

        if mode == "spike":
            concurrency = max(2, min(25, round(2 + ratio * 23)))
            delay = round(1.2 - ratio * 1.0, 3)
            return concurrency, max(0.2, delay)

        # ডিফল্ট: burst
        concurrency = max(1, round(1 + ratio * 24))
        delay = round(2.0 - ratio * 1.95, 3)
        return concurrency, max(0.05, delay)

    async def _single_probe_attempt(self, address: str, owner_authorized: bool) -> tuple[bool, float]:
        start = time.perf_counter()
        try:
            if hasattr(security_manager, "heavy_check"):
                ok = await security_manager.heavy_check(address, owner_authorized=owner_authorized)
            elif hasattr(security_manager, "light_check"):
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

    async def _run_probe(
        self,
        channel_id: int,
        address: str,
        duration: int,
        chap: int,
        mode: str,
        owner_authorized: bool,
    ) -> dict:
        base_concurrency, base_delay = self._mode_profile(chap, mode)
        latencies: list[float] = []
        success = 0
        failures = 0
        stopped_early = False
        step = 0
        deadline = time.monotonic() + duration

        entry = {
            "address": address,
            "chap": chap,
            "mode": mode,
            "started_at": time.monotonic(),
            "stats": {
                "total": 0,
                "success": 0,
                "failures": 0,
                "avg_ms": 0.0,
                "max_ms": 0.0,
                "fail_rate": 0.0,
            },
        }
        self.active_probes[channel_id] = entry

        try:
            while time.monotonic() < deadline:
                if hasattr(security_manager, "monitoring_enabled") and not security_manager.monitoring_enabled:
                    stopped_early = True
                    break

                step += 1
                if mode == "spike":
                    is_spike = (step % 3 == 0)
                    current_concurrency = base_concurrency if is_spike else max(1, base_concurrency // 4)
                    current_delay = min(0.1, base_delay) if is_spike else max(0.8, base_delay * 2.0)
                else:
                    current_concurrency = base_concurrency
                    current_delay = base_delay

                tasks = [
                    self._single_probe_attempt(address=address, owner_authorized=owner_authorized)
                    for _ in range(current_concurrency)
                ]
                results = await asyncio.gather(*tasks)

                for ok, ms in results:
                    if ok:
                        success += 1
                        latencies.append(ms)
                    else:
                        failures += 1

                total = success + failures
                avg_ms = sum(latencies) / len(latencies) if latencies else 0.0
                max_ms = max(latencies) if latencies else 0.0
                fail_rate = (failures / total * 100.0) if total > 0 else 0.0

                entry["stats"] = {
                    "total": total,
                    "success": success,
                    "failures": failures,
                    "avg_ms": avg_ms,
                    "max_ms": max_ms,
                    "fail_rate": fail_rate,
                }

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                await asyncio.sleep(min(current_delay, remaining))

        except asyncio.CancelledError:
            stopped_early = True
            raise
        finally:
            total = success + failures
            avg_ms = sum(latencies) / len(latencies) if latencies else 0.0
            max_ms = max(latencies) if latencies else 0.0
            fail_rate = (failures / total * 100.0) if total > 0 else 0.0

            final_stats = {
                "total": total,
                "success": success,
                "failures": failures,
                "avg_ms": avg_ms,
                "max_ms": max_ms,
                "fail_rate": fail_rate,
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

    @app_commands.command(name="probe_start", description="চাপ (chap) ও মোড দিয়ে সার্ভার প্রোব শুরু করুন")
    @app_commands.describe(
        address="সার্ভারের IP বা ডোমেইন অ্যাড্রেস",
        chap="চাপের পরিমাণ (১ থেকে ১০০০)",
        mode="প্রোব মোড: burst, steady, spike, অথবা audit",
        duration="মোট সময় (সেকেন্ডে, ১–৬০)",
        owner_authorized="ওনার অনুমোদন অপশন",
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(name="burst (চাপ ব্যাচ)", value="burst"),
            app_commands.Choice(name="steady (স্থির ল্যাটেন্সি)", value="steady"),
            app_commands.Choice(name="spike (হঠাৎ ধাক্কা)", value="spike"),
            app_commands.Choice(name="audit (হালকা চেক)", value="audit"),
        ]
    )
    async def probe_start_command(
        self,
        interaction: discord.Interaction,
        address: str,
        chap: int = 500,
        mode: str = "burst",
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

        if chap < 1 or chap > 1000:
            await interaction.response.send_message(
                embed=error_embed("INVALID CHAP", "চাপের পরিমাণ (chap) অবশ্যই ১ থেকে ১০০০-এর মধ্যে হতে হবে।"),
                ephemeral=True,
            )
            return

        if duration < 1 or duration > 60:
            await interaction.response.send_message(
                embed=error_embed("INVALID DURATION", "Duration ১ থেকে ৬০ সেকেন্ডের মধ্যে রাখুন।"),
                ephemeral=True,
            )
            return

        channel_id = interaction.channel_id or 0
        if channel_id in self.active_probes:
            await interaction.response.send_message(
                embed=warning_embed("PROBE RUNNING", "এই চ্যানেলে ইতিমধ্যে একটি প্রোব চলছে। আগে `/probe_stop` দিন।"),
                ephemeral=True,
            )
            return

        await interaction.response.defer()

        concurrency, burst_delay = self._mode_profile(chap, mode)
        task = asyncio.create_task(
            self._run_probe(
                channel_id=channel_id,
                address=address,
                duration=duration,
                chap=chap,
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
                f"**Mode:** `{mode}` | **chap (1-1000):** `{chap}`\n"
                f"**Profile:** Batch `{concurrency}`, Base Delay `{burst_delay:.3f}s`, Duration `{duration}s`\n"
                f"**owner_authorized:** `{owner_authorized}`\n"
                f"**Total Attempts:** `{stats['total']}` (OK: `{stats['success']}`, Fail: `{stats['failures']}`)\n"
                f"**Fail / Timeout Rate:** `{stats['fail_rate']:.1f}%`\n"
                f"**Latency (Avg / Max):** `{stats['avg_ms']:.1f}ms` / `{stats['max_ms']:.1f}ms`\n"
                f"**Status:** {status_txt}"
            )
            await interaction.followup.send(embed=info_embed("PROBE RESULT", summary))
        except asyncio.CancelledError:
            await interaction.followup.send(
                embed=warning_embed("PROBE STOPPED", f"`{address}`-এর প্রোব `/probe_stop` দিয়ে বন্ধ করা হয়েছে।")
            )
        except Exception as exc:
            await interaction.followup.send(
                embed=error_embed("PROBE ERROR", f"প্রোব চালাতে সমস্যা হয়েছে: `{exc}`")
            )

    @app_commands.command(name="probe_stop", description="চলমান প্রোব সাথে সাথে থামান")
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
                embed=warning_embed("NO ACTIVE PROBE", "এই চ্যানেলে বর্তমানে কোনো প্রোব চলছে না।"),
                ephemeral=True,
            )
            return

        details = []
        if address:
            details.append(f"**Target:** `{address}`")
        if entry and "mode" in entry:
            details.append(f"**Mode / chap:** `{entry['mode']}` / `{entry.get('chap', '-')}`")
        if stats:
            details.append(
                f"**Attempts So Far:** `{stats['total']}` (OK: `{stats['success']}`, Fail: `{stats['failures']}`)"
            )
            details.append(f"**Latency (Avg / Max):** `{stats['avg_ms']:.1f}ms` / `{stats['max_ms']:.1f}ms`")
        details.append("**Status:** প্রোব বন্ধ করা হয়েছে।")

        await interaction.response.send_message(embed=info_embed("PROBE STOPPED", "\n".join(details)))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProbeCog(bot))
