import discord
from discord import app_commands
from discord.ext import commands

from utils.embeds import error_embed, info_embed, probe_report_embed, warning_embed
from utils.security import security_manager


class ReportCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="report", description="সর্বশেষ প্রোব রিপোর্ট দেখুন")
    async def report_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        if not security_manager.is_authorized_operator(interaction):
            await interaction.response.send_message(
                embed=error_embed("PERMISSION DENIED", "রিপোর্ট দেখার অনুমতি আপনার নেই।"),
                ephemeral=True,
            )
            return
        report = security_manager.last_report
        if report is None:
            await interaction.response.send_message(
                embed=info_embed("NO REPORT", "কোনো প্রোব রিপোর্ট পাওয়া যায়নি। আগে `/probe_start` চালান।"),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(embed=probe_report_embed(report))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ReportCog(bot))
