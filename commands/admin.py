import discord
from discord import app_commands
from discord.ext import commands

from config import BOT_OWNER_ID
from utils.embeds import bot_status_embed, error_embed, info_embed, warning_embed
from utils.security import security_manager


class AdminCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="bot_on", description="মনিটরিং ফিচার চালু করুন")
    async def monitoring_on_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        if not security_manager.is_admin(interaction):
            await interaction.response.send_message(
                embed=error_embed("ADMIN REQUIRED", "শুধুমাত্র Bot Owner বা Server Owner এই কমান্ড চালাতে পারবেন।"),
                ephemeral=True,
            )
            return
        await security_manager.set_monitoring_enabled(True)
        lat = self.bot.latency * 1000.0 if self.bot.latency == self.bot.latency else 0.0
        active_addr = security_manager.active_probe.address if security_manager.active_probe else None
        await interaction.response.send_message(
            embed=bot_status_embed(True, lat, active_addr, len(security_manager.authorized_user_ids))
        )

    @app_commands.command(name="bot_off", description="মনিটরিং বন্ধ ও চলমান প্রোব থামান (বট অনলাইন থাকবে)")
    async def monitoring_off_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        if not security_manager.is_admin(interaction):
            await interaction.response.send_message(
                embed=error_embed("ADMIN REQUIRED", "শুধুমাত্র Bot Owner বা Server Owner এই কমান্ড চালাতে পারবেন।"),
                ephemeral=True,
            )
            return
        await security_manager.set_monitoring_enabled(False)
        await security_manager.emergency_stop_probe()
        lat = self.bot.latency * 1000.0 if self.bot.latency == self.bot.latency else 0.0
        await interaction.response.send_message(
            embed=bot_status_embed(False, lat, None, len(security_manager.authorized_user_ids))
        )

    @app_commands.command(name="bot_status", description="বট ও মনিটরিংয়ের বর্তমান অবস্থা দেখুন")
    async def monitoring_status_command(self, interaction: discord.Interaction) -> None:
        allowed, msg = security_manager.check_rate_limit(interaction.user.id)
        if not allowed:
            await interaction.response.send_message(embed=warning_embed("Rate Limit", msg or ""), ephemeral=True)
            return
        lat = self.bot.latency * 1000.0 if self.bot.latency == self.bot.latency else 0.0
        active_addr = security_manager.active_probe.address if security_manager.active_probe else None
        await interaction.response.send_message(
            embed=bot_status_embed(
                security_manager.monitoring_enabled,
                lat,
                active_addr,
                len(security_manager.authorized_user_ids),
            )
        )

    @app_commands.command(name="auth_add", description="অনুমোদিত অপারেটর যুক্ত করুন")
    async def auth_add_command(self, interaction: discord.Interaction, user: discord.User) -> None:
        if not security_manager.is_admin(interaction):
            await interaction.response.send_message(embed=error_embed("ADMIN REQUIRED", "অনুমতি নেই।"), ephemeral=True)
            return
        if user.bot:
            await interaction.response.send_message(embed=error_embed("INVALID USER", "বট যুক্ত করা যাবে না।"), ephemeral=True)
            return
        added = await security_manager.add_authorized_user(user.id)
        msg = f"{user.mention} (`{user.id}`) যুক্ত হয়েছেন।" if added else f"{user.mention} ইতোমধ্যে তালিকায় আছেন।"
        await interaction.response.send_message(embed=info_embed("AUTHORIZED USERS", msg))

    @app_commands.command(name="auth_remove", description="অনুমোদিত অপারেটর সরান")
    async def auth_remove_command(self, interaction: discord.Interaction, user: discord.User) -> None:
        if not security_manager.is_admin(interaction):
            await interaction.response.send_message(embed=error_embed("ADMIN REQUIRED", "অনুমতি নেই।"), ephemeral=True)
            return
        removed = await security_manager.remove_authorized_user(user.id)
        msg = f"{user.mention} (`{user.id}`) সরানো হয়েছে।" if removed else f"{user.mention} তালিকায় ছিলেন না।"
        await interaction.response.send_message(embed=info_embed("AUTHORIZED USERS", msg))

    @app_commands.command(name="auth_list", description="অনুমোদিত অপারেটরদের তালিকা দেখুন")
    async def auth_list_command(self, interaction: discord.Interaction) -> None:
        if not security_manager.is_authorized_operator(interaction):
            await interaction.response.send_message(embed=error_embed("PERMISSION DENIED", "অনুমতি নেই।"), ephemeral=True)
            return
        users_txt = (
            "\n".join(f"• <@{uid}> (`{uid}`)" for uid in sorted(security_manager.authorized_user_ids))
            if security_manager.authorized_user_ids
            else "• কোনো অতিরিক্ত ইউজার নেই।"
        )
        await interaction.response.send_message(
            embed=info_embed("AUTHORIZED OPERATORS", f"• Bot Owner: `{BOT_OWNER_ID}`\n\n{users_txt}"),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AdminCog(bot))
