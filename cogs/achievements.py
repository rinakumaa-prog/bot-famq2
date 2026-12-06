"""Cog для достижений."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger("PawBot")


class AchievementsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="setup_achievements", description="Достижения")
    @app_commands.default_permissions(administrator=True)
    async def cmd_setup_achievements(self, interaction: discord.Interaction):
        if not interaction.guild:
            return await interaction.response.send_message("Только на сервере.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        from views.achievements import publish_achievements
        await publish_achievements(interaction.guild, self.bot)
        await interaction.followup.send("✅ Разослано.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(AchievementsCog(bot))