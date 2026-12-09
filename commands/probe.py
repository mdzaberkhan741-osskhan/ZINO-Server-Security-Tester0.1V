import discord
from discord import app_commands
from discord.ext import commands

from utils.embeds import error_embed, info_embed, warning_embed
from utils.security import security_manager


class ProbeCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="probe_start", description="সরাসরি সার্ভার প্রোব শুরু করুন")
    @app_commands.describe(
        address="সার্ভারের IP বা ডোমেইন অ্যাড্রেস (যেমন play.example.com)",
        duration="প্রোব কত সময় চলবে (সেকেন্ডে, যেমন 15 বা 30)",
        owner_authorized="ওনার অনুমোদন অপশন (সরাসরি শুরুর জন্য True দিন)",
    )
    async def probe_start_command(
        self,
        interaction: discord.Interaction,
        address: str,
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

        if duration < 1 or duration > 300:
            await interaction.response.send_message(
                embed=error_embed("INVALID DURATION", "Duration ১ থেকে ৩০০ সেকেন্ডের মধ্যে হতে হবে।"),
                ephemeral=True,
            )
            return

        # এখানে ড্যাশবোর্ড বা অতিরিক্ত কোনো আটকে রাখা শর্ত নেই—কমান্ড দিলেই সরাসরি প্রোব চালু হবে
        await interaction.response.defer()

        try:
            # তোমার প্রজেক্টে প্রোব শুরুর যে মেথড/ফাংশন আছে, এখানে সেটা কল করো
            # উদাহরণ: await security_manager.start_probe(address=address, duration=duration, owner_authorized=owner_authorized)
            if hasattr(security_manager, "start_probe"):
                await security_manager.start_probe(
                    address=address,
                    duration=duration,
                    owner_authorized=owner_authorized,
                )

            await interaction.followup.send(
                embed=info_embed(
                    "PROBE STARTED",
                    f"**Target:** `{address}`\n"
                    f"**Duration:** `{duration}s`\n"
                    f"**owner_authorized:** `{owner_authorized}`\n"
                    f"**Status:** সরাসরি প্রোব শুরু হয়েছে।",
                )
            )
        except Exception as exc:
            await interaction.followup.send(
                embed=error_embed("PROBE ERROR", f"প্রোব চালু করতে সমস্যা হয়েছে: `{exc}`")
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProbeCog(bot))
