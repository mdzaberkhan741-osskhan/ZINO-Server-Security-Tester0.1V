import logging
import os
import sys

import discord
from discord import app_commands
from discord.ext import commands

from config import DISCORD_BOT_TOKEN
from utils.embeds import error_embed, warning_embed

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("zino_bot")

INITIAL_EXTENSIONS = [
    "commands.help",
    "commands.status",
    "commands.probe",
    "commands.report",
    "commands.admin",
]


class ZinoServerSecurityBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(command_prefix="!", intents=discord.Intents.default())

    async def setup_hook(self) -> None:
        for ext in INITIAL_EXTENSIONS:
            await self.load_extension(ext)
            logger.info("Loaded extension: %s", ext)
        synced = await self.tree.sync()
        logger.info("Synced %d slash command(s).", len(synced))

    async def on_ready(self) -> None:
        assert self.user is not None
        logger.info("Logged in as %s (%s)", self.user, self.user.id)
        await self.change_presence(
            activity=discord.Activity(type=discord.ActivityType.watching, name="MC Safety Audit | /help")
        )


bot = ZinoServerSecurityBot()


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    if isinstance(error, app_commands.CommandOnCooldown):
        embed = warning_embed("Cooldown", f"{error.retry_after:.1f} সেকেন্ড পর আবার চেষ্টা করুন।")
    elif isinstance(error, app_commands.MissingPermissions):
        embed = error_embed("Missing Permissions", "আপনার প্রয়োজনীয় অনুমতি নেই।")
    else:
        logger.exception("Unhandled error: %s", error)
        embed = error_embed("UNEXPECTED ERROR", "একটি সমস্যা হয়েছে। অনুগ্রহ করে পরে আবার চেষ্টা করুন।")
    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except discord.HTTPException:
        pass


def main() -> None:
    if not DISCORD_BOT_TOKEN or DISCORD_BOT_TOKEN == "your_discord_bot_token_here":
        logger.error("DISCORD_BOT_TOKEN missing! Set it in environment variables.")
        sys.exit(1)
    os.makedirs("data", exist_ok=True)
    try:
        bot.run(DISCORD_BOT_TOKEN, log_handler=None)
    except discord.LoginFailure:
        logger.error("Invalid DISCORD_BOT_TOKEN.")
        sys.exit(1)


if __name__ == "__main__":
    main()
