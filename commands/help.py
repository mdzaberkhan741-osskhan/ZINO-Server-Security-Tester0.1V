import discord
from discord import app_commands
from discord.ext import commands

from utils.embeds import help_embed, warning_embed
from utils.security import security_manager


class HelpCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="help", description="ZINO Server Security Tester-এর সব কমান্ড দেখুন")
    async def help_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        await interaction.response.send_message(embed=help_embed())


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(HelpCog(bot))
