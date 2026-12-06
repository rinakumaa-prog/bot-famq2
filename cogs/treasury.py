"""Cog для команд казны."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from views.treasury import sync_treasury_channel

logger = logging.getLogger("PawBot")


class TreasuryCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="setup_treasury", description="Панель казны")
    @app_commands.default_permissions(administrator=True)
    async def cmd_setup_treasury(self, interaction: discord.Interaction):
        if not interaction.guild:
            return await interaction.response.send_message("Только на сервере.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        success = await sync_treasury_channel(interaction.guild, self.bot, interaction.channel)
        await interaction.followup.send("✅ Установлено." if success else "❌ Ошибка.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(TreasuryCog(bot))