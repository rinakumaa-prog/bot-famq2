"""Cog для команд семьи."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from views.family import update_registry_message

logger = logging.getLogger("PawBot")


class FamilyCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="setup_registry", description="Панель реестра")
    @app_commands.default_permissions(administrator=True)
    async def cmd_setup_registry(self, interaction: discord.Interaction):
        if not interaction.guild:
            return await interaction.response.send_message("Только на сервере.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        from views.family import build_paw_embed, PawPanelView
        from database import set_config
        embed = await build_paw_embed(interaction.guild)
        try:
            msg = await interaction.channel.send(embed=embed, view=PawPanelView(self.bot))
            await set_config("registry_channel_id", str(interaction.channel.id))
            await set_config("registry_message_id", str(msg.id))
            await interaction.followup.send("✅ Установлено.", ephemeral=True)
        except discord.HTTPException:
            await interaction.followup.send("❌ Ошибка.", ephemeral=True)

    @app_commands.command(name="setup_applications", description="Панель заявок")
    @app_commands.default_permissions(administrator=True)
    async def cmd_setup_applications(self, interaction: discord.Interaction):
        if not interaction.guild:
            return await interaction.response.send_message("Только на сервере.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        from views.family import ApplicationsPanelView
        from config import FOOTER_TEXT
        embed = discord.Embed(
            title="📝 ПОДАЧА ЗАЯВКИ В СЕМЬЮ PAW",
            description="Нажмите кнопку ниже.",
            color=discord.Color.purple(),
        )
        embed.set_footer(text=FOOTER_TEXT)
        try:
            await interaction.channel.send(embed=embed, view=ApplicationsPanelView(self.bot))
            await interaction.followup.send("✅ Установлено.", ephemeral=True)
        except discord.HTTPException:
            await interaction.followup.send("❌ Ошибка.", ephemeral=True)

    @app_commands.command(name="setup_departments", description="Панель отделов")
    @app_commands.default_permissions(administrator=True)
    async def cmd_setup_departments(self, interaction: discord.Interaction):
        if not interaction.guild:
            return await interaction.response.send_message("Только на сервере.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        from views.family import DeptSelectionView
        from config import FOOTER_TEXT
        embed = discord.Embed(
            title="🏢 ВЫБОР ОТДЕЛА",
            description="Выберите отдел.",
            color=discord.Color.green(),
        )
        embed.set_footer(text=FOOTER_TEXT)
        try:
            await interaction.channel.send(embed=embed, view=DeptSelectionView(self.bot))
            await interaction.followup.send("✅ Установлено.", ephemeral=True)
        except discord.HTTPException:
            await interaction.followup.send("❌ Ошибка.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(FamilyCog(bot))