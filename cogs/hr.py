"""Cog для HR отчётов."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

logger = logging.getLogger("PawBot")


class HRCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="setup_hr_activity", description="Панель HR")
    @app_commands.default_permissions(administrator=True)
    async def cmd_setup_hr_activity(self, interaction: discord.Interaction):
        if not interaction.guild:
            return await interaction.response.send_message("Только на сервере.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        from views.hr import HRActivitySelectView
        from config import FOOTER_TEXT
        embed = discord.Embed(
            title="📈 ОТЧЕТНОСТЬ HR",
            description="Выберите тип активности.",
            color=discord.Color.blue(),
        )
        embed.set_footer(text=FOOTER_TEXT)
        try:
            await interaction.channel.send(embed=embed, view=HRActivitySelectView(self.bot))
            await interaction.followup.send("✅ Установлено.", ephemeral=True)
        except discord.HTTPException:
            await interaction.followup.send("❌ Ошибка.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(HRCog(bot))